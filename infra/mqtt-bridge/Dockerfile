# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install --no-cache-dir "paho-mqtt>=2.1,<3" "httpx>=0.28,<1" \
    && useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY bridge.py /app/bridge.py

USER appuser
CMD ["python", "/app/bridge.py"]
