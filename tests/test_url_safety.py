from __future__ import annotations

import socket

import pytest

from app.enrichment.url_safety import UnsafeURL, validate_public_http_url


def fake_resolver(host, port, type):
    assert host == "example.com"
    assert port == 443
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
    ]


def test_accepts_public_https_host_with_public_dns_answer():
    url = "https://example.com/careers"
    assert validate_public_http_url(url, resolver=fake_resolver) == url


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "http://localhost/admin",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "https://user:pass@example.com/",
        "https://example.com:8443/",
    ],
)
def test_rejects_unsafe_url_syntax_and_literal_destinations(url):
    with pytest.raises(UnsafeURL):
        validate_public_http_url(url, resolver=fake_resolver)


def test_rejects_hostname_with_any_non_public_dns_answer():
    def mixed_resolver(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    with pytest.raises(UnsafeURL, match="non-public"):
        validate_public_http_url("https://example.com/", resolver=mixed_resolver)


def test_rejects_dns_resolution_failure():
    def failed_resolver(host, port, type):
        raise socket.gaierror("not found")

    with pytest.raises(UnsafeURL, match="could not be resolved"):
        validate_public_http_url("https://example.com/", resolver=failed_resolver)
