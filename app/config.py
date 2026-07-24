from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    APP_NAME: str = "校园食堂餐具卫生追溯服务"
    APP_VERSION: str = "1.0.0"
    PORT: int = int(os.getenv("TRAYTRACE_PORT", "8149"))
    DATABASE_URL: str = os.getenv(
        "TRAYTRACE_DB_URL",
        "sqlite:///" + os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "traytrace.db"),
    )
    JWT_SECRET: str = os.getenv("TRAYTRACE_JWT_SECRET", "traytrace-dev-secret-change-me-2026")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = int(os.getenv("TRAYTRACE_JWT_EXPIRE_HOURS", "12"))

    DEFAULT_MIN_DISINFECTION_SECONDS: int = 1800
    DEFAULT_BREAKAGE_RATIO_THRESHOLD: float = 0.03
    DEFAULT_CLEANLINESS_MIN_SCORE: int = 80
    DEFAULT_ANOMALY_CLUSTER_HOURS: int = 24
    DEFAULT_ANOMALY_CLUSTER_THRESHOLD: int = 3
    DEFAULT_TEAM_TIMEOUT_SECONDS: int = 7200


settings = Settings()
