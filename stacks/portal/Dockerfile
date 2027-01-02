# The portal: a small Starlette app (see app/main.py) with DuckDB inside it.
FROM python:3.13-slim

# git reads the history of the notes copy (app/sources.py).
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Run as an unprivileged user, not root. It writes nothing to disk.
RUN useradd --system --uid 10003 --no-create-home portal
COPY app/ /app/
WORKDIR /app
USER portal

# Address and port come from UVICORN_HOST / UVICORN_PORT (docker-compose.yml).
CMD ["uvicorn", "main:app", "--no-access-log", "--timeout-graceful-shutdown", "5"]
