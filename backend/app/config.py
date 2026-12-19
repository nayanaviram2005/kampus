from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The single .env lives at the repository root, so locate it from this file, not the cwd.
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Configuration comes from environment variables or the repository-root .env file."""

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    app_env: str = "dev"
    database_url: str = "postgresql+psycopg://campus:change-me@localhost:5432/campus"

    # Signs gate-pass QR codes. The default is for development only; see qr.py.
    qr_secret: str = "dev-only-qr-secret-change-me"  # noqa: S105
    public_base_url: str = "http://localhost:5173"
    session_hours: int = 12
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    # Per client address, per minute. In-process, so with N replicas the real limit is N times
    # this; the reverse proxy (block 13) enforces the shared limit.
    login_requests_per_minute: int = 10
    # When true, staff with a powerful role must enrol an authenticator app before anything else.
    # Off in the demo so seeded accounts keep working; switch on with REQUIRE_STAFF_2FA=true.
    require_staff_2fa: bool = False
    # The 3-digit college code (digits 5 to 7 of a registration number) this installation serves.
    # When set, students of any other college can neither be imported nor sign in, so one college's
    # data cannot leak into another's. Run one installation per college. Empty = no lock (the demo).
    college_code: str = ""
    # The SMS provider signs its webhook calls with this. Empty means inbound SMS is refused
    # outside development.
    sms_webhook_secret: str = ""  # noqa: S105
    # The payment gateway signs its webhook calls with this; the gateway page it sends students to.
    payment_webhook_secret: str = ""  # noqa: S105
    payment_gateway_url: str = ""
    # Requests running at once per worker; the rest queue briefly. Must stay below the database
    # pool (40) and the thread pool (40).
    max_concurrent_requests: int = 30
    # Where complaint photos are kept (a mounted volume in production).
    upload_dir: str = str(Path(__file__).resolve().parents[2] / "uploads")
    # Browser origins allowed to call the API directly; empty means same-origin only.
    cors_origins: str = ""


settings = Settings()
