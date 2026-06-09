"""Finders package — each finder returns list[dict] ready for upsert_lead."""
from .linkedin import find_linkedin_leads
from .hn import find_hn_leads
from .manual import find_manual_leads
from .serpapi_linkedin import find_serpapi_linkedin_leads

__all__ = ["find_linkedin_leads", "find_hn_leads", "find_manual_leads", "find_serpapi_linkedin_leads"]
