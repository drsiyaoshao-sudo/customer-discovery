"""
Standalone cron script — runs the find + score pipeline.
Called by system cron 3x daily (08:00, 13:00, 20:00 local).

Usage:
  /path/to/python cron_runner.py
  /path/to/python cron_runner.py --score-only
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# Ensure we run from the project directory so relative DB path works
os.chdir(Path(__file__).parent)

# Load .env before any other imports
from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [cron] %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("cron.log"),
    ],
)
logger = logging.getLogger(__name__)


def run(score_only: bool = False):
    from database import create_db, engine, get_settings, upsert_lead
    from sqlmodel import Session
    from scorer import score_unscored_leads

    create_db()
    total_new = 0
    scored = 0

    if not score_only:
        from icp_profile import get_linkedin_queries
        from finders import find_serpapi_linkedin_leads, find_hn_leads

        with Session(engine) as sess:
            settings = get_settings(sess)
        queries = get_linkedin_queries(settings)

        leads_found = []
        leads_found.extend(find_serpapi_linkedin_leads(queries))
        leads_found.extend(find_hn_leads(queries[:3]))

        with Session(engine) as sess:
            for data in leads_found:
                _, created = upsert_lead(sess, data)
                if created:
                    total_new += 1
            scored = score_unscored_leads(sess)
    else:
        with Session(engine) as sess:
            scored = score_unscored_leads(sess)

    logger.info(
        f"Cron run complete — {datetime.now().strftime('%Y-%m-%d %H:%M')} | "
        f"new leads: {total_new} | scored: {scored}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--score-only", action="store_true",
                        help="Skip finding new leads; only score existing unscored ones")
    args = parser.parse_args()
    run(score_only=args.score_only)
