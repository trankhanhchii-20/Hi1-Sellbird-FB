import base64
import hashlib
import hmac
import secrets
import time

from cryptography.fernet import Fernet

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=_N, r=_R, p=_P)
        return hmac.compare_digest(got, base64.b64decode(digest))
    except ValueError:
        return False


def encrypt(key: str, value: str) -> str:
    return Fernet(key.encode()).encrypt(value.encode()).decode()


def decrypt(key: str, value: str) -> str:
    return Fernet(key.encode()).decrypt(value.encode()).decode()


class LoginLimiter:
    """Chặn dò mật khẩu: tối đa `limit` lần sai trong `window` giây cho mỗi khóa (một tiến trình)."""

    def __init__(self, limit: int = 5, window: int = 900):
        self.limit, self.window, self.fails = limit, window, {}

    def blocked(self, key: str) -> bool:
        cutoff = time.monotonic() - self.window
        self.fails[key] = [t for t in self.fails.get(key, []) if t > cutoff]
        return len(self.fails[key]) >= self.limit

    def fail(self, key: str) -> None:
        self.fails.setdefault(key, []).append(time.monotonic())
