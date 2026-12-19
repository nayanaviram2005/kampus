"""Signed gate-pass tokens. The QR code holds only: version, pass reference, valid-from, valid-to
and a signature. No name or number is inside it, so a photographed QR reveals nothing, and a
forged or edited one fails the signature. Whether it is still usable (not yet used, not
withdrawn) is decided by the pass's state in the database, not by the token."""

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import settings

VERSION = "GP1"
_DEV_SECRET = "dev-only-qr-secret-change-me"  # noqa: S105
_REF = re.compile(r"^[A-Z]{2,4}-\d{4}-\d{6}$")


class BadToken(Exception):
    pass


@dataclass(frozen=True)
class PassToken:
    reference: str
    not_before: datetime
    not_after: datetime


def _secret() -> bytes:
    if settings.app_env != "dev" and settings.qr_secret == _DEV_SECRET:
        raise RuntimeError("set QR_SECRET to a long random value outside development")
    return settings.qr_secret.encode()


def _sign(ref: str, nbf: int, exp: int) -> str:
    mac = hmac.new(_secret(), f"{VERSION}|{ref}|{nbf}|{exp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode().rstrip("=")


def issue(reference: str, not_before: datetime, not_after: datetime) -> str:
    nbf, exp = int(not_before.timestamp()), int(not_after.timestamp())
    return f"{VERSION}.{reference}.{nbf}.{exp}.{_sign(reference, nbf, exp)}"


def verify(token: str) -> PassToken:
    """Checks shape and signature only. Raises BadToken for anything else."""
    parts = (token or "").strip().split(".")
    if len(parts) != 5 or parts[0] != VERSION:
        raise BadToken("not a gate-pass code")
    _, ref, nbf, exp, sig = parts
    if not _REF.match(ref) or not (nbf.isdigit() and exp.isdigit()):
        raise BadToken("not a gate-pass code")
    if not hmac.compare_digest(sig, _sign(ref, int(nbf), int(exp))):
        raise BadToken("signature does not match")
    return PassToken(
        ref, datetime.fromtimestamp(int(nbf), UTC), datetime.fromtimestamp(int(exp), UTC)
    )


# ---- certificate verification codes (printed on a certificate, checked by anyone) ----

CERT_VERSION = "CV1"
_CERT_REF = re.compile(r"^CRT-\d{4}-\d{6}$")


def _cert_sign(ref: str, issued: int) -> str:
    mac = hmac.new(_secret(), f"{CERT_VERSION}|{ref}|{issued}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode().rstrip("=")


def issue_certificate(reference: str, issued_at: datetime) -> str:
    stamp = int(issued_at.timestamp())
    return f"{CERT_VERSION}.{reference}.{stamp}.{_cert_sign(reference, stamp)}"


def verify_certificate(token: str) -> tuple[str, datetime]:
    """Returns (reference, issued_at) if the signature is genuine. Raises BadToken otherwise.
    Whether the certificate is still valid (not revoked) is read from the database."""
    parts = (token or "").strip().split(".")
    if len(parts) != 4 or parts[0] != CERT_VERSION:
        raise BadToken("not a certificate code")
    _, ref, stamp, sig = parts
    if not _CERT_REF.match(ref) or not stamp.isdigit():
        raise BadToken("not a certificate code")
    if not hmac.compare_digest(sig, _cert_sign(ref, int(stamp))):
        raise BadToken("signature does not match")
    return ref, datetime.fromtimestamp(int(stamp), UTC)


# ---- payment receipt codes (printed on a receipt, checked by anyone) ----

RECEIPT_VERSION = "RC1"
_RECEIPT_REF = re.compile(r"^RCP-\d{4}-\d{6}$")


def _receipt_sign(ref: str, stamp: int) -> str:
    mac = hmac.new(_secret(), f"{RECEIPT_VERSION}|{ref}|{stamp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:16]).decode().rstrip("=")


def issue_receipt(receipt_no: str, paid_at: datetime) -> str:
    stamp = int(paid_at.timestamp())
    return f"{RECEIPT_VERSION}.{receipt_no}.{stamp}.{_receipt_sign(receipt_no, stamp)}"


def verify_receipt(token: str) -> tuple[str, datetime]:
    parts = (token or "").strip().split(".")
    if len(parts) != 4 or parts[0] != RECEIPT_VERSION:
        raise BadToken("not a receipt code")
    _, ref, stamp, sig = parts
    if not _RECEIPT_REF.match(ref) or not stamp.isdigit():
        raise BadToken("not a receipt code")
    if not hmac.compare_digest(sig, _receipt_sign(ref, int(stamp))):
        raise BadToken("signature does not match")
    return ref, datetime.fromtimestamp(int(stamp), UTC)


HALLTICKET_VERSION = "HT1"
_HT_PART = re.compile(r"^\d{1,9}$")


def _ht_sign(exam_id: int, reg: str) -> str:
    mac = hmac.new(_secret(), f"{HALLTICKET_VERSION}|{exam_id}|{reg}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()[:12]).decode().rstrip("=")


def issue_hallticket(exam_id: int, registration_no: str) -> str:
    return f"{HALLTICKET_VERSION}.{exam_id}.{registration_no}.{_ht_sign(exam_id, registration_no)}"


def verify_hallticket(token: str) -> tuple[int, str]:
    parts = (token or "").strip().split(".")
    if len(parts) != 4 or parts[0] != HALLTICKET_VERSION:
        raise BadToken("not a hall ticket code")
    _, exam, reg, sig = parts
    if not _HT_PART.match(exam) or not re.match(r"^\d{10}$", reg):
        raise BadToken("not a hall ticket code")
    if not hmac.compare_digest(sig, _ht_sign(int(exam), reg)):
        raise BadToken("signature does not match")
    return int(exam), reg


ID_VERSION = "ID1"


def _id_sign(kind: str, key: str) -> str:
    mac = hmac.new(_secret(), f"{ID_VERSION}|{kind}|{key}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()[:12]).decode().rstrip("=")


def issue_idcard(kind: str, key: str) -> str:
    """A digital ID card code: who (student or staff) and the typed key, signed. No other data."""
    return f"{ID_VERSION}.{kind}.{key}.{_id_sign(kind, key)}"


def verify_idcard(token: str) -> tuple[str, str]:
    parts = (token or "").strip().split(".")
    if len(parts) != 4 or parts[0] != ID_VERSION or parts[1] not in ("student", "staff"):
        raise BadToken("not an ID card code")
    _, kind, key, sig = parts
    if not re.match(r"^[A-Za-z0-9-]{3,20}$", key):
        raise BadToken("not an ID card code")
    if not hmac.compare_digest(sig, _id_sign(kind, key)):
        raise BadToken("signature does not match")
    return kind, key


VOL_VERSION = "VC1"


def _vol_sign(program_id: int, reg: str, hours: int) -> str:
    mac = hmac.new(_secret(), f"{VOL_VERSION}|{program_id}|{reg}|{hours}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()[:14]).decode().rstrip("=")


def issue_volunteer(program_id: int, registration_no: str, hours: int) -> str:
    """A completion code for NSS, NCC and the like: who, which programme, how many hours."""
    sig = _vol_sign(program_id, registration_no, hours)
    return f"{VOL_VERSION}.{program_id}.{registration_no}.{hours}.{sig}"


def verify_volunteer(token: str) -> tuple[int, str, int]:
    parts = (token or "").strip().split(".")
    if len(parts) != 5 or parts[0] != VOL_VERSION:
        raise BadToken("not a volunteer certificate code")
    _, pid, reg, hours, sig = parts
    if not _HT_PART.match(pid) or not _HT_PART.match(hours) or not re.match(r"^\d{10}$", reg):
        raise BadToken("not a volunteer certificate code")
    if not hmac.compare_digest(sig, _vol_sign(int(pid), reg, int(hours))):
        raise BadToken("signature does not match")
    return int(pid), reg, int(hours)
