# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libopus0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY aytgcalls ./aytgcalls

RUN pip install --upgrade pip \
    && pip install --no-cache-dir ".[kurigram,fast]"

RUN useradd --create-home --shell /bin/bash botuser \
    && chown -R botuser:botuser /app

USER botuser

CMD ["python", "-c", "import aytgcalls; print('aytgcalls ready:', aytgcalls.__version__)"]
