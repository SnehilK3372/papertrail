# PaperTrail: one image with the API, the worker and the built UI.
#   docker compose up --build      ->  http://localhost:8000
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
# tesseract: OCR for scanned invoices. pango: only needed to regenerate test PDFs (make data).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY data data
COPY generator generator
COPY eval eval
COPY docs docs
COPY Makefile README.md ./
COPY --from=ui /ui/dist frontend/dist
ENV PYTHONPATH=backend PAPERTRAIL_VAR=/app/var PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["python", "-m", "uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8000"]
