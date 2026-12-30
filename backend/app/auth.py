import base64
import hashlib
import hmac
import os
import secrets
import time

COOKIE_NAME = "ctug_session"
SESSION_SECONDS = 12 * 60 * 60


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    payload = f"pbkdf2_sha256:600000:{salt.hex()}:{digest.hex()}".encode()
    return base64.urlsafe_b64encode(payload).decode()


def verify_password(password: str, encoded: str) -> bool:
    try:
        payload = base64.urlsafe_b64decode(encoded).decode()
        algorithm, rounds, salt_hex, expected = payload.split(":")
        if algorithm != "pbkdf2_sha256" or int(rounds) != 600_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def valid_password_hash(encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = base64.urlsafe_b64decode(encoded).decode().split(":")
        return (
            algorithm == "pbkdf2_sha256"
            and int(rounds) == 600_000
            and len(bytes.fromhex(salt_hex)) == 16
            and len(bytes.fromhex(digest_hex)) == 32
        )
    except (ValueError, TypeError):
        return False


def validate_config() -> None:
    username = os.getenv("AUTH_USERNAME", "")
    if not username or ":" in username or not valid_password_hash(os.getenv("AUTH_PASSWORD_HASH", "")):
        raise RuntimeError("Set AUTH_USERNAME and a valid AUTH_PASSWORD_HASH before startup")
    if len(os.getenv("AUTH_SESSION_SECRET", "")) < 32:
        raise RuntimeError("AUTH_SESSION_SECRET must be at least 32 characters")
    if os.getenv("AUTH_COOKIE_SECURE", "true").lower() not in {"true", "false"}:
        raise RuntimeError("AUTH_COOKIE_SECURE must be true or false")
    for key in (
        "CPU_INTERVAL_SECONDS", "MEMORY_INTERVAL_SECONDS", "NETWORK_INTERVAL_SECONDS",
        "DISK_INTERVAL_SECONDS", "DOCKER_INTERVAL_SECONDS", "PROCESSES_INTERVAL_SECONDS",
        "SYSTEM_INTERVAL_SECONDS", "SERVICES_INTERVAL_SECONDS", "ALERTS_INTERVAL_SECONDS",
        "RETENTION_INTERVAL_SECONDS",
    ):
        try:
            value = int(os.getenv(key, "1"))
        except ValueError as exc:
            raise RuntimeError(f"{key} must be an integer") from exc
        if not 1 <= value <= 86400:
            raise RuntimeError(f"{key} must be between 1 and 86400")
    for key in ("RAW_RETENTION_DAYS", "SERVICE_RETENTION_DAYS", "ALERT_RETENTION_DAYS", "EVENT_RETENTION_DAYS", "ROLLUP_RETENTION_DAYS"):
        try:
            value = int(os.getenv(key, "14"))
        except ValueError as exc:
            raise RuntimeError(f"{key} must be an integer") from exc
        if not 1 <= value <= 3650:
            raise RuntimeError(f"{key} must be between 1 and 3650")


def issue_session(username: str, secret: str, now: int | None = None) -> str:
    expiry = (now or int(time.time())) + SESSION_SECONDS
    payload = f"{username}:{expiry}:{secrets.token_urlsafe(12)}".encode()
    encoded = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def valid_session(token: str | None, username: str, secret: str, now: int | None = None) -> bool:
    if not token or "." not in token:
        return False
    encoded, signature = token.rsplit(".", 1)
    expected = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return False
    try:
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        token_user, expiry, _ = payload.split(":", 2)
        return token_user == username and int(expiry) > (now or int(time.time()))
    except (ValueError, UnicodeDecodeError):
        return False
