import hmac
import os
from pathlib import Path
from typing import Optional

from fastapi import Header

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_env_file() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path)
    except ImportError:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()


class AuthError(Exception):
    def __init__(self, status_code: int, error: str, detail: str):
        self.status_code = status_code
        self.error = error
        self.detail = detail
        super().__init__(detail)


def get_admin_key() -> str:
    return os.getenv("ADMIN_KEY", "fp_admin_local_dev_9x4k2m")


def get_client_key() -> str:
    return os.getenv("CLIENT_KEY", "fp_client_demo_2026")


def _matches(provided: Optional[str], expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def require_client(
    x_client_key: Optional[str] = Header(default=None, alias="X-Client-Key"),
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> str:
    if not x_client_key and not x_admin_key:
        raise AuthError(401, "missing_key", "Provide X-Client-Key or X-Admin-Key header.")

    if _matches(x_admin_key, get_admin_key()):
        return "admin"
    if _matches(x_client_key, get_client_key()):
        return "client"

    raise AuthError(403, "invalid_key", "The API key is not valid.")


def require_admin(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    x_client_key: Optional[str] = Header(default=None, alias="X-Client-Key"),
) -> str:
    if not x_admin_key and not x_client_key:
        raise AuthError(401, "missing_key", "Admin key required in X-Admin-Key header.")

    if _matches(x_admin_key, get_admin_key()):
        return "admin"

    raise AuthError(403, "forbidden", "Admin key required for this action.")
