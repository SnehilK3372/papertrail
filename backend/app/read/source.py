"""Load a PDF into words-with-positions, whichever kind it is.

digital : the PDF has a text layer -> exact words from pdfplumber
scan    : image-only PDF -> render at 300 dpi, de-skew, OCR with Tesseract

All coordinates are in PDF points (1/72 inch) from the top-left of the page, so evidence can be
highlighted on the page later regardless of path.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pdfplumber
import pymupdf
import pytesseract
from PIL import Image

OCR_DPI = 300
_JUNK = re.compile(r"^[|\[\]{}()_~`'\"‘’“”=—–\-:;,.]+$")


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    page: int = 1
    conf: float = 100.0


@dataclass
class Line:
    words: list[Word]
    page: int

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.words)


@dataclass
class SourceDoc:
    path: Path
    sha256: str
    kind: str                       # "digital" | "scan"
    pages: int
    lines: list[Line]
    page_sizes: list[tuple[float, float]]
    skew_degrees: list[float] = field(default_factory=list)
    images: list[Image.Image] = field(default_factory=list)  # de-skewed page images (scans only)
    ocr_confidence: float | None = None

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    @property
    def words(self) -> list[Word]:
        return [w for l in self.lines for w in l.words]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def has_text_layer(path: Path, min_chars: int = 40) -> bool:
    with pymupdf.open(path) as doc:
        chars = sum(len(page.get_text().strip()) for page in doc)
    return chars >= min_chars


def group_lines(words: list[Word], tol: float) -> list[Line]:
    """Cluster words into visual lines by vertical centre, then sort left to right."""
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.page, (w.top + w.bottom) / 2, w.x0)):
        mid = (w.top + w.bottom) / 2
        if lines:
            last = lines[-1]
            last_mid = sum((x.top + x.bottom) / 2 for x in last) / len(last)
            if last[0].page == w.page and abs(mid - last_mid) <= tol:
                last.append(w)
                continue
        lines.append([w])
    return [Line(words=sorted(l, key=lambda w: w.x0), page=l[0].page) for l in lines]


def _load_digital(path: Path) -> tuple[list[Line], list[tuple[float, float]]]:
    words: list[Word] = []
    sizes = []
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            sizes.append((float(page.width), float(page.height)))
            for w in page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False):
                words.append(Word(text=w["text"], x0=float(w["x0"]), x1=float(w["x1"]),
                                  top=float(w["top"]), bottom=float(w["bottom"]), page=pno))
    return group_lines(words, tol=2.5), sizes


# ---------------------------------------------------------------- scans

def estimate_skew(gray: np.ndarray, limit: float = 8.0) -> float:
    """Projection-profile de-skew: the rotation that makes text rows sharpest wins."""
    small_w = 900
    scale = small_w / gray.shape[1]
    small = cv2.resize(gray, (small_w, int(gray.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    ink = (small < 140).astype(np.float32)
    h, w = ink.shape
    centre = (w / 2, h / 2)

    def score(angle: float) -> float:
        m = cv2.getRotationMatrix2D(centre, angle, 1.0)
        rot = cv2.warpAffine(ink, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        rows = rot.sum(axis=1)
        return float(np.sum(np.diff(rows) ** 2))

    coarse = max(np.arange(-limit, limit + 0.01, 0.5), key=score)
    fine = max(np.arange(coarse - 0.5, coarse + 0.51, 0.1), key=score)
    return round(float(fine), 2)


def clean_for_ocr(gray: np.ndarray) -> np.ndarray:
    """Flatten uneven lighting (shadows), binarise, and erase ruled table lines that confuse OCR."""
    background = cv2.medianBlur(gray, 51)
    flat = cv2.divide(gray, background, scale=255)
    _, bw = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    ink = 255 - bw
    horiz = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (80, 1)))
    vert = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 80)))
    rules = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
    return 255 - cv2.bitwise_and(ink, cv2.bitwise_not(rules))


def _load_scan(path: Path) -> tuple[list[Line], list[tuple[float, float]], list[float], list[Image.Image], float]:
    words: list[Word] = []
    sizes, skews, images, confs = [], [], [], []
    with pymupdf.open(path) as doc:
        for pno, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=OCR_DPI)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
            gray = np.asarray(img)
            angle = estimate_skew(gray)
            if abs(angle) >= 0.1:
                img = img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255)
            skews.append(angle)
            images.append(img)
            pt = 72.0 / OCR_DPI
            sizes.append((img.width * pt, img.height * pt))
            cleaned = Image.fromarray(clean_for_ocr(np.asarray(img)))
            data = pytesseract.image_to_data(cleaned, config="--oem 1 --psm 4", output_type=pytesseract.Output.DICT)
            for i, text in enumerate(data["text"]):
                text = (text or "").strip()
                conf = float(data["conf"][i])
                if not text or conf < 0 or _JUNK.match(text):
                    continue
                confs.append(conf)
                x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
                words.append(Word(text=text, x0=x * pt, x1=(x + w) * pt, top=y * pt, bottom=(y + h) * pt,
                                  page=pno, conf=conf))
    mean_conf = round(sum(confs) / len(confs), 1) if confs else None
    return group_lines(words, tol=4.0), sizes, skews, images, mean_conf


def load(path: str | Path) -> SourceDoc:
    path = Path(path)
    sha = sha256_file(path)
    with pymupdf.open(path) as doc:
        pages = doc.page_count
    if has_text_layer(path):
        lines, sizes = _load_digital(path)
        return SourceDoc(path=path, sha256=sha, kind="digital", pages=pages, lines=lines, page_sizes=sizes)
    lines, sizes, skews, images, conf = _load_scan(path)
    return SourceDoc(path=path, sha256=sha, kind="scan", pages=pages, lines=lines, page_sizes=sizes,
                     skew_degrees=skews, images=images, ocr_confidence=conf)
