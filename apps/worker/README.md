# LoamGrid Worker

Out-of-band Python worker executing durable PostgreSQL `jobs` via `FOR UPDATE SKIP LOCKED`.
Supports both local polling (`poll`) and $0 cloud GitHub Actions drain (`run-once --drain`).
