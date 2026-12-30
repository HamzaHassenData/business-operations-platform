"""Create local Docker settings on first use."""

import secrets
from pathlib import Path

if not Path(".env").exists():
    with open(".env", "x") as settings:
        for key in ("DB_PASSWORD", "SECRET_KEY"):
            print(f"{key}={secrets.token_hex(32)}", file=settings)
