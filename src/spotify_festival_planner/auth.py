"""Persistent token storage for the Authorization Code OAuth flow."""

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

TOKEN_PATH = Path.home() / ".cache" / "spotify-festival-planner" / "tokens.json"


@dataclass
class TokenData:
    access_token: str
    refresh_token: str
    expires_at: float  # unix timestamp

    def is_expired(self) -> bool:
        return time.time() >= self.expires_at - 60  # 60-second buffer


def load_tokens() -> TokenData | None:
    if not TOKEN_PATH.exists():
        return None
    try:
        data = json.loads(TOKEN_PATH.read_text())
        return TokenData(**data)
    except Exception:
        return None


def save_tokens(tokens: TokenData) -> None:
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps(asdict(tokens), indent=2))


def clear_tokens() -> None:
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()
