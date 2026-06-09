# Customer Discovery Pipeline

FastAPI CRM for hardware deep-tech customer discovery. ICP scoring, bias debiasing, call recording transcription, and lead auto-discovery via SerpAPI.

**URL:** http://localhost:8003  
**Stack:** FastAPI · SQLite · SQLModel · Tailwind · Alpine.js

---

## Setup

```bash
cd ~/customer-discovery

# Install dependencies
~/opt/anaconda3/bin/pip install -r requirements.txt

# System dep for audio transcription (m4a/mp3 support)
brew install ffmpeg

# Pre-download Whisper model (~150 MB, one-time)
~/opt/anaconda3/bin/python -c "import whisper; whisper.load_model('base')"

# Configure keys
cp .env .env.local   # then edit .env
```

**.env keys:**

| Key | Purpose |
|-----|---------|
| `ANTHROPIC_API_KEY` | Claude ICP scoring (falls back to keyword scorer if empty) |
| `SERPAPI_KEY` | LinkedIn lead auto-discovery via SerpAPI |

## Run

```bash
cd ~/customer-discovery
~/opt/anaconda3/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8003 --reload
```

---

## Features

### Lead Pool
- **Manual add** (`/add`) — paste a LinkedIn profile, get ICP-scored instantly
- **Bulk CSV import** — `name, company, url` required; `role, location, vertical, description` optional
- **Find Leads** (sidebar button) — auto-searches LinkedIn via SerpAPI + HN, deduplicates, scores new leads
- Filter by status, source, min score; sort by score / date / company

### ICP Scoring
- Claude (`claude-opus-4-6`) scores each lead 0–100 with headline, fit reasons, concerns, and 5 discovery questions (one per H1–H5)
- Falls back to keyword scorer if `ANTHROPIC_API_KEY` is empty
- Rescore any lead individually from its detail page

### Bias Debiasing
On each lead detail page, set two bias correction factors after a call:

| Factor | 1 | 2 | 3 | Discount |
|--------|---|---|---|---------|
| **Closeness** | Cold stranger | Warm referral | Colleague/friend | 0% / 8% / 18% |
| **Enthusiasm** | Skeptical | Neutral | Bullish/excited | 0% / 5% / 12% |

The **debiased score** = raw ICP score × (1 − combined discount, max 30%). Both scores show on the dashboard.

> If total discount ≥ 20%, treat "confirmed" hypothesis verdicts as "partial" until a cold second interviewee echoes the same signal.

### Call Recording Analysis
Upload a `.m4a`, `.mp3`, `.wav`, or `.flac` recording on any lead detail page:

1. **Whisper** (`base` model) transcribes locally — no data leaves your machine
2. **VADER** analyzes text sentiment → enthusiasm signal
3. **librosa** extracts pitch variance + speaking rate → acoustic signal
4. Combined signal auto-sets `interviewer_enthusiasm` (1/2/3) in the bias section

**Note on non-English recordings:** VADER is calibrated for English. For French/other-language calls, the acoustic signal (pitch std) is the reliable channel; VADER compound will skew negative. The combined average still produces a reasonable result.

Analysis runs async — a spinner shows while Whisper processes; results appear without a page reload.

### Pipeline Board (`/pipeline`)
Kanban-style view across: Contacted → Call Scheduled → Call Done → Qualified → Pilot

### Hypothesis Tracking
Per-lead H1–H6 verdicts (`confirmed / partial / not_heard`) filled after discovery calls:

| # | Hypothesis |
|---|-----------|
| H1 | Late spec changes cause HW rework / board respins |
| H2 | >1 day/week per engineer on HW-SW coordination overhead |
| H3 | ≥1 post-deploy respin traceable to sim/spec gap |
| H4 | Trade-off decisions undocumented (patent/compliance risk) |
| H5 | Team uses Git/Monday/Excel/Slack as PLM workarounds |
| H6 | AI tools tried but blocked by IP leakage / hallucination / cost |

### ICP Settings (`/settings`)
Update product description, ICP definition, and target segments. Claude uses these on every new scoring run.

---

## Auto-discovery Cron

```bash
# Score-only (no SerpAPI calls)
~/opt/anaconda3/bin/python cron_runner.py --score-only

# Full run (SerpAPI + HN + score)
~/opt/anaconda3/bin/python cron_runner.py
```

Set up system cron 3×/day:
```bash
bash setup_cron.sh
```

---

## File Structure

```
main.py              FastAPI app — all routes and endpoints
database.py          SQLModel Lead + UserSettings models, migrations
config.py            Default ICP/product text, search queries
icp_profile.py       Runtime ICP loader (reads DB settings, falls back to config)
scorer.py            Claude + fallback keyword ICP scorer
scorer_fallback.py   Deterministic keyword scorer (no API key needed)
audio_analyzer.py    Whisper + VADER + librosa recording analysis
cron_runner.py       Standalone find+score cron script
finders/
  serpapi_linkedin.py   LinkedIn via SerpAPI
  hn.py                 Hacker News via Algolia API (free)
  manual.py             CSV parser
templates/           Jinja2 + Tailwind + Alpine.js templates
```

---

## Known Constraints

- **Python env:** use `~/opt/anaconda3/bin/python` — system Python 3.14 lacks the required packages
- **setuptools:** must be ≤68.x — setuptools 82+ breaks `pkg_resources` (needed by numba/whisper) on this env
- **SerpAPI quota:** free tier = 100 searches/month. 7 queries × 3×/day = 63/day; use the dashboard "Find Leads" button sparingly or upgrade
- **Whisper base model:** ~150 MB, downloads to `~/.cache/whisper` on first use; 10 min recording ≈ 2–3 min transcription on CPU
