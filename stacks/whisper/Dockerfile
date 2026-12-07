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

# uvicorn is the web server that hosts the FastAPI app in main.py (see the notes at
# the top of main.py for why). Address and port come from UVICORN_HOST /
# UVICORN_PORT (set in docker-compose.yml).
CMD ["uvicorn", "main:app", "--no-access-log"]
