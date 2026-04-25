from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime
import hashlib
import re


NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    lowered = value.strip().lower()
    return NON_ALNUM_RE.sub("-", lowered).strip("-")


def clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    return re.sub(r"\s+", " ", value).strip() or None


def parse_float(value: str | None) -> float | None:
    if not value:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", value.replace(",", ""))
    if not match:
        return None
    return float(match.group(0))


def parse_percent(value: str | None) -> float | None:
    return parse_float(value)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_date_text(value: str | None) -> datetime | None:
    value = clean_text(value)
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        pass
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def extract_value_and_unit(value: str | None) -> tuple[float | None, str | None, str | None]:
    text = clean_text(value)
    if not text:
        return None, None, None
    match = re.match(r"^(-?\d+(?:\.\d+)?)\s*([A-Za-z%/]+)?$", text)
    if match:
        return float(match.group(1)), text, match.group(2)
    return parse_float(text), text, None
