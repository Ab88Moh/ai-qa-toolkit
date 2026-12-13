# AI QA Toolkit: GUI + CLI. Build: docker build -t ai-qa-toolkit .   Run: docker compose up
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    AIQA_DATA=/app/data FASTEMBED_CACHE_PATH=/app/.cache/fastembed
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY pyproject.toml README.md aiqa.yaml ./
COPY src ./src
COPY gui ./gui
COPY .streamlit ./.streamlit
COPY samples ./samples
COPY knowledge/samples ./knowledge/samples
RUN pip install --no-deps . && useradd -m aiqa && mkdir -p data knowledge/private .cache && chown -R aiqa /app
USER aiqa

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "gui/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
