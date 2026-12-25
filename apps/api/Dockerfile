# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /workspace

COPY packages/loamgrid_core /workspace/packages/loamgrid_core
COPY apps/api /workspace/apps/api

RUN pip install --no-cache-dir -e /workspace/packages/loamgrid_core -e /workspace/apps/api \
    && chmod +x /workspace/apps/api/entrypoint.sh

WORKDIR /workspace/apps/api

EXPOSE 8000

ENTRYPOINT ["/workspace/apps/api/entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn loamgrid_api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
