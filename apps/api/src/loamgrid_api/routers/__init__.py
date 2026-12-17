# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from loamgrid_api.routers.health import router as health_router
from loamgrid_api.routers.methodology import router as methodology_router

__all__ = ["health_router", "methodology_router"]
