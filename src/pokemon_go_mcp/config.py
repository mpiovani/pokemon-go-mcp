import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    refresh_seconds: int = 900
    log_level: str = "INFO"
    bearer_token: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        bearer_token = os.getenv("MCP_BEARER_TOKEN")
        if bearer_token is not None and not bearer_token.strip():
            raise ValueError("MCP_BEARER_TOKEN must not be empty when set")
        return cls(
            host=os.getenv("MCP_HOST", "0.0.0.0"),
            port=int(os.getenv("MCP_PORT", "8000")),
            refresh_seconds=max(30, int(os.getenv("DATA_REFRESH_SECONDS", "900"))),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            bearer_token=bearer_token,
        )
