"""
Hacker News lead finder.
Searches HN Algolia API for Show HN / Ask HN posts from founders and practitioners
who signal pain in our ICP domain. Each matching post becomes a lead.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)

_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"


def _search_hn(query: str, max_results: int = 10) -> list[dict]:
    try:
        params = {
            "query": query,
            "tags": "story",
            "hitsPerPage": max_results,
        }
        resp = httpx.get(_ALGOLIA_URL, params=params, timeout=10)
        data = resp.json()
        return data.get("hits", [])
    except Exception as e:
        logger.warning(f"[hn] Search failed for '{query}': {e}")
        return []


def find_hn_leads(queries: list[str], max_per_query: int = 10) -> list[dict]:
    """
    Search HN for posts matching each query.
    Each post's author is treated as a potential lead (founder / practitioner signalling pain).
    """
    all_leads = []
    seen_urls: set[str] = set()

    for query in queries:
        logger.info(f"[hn] Searching: {query}")
        hits = _search_hn(query, max_per_query)

        for hit in hits:
            author = hit.get("author", "")
            story_id = hit.get("objectID", "")
            title = hit.get("title", "")
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={story_id}"
            hn_url = f"https://news.ycombinator.com/item?id={story_id}"

            if hn_url in seen_urls or not author:
                continue
            seen_urls.add(hn_url)

            all_leads.append({
                "name": author,
                "company": _infer_company(title, hit.get("story_text", "") or ""),
                "role": "HN Author",
                "url": hn_url,
                "source": "hn",
                "description": f"HN post: {title}\n\n{(hit.get('story_text') or '')[:500]}",
                "pain_hypothesis": _infer_pain(title),
                "found_at": datetime.utcnow(),
            })

        time.sleep(0.5)

    logger.info(f"[hn] Found {len(all_leads)} leads across {len(queries)} queries")
    return all_leads


def _infer_company(title: str, text: str) -> str:
    """Best-effort company extraction from HN post title."""
    import re
    # "Show HN: Acme – ..." pattern
    m = re.search(r"Show HN:\s*([^–\-–|]+)", title, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return "Unknown (HN)"


def _infer_pain(title: str) -> str:
    """Map title to a rough pain hypothesis."""
    title_lower = title.lower()
    if any(w in title_lower for w in ["contract", "legal", "compliance", "regulation"]):
        return "Legal/compliance workflow pain"
    if any(w in title_lower for w in ["patent", "ip", "intellectual property"]):
        return "IP management pain"
    if any(w in title_lower for w in ["audit", "risk", "due diligence"]):
        return "Risk and due diligence pain"
    return "General startup pain — needs discovery"
