from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from urllib.parse import urlparse


def evidence_key(family: str, url: str) -> str:
    digest = hashlib.sha256(f"{family.strip()}|{url.strip()}".encode("utf-8")).hexdigest()
    return digest[:20]


def parse_reviewed_evidence(value: object) -> set[str]:
    if isinstance(value, (list, tuple, set)):
        return {str(item) for item in value if str(item)}
    if not isinstance(value, str) or not value.strip():
        return set()
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return set()
    if not isinstance(parsed, list):
        return set()
    return {item for item in parsed if isinstance(item, str) and item}


def distinct_reviewed_families(
    evidence: Iterable[Mapping[str, str]],
    reviewed_keys: set[str],
) -> set[str]:
    return {
        str(item.get("family", ""))
        for item in evidence
        if item.get("key") in reviewed_keys and item.get("family")
    }


def is_http_url(value: str) -> bool:
    try:
        parsed = urlparse((value or "").strip())
        return parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        return False
