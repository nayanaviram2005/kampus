"""Time-based one-time codes (RFC 6238), so staff can use any authenticator app. No SMS needed."""

import base64
import hashlib
import hmac
import secrets
import struct
import time

STEP = 30


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[off : off + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def check(
    secret: str, code: str, last_step: int | None = None, now: float | None = None
) -> int | None:
    """The step that matched (one step either side allowed for clock drift), or None. A step at or
    before last_step is refused, so a code seen once cannot be used again."""
    code = (code or "").strip().replace(" ", "")
    if len(code) != 6 or not code.isdigit():
        return None
    cur = int((now if now is not None else time.time()) // STEP)
    for step in (cur - 1, cur, cur + 1):
        fresh = last_step is None or step > last_step
        if hmac.compare_digest(_code(secret, step), code) and fresh:
            return step
    return None


def uri(secret: str, account: str, issuer: str = "BPUT KAMPUS") -> str:
    from urllib.parse import quote

    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"


def new_recovery_codes(n: int = 8) -> list[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(n)]


def hash_recovery(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace(" ", "").encode()).hexdigest()
