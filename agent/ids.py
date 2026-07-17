import hashlib
import re
import secrets
import string
import uuid
from datetime import datetime, timezone


def compute_job_id(source: str, company: str, title: str) -> str:
    raw = f"{source}|{company.strip().lower()}|{title.strip().lower()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"job_{digest}"


def compute_dedupe_key(company: str, title: str) -> str:
    raw = f"{_normalize_for_dedupe(company)}|{_normalize_for_dedupe(title)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    return f"dk_{digest}"


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"run_{stamp}_{secrets.token_hex(2)}"


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _normalize_for_dedupe(value: str) -> str:
    no_punctuation = value.translate(str.maketrans("", "", string.punctuation))
    collapsed = re.sub(r"\s+", " ", no_punctuation.lower()).strip()
    return collapsed
