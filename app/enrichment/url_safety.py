from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURL(ValueError):
    """Raised when a URL could reach a non-public or unsupported destination."""


def validate_public_http_url(
    url: str,
    resolver=socket.getaddrinfo,
) -> str:
    """Validate HTTP(S) URL syntax, port and all currently resolved IPs.

    This is a destination pre-check. It is not a complete DNS-rebinding defence
    because a normal HTTP transport performs its own DNS lookup at connection
    time. Production exposure to untrusted URL input must additionally pin the
    validated address at connection time or enforce equivalent network egress
    controls.
    """
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise UnsafeURL("URL is empty or exceeds the allowed length")

    try:
        parsed = urlsplit(url.strip())
        port = parsed.port
    except ValueError as exc:
        raise UnsafeURL("URL is malformed") from exc

    if parsed.scheme.lower() not in {"http", "https"}:
        raise UnsafeURL("Only HTTP and HTTPS URLs are permitted")
    if not parsed.hostname:
        raise UnsafeURL("URL must contain a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeURL("URLs containing credentials are not permitted")

    hostname = parsed.hostname.rstrip(".").lower()
    if not hostname or hostname == "localhost" or hostname.endswith(
        (".localhost", ".local", ".internal", ".test", ".invalid")
    ):
        raise UnsafeURL("Local or reserved hostnames are not permitted")

    effective_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    if effective_port not in {80, 443}:
        raise UnsafeURL("Only standard HTTP and HTTPS ports are permitted")

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if not literal_ip.is_global:
            raise UnsafeURL("Non-public IP destinations are not permitted")
        return url.strip()

    try:
        answers = resolver(hostname, effective_port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURL("Hostname could not be resolved safely") from exc

    addresses: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for answer in answers:
        try:
            address = ipaddress.ip_address(answer[4][0])
        except (IndexError, TypeError, ValueError):
            continue
        addresses.add(address)

    if not addresses:
        raise UnsafeURL("Hostname did not resolve to a usable address")
    if any(not address.is_global for address in addresses):
        raise UnsafeURL("Hostname resolves to a non-public IP destination")

    return url.strip()
