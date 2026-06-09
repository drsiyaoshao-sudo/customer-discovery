# Customer Discovery Pipeline

A lightweight CRM for running structured customer discovery. Add leads manually or auto-discover via SerpAPI, score them against your ICP with Claude (or a keyword fallback), track calls, and apply bias debiasing to interview results.

**URL:** http://localhost:8003  
**Stack:** FastAPI · SQLite · SQLModel · Tailwind · Alpine.js

---

## Setup

```bash
cd ~/customer-discovery

# Install Python dependencies
~/opt/anaconda3/bin/pip install -r requirements.txt

# System dep for audio transcription (m4a/mp3 support)
brew install ffmpeg

# Pre-download Whisper model (~150 MB, one-time)
~/opt/anaconda3/bin/python -c "import whisper; whisper.load_model('base')"

# Configure keys
cp .env.example .env   # then fill in values
```

**.env keys:**

| Key | Purpose |
|-----|---------|
| `ANTHROPIC_API_KEY` | Claude ICP scoring — falls back to keyword scorer if empty |
| `SERPAPI_KEY` | LinkedIn lead auto-discovery — optional, leave empty to use manual-only |

## Run

```bash
cd ~/customer-discovery
~/opt/anaconda3/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8003 --reload
```

---

## Features

### ICP Settings (`/settings`)
Configure everything before you start:
- **Your name** and **product description** — Claude uses these as scoring context
- **ICP definition** — describe your ideal customer: company profile, buyer persona, pain signals, anti-ICP
- **Target segments** — one per line, used as LinkedIn search queries
- **Hypotheses (H1–H6)** — define the pain hypotheses you are testing. Short title + one-line description. These labels appear on every lead's scorecard and discovery questions.

### Lead Pool (`/`)
- **Manual add** (`/add`) — paste a profile, get ICP-scored instantly
- **Bulk CSV import** — `name, company, url` required; `role, location, vertical, description` optional
- **Find Leads** (sidebar button) — searches LinkedIn via SerpAPI + HN Algolia, deduplicates, scores new leads in the background
- Filter by status, source, min score; sort by score / date / company

### ICP Scoring
Claude scores each lead 0–100 with a headline, fit reasons, concerns, and 5 discovery questions mapped to your H1–H5 hypotheses. Falls back to a deterministic keyword scorer when `ANTHROPIC_API_KEY` is empty. Rescore any lead from its detail page.

### Company Profiles (`/company/{id}`)
Each company gets a dedicated profile page (auto-created when leads are added). Track:
- Website, size, vertical
- What the company does
- Tech stack / relevant tooling
- Research notes (funding stage, context from calls)
- All leads from that company in one view

A company profile card appears on every lead detail page, with links to sibling leads from the same company.

### Bias Debiasing
After a call, set two correction factors on the lead detail page:

| Factor | 1 | 2 | 3 | Discount |
|--------|---|---|---|---------|
| **Closeness** | Cold stranger | Warm referral | Colleague / friend | 0% / 8% / 18% |
| **Enthusiasm** | Skeptical | Neutral | Bullish / excited | 0% / 5% / 12% |

**Debiased score** = raw ICP score × (1 − combined discount, max 30%). Both scores show on the dashboard.

> If total discount ≥ 20%, treat "confirmed" verdicts as "partial" until a second cold interviewee echoes the same signal.

### Call Recording Analysis
Upload a `.m4a`, `.mp3`, `.wav`, or `.flac` recording on any lead detail page:

1. **Whisper** transcribes locally — audio never leaves your machine
2. **VADER** analyzes text sentiment
3. **librosa** extracts pitch variance + speaking rate
4. Combined signal auto-suggests `interviewer_enthusiasm` (1/2/3) in the bias section

Analysis runs async with a live spinner. The transcript is saved to call notes if the field is empty.

> **Non-English recordings:** VADER is calibrated for English. For other languages the acoustic signal (pitch variance) carries the weight — the combined result is still reasonable.

### Hypothesis Scorecard
Per-lead H1–H6 verdicts filled after discovery calls:
- **Confirmed** — interviewee directly validated the pain
- **Partial** — mentioned but not strong/clear
- **Not heard** — didn't come up

Labels and descriptions for each hypothesis are editable in ICP Settings.

### Pipeline Board (`/pipeline`)
Kanban view: Contacted → Call Scheduled → Call Done → Qualified → Pilot. Overdue follow-ups are highlighted.

---

## Auto-discovery Cron

```bash
# Score-only (no SerpAPI calls, uses DAILY_CLAUDE_CAP from config)
~/opt/anaconda3/bin/python cron_runner.py --score-only

# Full run: find new leads + score unscored
~/opt/anaconda3/bin/python cron_runner.py

# Set up system cron (runs 3× daily)
bash setup_cron.sh
```

---

## File Structure

```
main.py              FastAPI app — routes, endpoints, state
database.py          Models: Lead, Company, UserSettings; migrations
config.py            Default ICP text, search queries, hypotheses
icp_profile.py       Runtime ICP loader (reads DB, falls back to config)
scorer.py            Claude + keyword ICP scorer
scorer_fallback.py   Deterministic keyword scorer (no API needed)
audio_analyzer.py    Whisper + VADER + librosa recording analysis
cron_runner.py       Standalone find+score cron script
finders/
  serpapi_linkedin.py   LinkedIn via SerpAPI
  hn.py                 Hacker News via Algolia API (free, no key)
  manual.py             CSV parser
templates/
  dashboard.html     Lead pool with filters
  lead_detail.html   Full lead view — scoring, bias, recording, scorecard
  company.html       Company profile + all leads from that company
  pipeline.html      Kanban pipeline board
  settings.html      ICP + hypothesis configuration
  add_lead.html      Manual add + bulk CSV import
```

---

## Notes

- **Python env:** use `~/opt/anaconda3/bin/python` — system Python may lack required packages
- **setuptools:** pin to ≤68.x if you see `pkg_resources` errors (setuptools 82+ breaks numba on some envs)
- **SerpAPI quota:** free tier = 100 searches/month; use the "Find Leads" button selectively
- **Whisper base model:** ~150 MB, downloads to `~/.cache/whisper` on first use; a 10-min recording takes ~2–3 min on CPU
