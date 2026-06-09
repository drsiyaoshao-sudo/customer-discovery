"""
LinkedIn lead finder via Google Custom Search API (site:linkedin.com/in).
Requires GOOGLE_CSE_KEY and GOOGLE_CSE_ID in .env.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)

_CSE_URL = "https://www.googleapis.com/customsearch/v1"


def _search(query: str, max_results: int = 10) -> list[dict]:
    key = os.getenv("GOOGLE_CSE_KEY", "")
    cx  = os.getenv("GOOGLE_CSE_ID", "")
    if not key or not cx:
        return []
    try:
        results = []
        for start in range(1, min(max_results, 100) + 1, 10):
            num = min(10, max_results - len(results))
            if num <= 0:
                break
            params = {
                "key":   key,
                "cx":    cx,
                "q":     f"site:linkedin.com/in {query}",
                "num":   num,
                "start": start,
            }
            resp = httpx.get(_CSE_URL, params=params, timeout=15)
            if resp.status_code != 200:
                logger.warning(f"[linkedin] CSE returned {resp.status_code}: {resp.text[:200]}")
                break
            data = resp.json()
            items = data.get("items", [])
            results.extend(items)
            if len(items) < 10:
                break
        return results
    except Exception as e:
        logger.warning(f"[linkedin] Google CSE failed for '{query}': {e}")
        return []


def _parse_linkedin_title(title: str) -> tuple[str, str | None, str]:
    """Parse 'John Doe - VP Eng at Acme | LinkedIn' → (name, role, company)."""
    title = title.replace("| LinkedIn", "").replace("- LinkedIn", "").strip()
    if " - " in title:
        name, rest = title.split(" - ", 1)
        rest = rest.strip()
        if " at " in rest:
            role, company = rest.rsplit(" at ", 1)
            return name.strip(), role.strip(), company.strip()
        return name.strip(), rest or None, ""
    return title.strip(), None, ""


def find_linkedin_leads(queries: list[str], max_per_query: int = 10) -> list[dict]:
    if not os.getenv("GOOGLE_CSE_KEY") or not os.getenv("GOOGLE_CSE_ID"):
        logger.info("[linkedin] GOOGLE_CSE_KEY or GOOGLE_CSE_ID not set — skipping.")
        return []

    all_leads: list[dict] = []
    seen: set[str] = set()

    for query in queries:
        logger.info(f"[linkedin] Searching: {query}")
        items = _search(query, max_per_query)
        for item in items:
            link = item.get("link", "")
            if "linkedin.com/in/" not in link or link in seen:
                continue
            seen.add(link)
            name, role, company = _parse_linkedin_title(item.get("title", ""))
            all_leads.append({
                "name":        name or "Unknown",
                "company":     company or "Unknown",
                "role":        role,
                "url":         link,
                "source":      "linkedin",
                "description": item.get("snippet", ""),
                "found_at":    datetime.utcnow(),
            })
        time.sleep(0.3)   # stay well under quota

    logger.info(f"[linkedin] Found {len(all_leads)} leads across {len(queries)} queries")
    return all_leads
