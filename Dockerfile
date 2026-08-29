FROM python:3.12-slim

# tesseract per OCR (ita+eng), poppler per fallback rendering PDF
RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-ita tesseract-ocr-eng \
      poppler-utils build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
EXPOSE 8000 8501
CMD ["uvicorn", "professore.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
