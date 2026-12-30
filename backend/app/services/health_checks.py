import http.client
import ipaddress
import os
import ssl
import socket
import time
from urllib.parse import urlsplit


def _resolve_public(url: str, resolver=socket.getaddrinfo, route_localhost: bool = False) -> tuple[object, str]:
    if len(url) > 2048:
        raise ValueError("URL is too long")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Use an HTTP(S) URL without credentials or a fragment")
    host = parsed.hostname.rstrip(".").lower()
    allow_local = os.getenv("HEALTH_CHECK_ALLOW_LOCAL", "true").lower() == "true"
    is_local_name = host == "localhost" or host.endswith(".localhost") or host.endswith(".local")
    if is_local_name and not allow_local:
        raise ValueError("Local destinations are not allowed")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    # Inside Docker, localhost/127.0.0.1 refers to the container; route to host.docker.internal if present
    if route_localhost and (host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".localhost")):
        try:
            gateway_addrs = [ipaddress.ip_address(item[4][0]) for item in resolver("host.docker.internal", port, type=socket.SOCK_STREAM)]
            if gateway_addrs:
                return parsed, str(gateway_addrs[0])
        except (OSError, ValueError, IndexError):
            pass
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(item[4][0]) for item in resolver(host, port, type=socket.SOCK_STREAM)]
        except (OSError, ValueError, IndexError) as exc:
            if is_local_name and allow_local:
                addresses = [ipaddress.ip_address("127.0.0.1")]
            else:
                raise ValueError("URL host could not be resolved") from exc
    allowed_hosts = {item.strip().lower() for item in os.getenv("HEALTH_CHECK_ALLOWED_HOSTS", "").split(",") if item.strip()}
    if not addresses or (not allow_local and host not in allowed_hosts and any(not address.is_global for address in addresses)):
        raise ValueError("Only public IP destinations are allowed")
    return parsed, str(addresses[0])


def validate_url(url: str, resolver=socket.getaddrinfo) -> str:
    _resolve_public(url, resolver)
    return url


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: int):
        super().__init__(host, port, timeout=timeout)
        self.ip = ip

    def connect(self):
        self.sock = socket.create_connection((self.ip, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: int):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        raw = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def check_service(url: str, timeout: int, expected_status: str, expected_body: str | None = None) -> dict:
    started = time.monotonic()
    try:
        parsed, ip = _resolve_public(url, route_localhost=True)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        host = parsed.hostname
        cls = _PinnedHTTPS if parsed.scheme == "https" else _PinnedHTTP
        request_path = parsed.path or "/"
        if parsed.query:
            request_path += "?" + parsed.query
        client = cls(host, port, ip, min(timeout, 10))
        try:
            client.request("GET", request_path, headers={"Host": parsed.netloc, "User-Agent": "CTUG-Server-Monitor/1.0"})
            response = client.getresponse()
            status = response.status
            body = response.read(65537)
        finally:
            client.close()
        accepted = expected_status == str(status)
        if "-" in expected_status:
            low, high = expected_status.split("-", 1)
            accepted = int(low) <= status <= int(high)
        if expected_body and expected_body.encode() not in body[:65536]:
            accepted = False
        return {
            "status": "up" if accepted else "down",
            "status_code": status,
            "response_time_ms": (time.monotonic() - started) * 1000,
            "error_message": None if accepted else "Unexpected response",
        }
    except (OSError, http.client.HTTPException, ValueError, TimeoutError) as exc:
        return {
            "status": "down", "status_code": None,
            "response_time_ms": (time.monotonic() - started) * 1000,
            "error_message": type(exc).__name__,
        }
