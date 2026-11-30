FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY constraints.txt requirements.txt requirements-reranker.txt ./
RUN python -m pip install --no-cache-dir -c constraints.txt -r requirements.txt -r requirements-reranker.txt

COPY copilot ./copilot
COPY data/catalog.json ./data/catalog.json
COPY data/synthetic ./data/synthetic
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/.local/encoder /app/.local/reranker /state \
    && chown -R app:app /app/.local /state
USER app

EXPOSE 8765
ENTRYPOINT ["python", "-m", "copilot.web", "--bind", "0.0.0.0", "--database", "/state/library.sqlite"]
