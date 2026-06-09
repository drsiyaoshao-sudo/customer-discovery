"""Dynamic ICP profile loader — reads from DB UserSettings, falls back to config defaults."""
from __future__ import annotations

import json
from config import DEFAULT_PRODUCT_DESCRIPTION, DEFAULT_ICP_DEFINITION, DEFAULT_SEGMENTS, LINKEDIN_QUERIES


def get_product_description(settings=None) -> str:
    if settings and settings.product_description.strip():
        return settings.product_description.strip()
    return DEFAULT_PRODUCT_DESCRIPTION.strip()


def get_icp_definition(settings=None) -> str:
    if settings and settings.icp_definition.strip():
        return settings.icp_definition.strip()
    return DEFAULT_ICP_DEFINITION.strip()


def get_target_segments(settings=None) -> list[str]:
    if not settings:
        return DEFAULT_SEGMENTS
    try:
        segments = json.loads(settings.target_segments or "[]")
        if segments:
            return segments
    except (ValueError, TypeError):
        pass
    return DEFAULT_SEGMENTS


def get_linkedin_queries(settings=None) -> list[str]:
    """Build LinkedIn search queries from target segments."""
    segments = get_target_segments(settings)
    if not segments:
        return LINKEDIN_QUERIES
    return segments[:8]
