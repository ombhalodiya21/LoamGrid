# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import os
from pathlib import Path

# Provide safe offline defaults so OpenAPI schema generation never requires a live DB or secrets.
os.environ.setdefault("LOAMGRID_SKIP_DEFAULT_APP", "1")
os.environ.setdefault("APP_ENV", "local")
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/loamgrid"
)
os.environ.setdefault("S3_INTERNAL_ENDPOINT_URL", "http://localhost:8333")
os.environ.setdefault("S3_PUBLIC_ENDPOINT_URL", "http://localhost:8333")
os.environ.setdefault("S3_ACCESS_KEY_ID", "offline-placeholder-key")
os.environ.setdefault("S3_SECRET_ACCESS_KEY", "offline-placeholder-secret")

from loamgrid_api.main import create_app  # noqa: E402
from loamgrid_core.config import Settings  # noqa: E402


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    output_path = repo_root / "packages" / "contracts" / "openapi.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(settings=settings, skip_infra_init=True)
    spec = app.openapi()

    output_path.write_text(
        json.dumps(spec, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Exported OpenAPI schema to {output_path}")


if __name__ == "__main__":
    main()
