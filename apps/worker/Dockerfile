# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY packages/loamgrid_core /workspace/packages/loamgrid_core
COPY apps/worker /workspace/apps/worker

RUN pip install --no-cache-dir -e /workspace/packages/loamgrid_core -e /workspace/apps/worker

WORKDIR /workspace/apps/worker

CMD ["python", "-m", "loamgrid_worker.cli", "poll", "--interval", "2"]
