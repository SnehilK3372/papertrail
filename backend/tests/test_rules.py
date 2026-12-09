from datetime import date
from decimal import Decimal as D

import pytest

from app.money import fmt_indian, fmt_western, words_indian
from app.rules import gstin
from app.rules.dates import parse_date, parse_period
from app.rules.invoice_no import canonical, po_key_matches


@pytest.mark.parametrize("g", ["27AAPFU0939F1ZV", "29AAGCB7383J1Z4"])  # publicly documented example GSTINs
def test_gstin_checksum_matches_known_valid_numbers(g):
    assert gstin.is_valid(g)
    assert gstin.check_char(g[:14]) == g[14]


def test_gstin_rejects_single_character_change():
    assert not gstin.is_valid("27AAPFU0939F1ZW")
    assert not gstin.is_valid("27AAPFU0938F1ZV")


def test_gstin_make_roundtrip_and_parts():
    g = gstin.make("29", "AAKCK4821M")
    assert gstin.is_valid(g) and gstin.state_code(g) == "29" and gstin.pan(g) == "AAKCK4821M"


def test_gstin_ocr_repair_only_when_checksum_agrees():
    g = gstin.make("29", "ABRPL4410N")                      # 29ABRPL4410N1Z4
    assert gstin.repair_ocr_fuzzy("29ABRPL4410N12Z4") == g   # OCR inserted a character
    assert gstin.repair_ocr_fuzzy("29ABRPL44I0N1Z4") == g    # I read for 1 in a digit position
    assert gstin.repair_ocr_fuzzy("29ABRPL4410N1Z9") is None # wrong check char: refuse, don't invent


@pytest.mark.parametrize("raw,canon", [
    ("INV/26-27/0087", "INV87"), ("INV-87", "INV87"), ("inv 0087", "INV87"),
    ("AOS/2627/0583", "AOS583"), ("NIM/26-27/171", "NIM171"), ("INV/2026-27/0087", "INV87"),
    ("INV-2627", "INV2627"),   # the only number: not treated as a fiscal year
    ("214", "214"),
])
def test_canonical_invoice_numbers(raw, canon):
    assert canonical(raw) == canon


def test_different_invoices_stay_different():
    assert canonical("INV/26-27/0087") != canonical("INV/26-27/0102")


@pytest.mark.parametrize("ref,po,hit", [
    ("PO-2026-1050", "PO-2026-1050", True), ("2026/1055", "PO-2026-1055", True), ("PO 1069", "PO-2026-1069", True),
    ("PO#1069", "PO-2026-1069", True), ("1055", "PO-2026-1050", False), ("12", "PO-2026-1012", False),
])
def test_po_reference_matching(ref, po, hit):
    assert po_key_matches(ref, po) is hit


@pytest.mark.parametrize("text,expected", [
    ("06-Nov-2026", date(2026, 11, 6)), ("11/11/2026", date(2026, 11, 11)), ("04/11/2026", date(2026, 11, 4)),
    ("30 November 2026", date(2026, 11, 30)), ("29-Oct-26", date(2026, 10, 29)), ("2026-11-04", date(2026, 11, 4)),
])
def test_dates_dd_mm_first(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["Nov 2026", "November 2026", "01-Nov-2026 to 30-Nov-2026", "Nov-26"])
def test_service_periods(text):
    assert parse_period(text) == "2026-11"


def test_money_formats():
    assert fmt_indian(D("118000")) == "1,18,000.00"
    assert fmt_indian(D("15887520.5")) == "1,58,87,520.50"
    assert fmt_western(D("158875.2")) == "158,875.20"
    assert words_indian(D("75638")) == "Rupees Seventy Five Thousand Six Hundred Thirty Eight Only"
    assert words_indian(D("158875.20")).endswith("and Twenty Paise Only")


def test_ifsc_is_not_read_from_an_ordinary_word():
    # "PHOTOGRAPHY" fits the bare IFSC pattern (PHOT + O + GRAPHY); the real code is on the labelled line
    from app.read.offline_reader import find_ifsc
    texts = ["Wedding photography - full day 998386 1 45,000.00 45,000.00",
             "Pay to Example Bank, account 1234567890, IFSC EXMP0001234."]
    assert find_ifsc(texts) == ("EXMP0001234", texts[1])


def test_ifsc_label_wins_and_unlabelled_code_needs_a_digit():
    from app.read.offline_reader import find_ifsc
    assert find_ifsc(["Branch & IFS Code: Peenya & ABCD0PEENYA"])[0] == "ABCD0PEENYA"   # letters-only branch, labelled
    assert find_ifsc(["CATALOGUE OF PHOTOGRAPHY"]) == (None, None)
    assert find_ifsc(["Remit to HDFC0001234 quoting the invoice number"])[0] == "HDFC0001234"
