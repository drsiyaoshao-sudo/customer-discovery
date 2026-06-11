"""
Generic configuration loader.
Company-specific defaults live in data/config_private.json (gitignored).
All values are first-run defaults; override any of them via the web UI settings page.
"""
import json
import os

_PRIVATE: dict = {}
_private_path = os.path.join(os.path.dirname(__file__), "data", "config_private.json")
if os.path.exists(_private_path):
    with open(_private_path) as _f:
        _PRIVATE = json.load(_f)

DEFAULT_PRODUCT_DESCRIPTION: str = _PRIVATE.get("product_description", "")
DEFAULT_ICP_DEFINITION: str = _PRIVATE.get("icp_definition", "")
DEFAULT_SEGMENTS: list = _PRIVATE.get("segments", [])
LINKEDIN_QUERIES: list = _PRIVATE.get("linkedin_queries", [])
HN_QUERIES: list = _PRIVATE.get("hn_queries", [])
DEFAULT_HYPOTHESES: list = _PRIVATE.get("hypotheses", [
    {"code": "H1", "title": "Hypothesis 1", "description": ""},
    {"code": "H2", "title": "Hypothesis 2", "description": ""},
    {"code": "H3", "title": "Hypothesis 3", "description": ""},
    {"code": "H4", "title": "Hypothesis 4", "description": ""},
    {"code": "H5", "title": "Hypothesis 5", "description": ""},
    {"code": "H6", "title": "Hypothesis 6", "description": ""},
])

# Score thresholds
SCORE_EXCELLENT = 80
SCORE_GOOD = 60

# Daily Claude cap
DAILY_CLAUDE_CAP = 50
