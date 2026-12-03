# Whisper transcription service: faster-whisper (CTranslate2, int8 on CPU) behind FastAPI.
# The model weights are NOT in the image; they are mounted read-only at /models.
FROM python:3.13-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Run as an unprivileged user, not root.
RUN useradd --system --uid 10001 --no-create-home whisper
COPY app/ /app/
WORKDIR /app
USER whisper

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
