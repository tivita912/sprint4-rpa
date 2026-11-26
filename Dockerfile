# Imagem unica para todos os servicos (mesma base da Sprint 1)
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

COPY . .

# padrao: pipeline completo em modo offline (usa os snapshots de scraping/cache_html)
CMD ["python", "executar_pipeline.py", "--reset", "--offline"]
