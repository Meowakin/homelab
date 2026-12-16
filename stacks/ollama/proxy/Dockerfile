# Ollama telemetry proxy: a small Starlette app (see proxy.py) that forwards
# every request to Ollama unchanged and records one span per request.
FROM python:3.13-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Run as an unprivileged user, not root. It needs no files at all.
RUN useradd --system --uid 10002 --no-create-home ollamaproxy
COPY proxy.py /app/proxy.py
WORKDIR /app
USER ollamaproxy

# Address and port come from UVICORN_HOST / UVICORN_PORT (docker-compose.yml).
# --timeout-graceful-shutdown lets a running answer finish (and its span be
# sent) on a restart, within reason.
CMD ["uvicorn", "proxy:app", "--no-access-log", "--timeout-graceful-shutdown", "30"]
