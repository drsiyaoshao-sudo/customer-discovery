"""LinkedIn lead finder via SerpAPI Google search."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)


def _parse_title(title: str) -> tuple[str, str | None, str]:
    """Parse 'Name - Role at Company | LinkedIn' → (name, role, company)."""
    for suffix in (" | LinkedIn", "- LinkedIn", "| LinkedIn"):
        title = title.replace(suffix, "").strip()
    # "Name - Role at Company" or "Name - Company"
    if " - " in title:
        parts = title.split(" - ", 1)
        name = parts[0].strip()
        rest = parts[1].strip()
        if " at " in rest:
            role, company = rest.split(" at ", 1)
            return name, role.strip(), company.strip()
        return name, None, rest
    return title.strip(), None, ""


def _search(query: str, max_results: int = 10) -> list[dict]:
    key = os.getenv("SERPAPI_KEY", "")
    if not key:
        return []
    try:
        resp = httpx.get(
            "https://serpapi.com/search",
            params={
                "engine": "google",
                "q": f"site:linkedin.com/in {query}",
                "api_key": key,
                "num": min(max_results, 10),
            },
            timeout=15,
        )
        if resp.status_code != 200:
            logger.warning(f"[serpapi] HTTP {resp.status_code}: {resp.text[:200]}")
            return []
        return resp.json().get("organic_results", [])
    except Exception as e:
        logger.warning(f"[serpapi] Request failed: {e}")
        return []


def find_serpapi_linkedin_leads(queries: list[str], max_per_query: int = 10) -> list[dict]:
    """Search LinkedIn profiles via SerpAPI. Returns [] if SERPAPI_KEY not set."""
    if not os.getenv("SERPAPI_KEY", ""):
        logger.warning("[serpapi] SERPAPI_KEY not set — skipping LinkedIn search")
        return []

    seen_urls: set[str] = set()
    results: list[dict] = []

    for query in queries:
        items = _search(query, max_results=max_per_query)
        for item in items:
            url = item.get("link", "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            name, role, company = _parse_title(item.get("title", ""))
            if not name:
                continue
            results.append({
                "name": name,
                "company": company or name,
                "role": role,
                "url": url,
                "source": "linkedin",
                "description": item.get("snippet", ""),
                "found_at": datetime.utcnow(),
            })
        time.sleep(0.3)

    logger.info(f"[serpapi] Found {len(results)} LinkedIn leads across {len(queries)} queries")
    return results
