"""
Manual lead import — accepts a list of dicts or a CSV string.
Used by the /api/leads/import endpoint for paste-in or file upload flows.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

_REQUIRED = {"name", "company", "url"}
_OPTIONAL_DEFAULTS = {
    "role": None,
    "location": None,
    "source": "manual",
    "description": None,
    "company_size": None,
    "industry": None,
    "pain_hypothesis": None,
}


def parse_csv(csv_text: str) -> list[dict]:
    """
    Parse a CSV string into lead dicts.
    Required columns: name, company, url
    Optional: role, location, source, description, company_size, industry, pain_hypothesis
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    leads = []
    for i, row in enumerate(reader, start=1):
        row = {k.strip().lower(): v.strip() for k, v in row.items()}
        missing = _REQUIRED - set(row.keys())
        if missing:
            logger.warning(f"[manual] Row {i} missing required fields {missing} — skipping")
            continue
        if not row["url"].startswith("http"):
            row["url"] = "https://" + row["url"]

        lead = {**_OPTIONAL_DEFAULTS, **{k: v or None for k, v in row.items()}}
        lead["found_at"] = datetime.utcnow()
        leads.append(lead)

    logger.info(f"[manual] Parsed {len(leads)} leads from CSV")
    return leads


def find_manual_leads(lead_list: list[dict] | None = None) -> list[dict]:
    """Normalise a list of manually supplied lead dicts."""
    if not lead_list:
        return []
    out = []
    for d in lead_list:
        lead = {**_OPTIONAL_DEFAULTS, **d}
        if not all(lead.get(f) for f in _REQUIRED):
            logger.warning(f"[manual] Lead missing required fields: {d} — skipping")
            continue
        lead.setdefault("found_at", datetime.utcnow())
        out.append(lead)
    return out
