"""
Crucible customer discovery — ICP and search configuration.
All values are first-run defaults; override via the web UI settings page.
"""

# ── Product description ────────────────────────────────────────────────────────

DEFAULT_PRODUCT_DESCRIPTION = """
Crucible is an AI-native engineering governance platform for hardware teams.
It makes specs physically traceable, AI-readable, and auditable across the full
HW-SW co-design cycle — from requirements all the way to silicon.

Core method: two AI agents debate every design decision (Agent A argues FOR,
Agent B argues AGAINST). The engineer reads both sides and decides.
Every decision creates an immutable paper trail.

Two principles: Physics First · Human in the Loop.

Modules live (or in build):
  Crucible-Forge  — LLM-native knowledge layer (every artifact AI-readable)
  Crucible-Specs  — Wants → traceable, physics-grounded specs
  Crucible-Neuron — PINN simulation + EDA API
  Crucible-Hardware — Parts, firmware, PCB
  Crucible-Compliance — Regulatory verification
  Crucible-IP     — IP novelty scouting + patent filing management

Proof point: GaitSense walking-asymmetry detector shipped in 21 days solo vs.
15 weeks with a team of 6 using legacy tools.

Target buyer: engineering leads, CTOs, and systems engineers at hardware
deep-tech startups (IoT, wearables, robotics, space, drones, defense, HVAC/RF).
Pricing: $20K pilot / 90 days → $120–300K / program / year.
"""

# ── ICP definition ─────────────────────────────────────────────────────────────

DEFAULT_ICP_DEFINITION = """
Ideal Customer Profile (ICP) — Crucible:

COMPANY
  - Stage: Seed → Series C, or established team with 3–40 engineers
  - Size: 5–200 engineers (sweet spot: 10–60)
  - Verticals (priority): IoT / wearables, Robotics / Physical AI,
    Space & aerospace, Drones / UAV, Defense & security, HVAC / RF / smart home
  - Profile: building a physical product with a non-trivial HW-SW interface

BUYER PERSONA (any of these):
  - Systems Integration Engineer — feeling HW-SW coordination pain daily
  - Embedded / Firmware Engineer — frustrated by spec ambiguity from HW side
  - Hardware Lead / Principal Engineer — owns the BOM and respins
  - Engineering Manager / VP Eng / CTO — paying the overhead and respin costs
  - Co-founder with technical hat — sole engineer managing full stack

PAIN SIGNALS (H1–H6, in severity order):
  H1 — Late spec changes cause HW rework or board respins (days → weeks of delay)
  H2 — >1 day/week per engineer on HW-SW coordination overhead
  H3 — ≥1 post-deployment or pre-tape-out respin traceable to sim/spec gap
  H4 — Undocumented trade-off decisions creating patent or compliance risk
  H5 — Team uses Git, Monday, Excel, or Slack as PLM workarounds
  H6 — AI tools tried but blocked by IP leakage, hallucination, or cost

ANTI-ICP:
  - Pure software companies (no physical product)
  - Large enterprise with entrenched EDA ($320K+ Ansys/Cadence licenses)
  - Teams < 3 engineers or pre-prototype stage
  - Defense primes with strict ITAR / classified constraint on cloud tooling

BUDGET SIGNAL:
  Any mention of: tool spend, contractor cost for spec coordination, NRE cost,
  respin cost, "we hired a PM just to manage the handoff", $5K+/mo tooling budget.
"""

DEFAULT_SEGMENTS = [
    "Systems Integration Engineer IoT startup",
    "Embedded Systems Engineer wearables startup",
    "CTO robotics hardware deep-tech startup",
    "Hardware Lead firmware drone startup",
    "VP Engineering IoT scale-up",
    "Firmware Engineer space startup",
    "Engineering Manager physical AI robotics",
    "Co-founder hardware startup CTO",
]

# ── Finder config ──────────────────────────────────────────────────────────────

LINKEDIN_QUERIES = [
    "Systems Integration Engineer IoT startup",
    "Embedded engineer wearables robotics startup",
    "CTO hardware deep tech startup",
    "Hardware engineer firmware startup",
    "VP Engineering IoT robotics",
    "Firmware engineer space startup",
    "Engineering manager drone defense startup",
]

HN_QUERIES = [
    "hardware firmware embedded spec",
    "IoT wearable startup engineering",
    "robotics physical AI simulation",
    "board respin hardware design",
    "hw sw codesign embedded",
]

LEADS_PER_QUERY = 10

# Default hypotheses (H1-H6) — editable in Settings
DEFAULT_HYPOTHESES = [
    {"code": "H1", "title": "Pain 1", "description": "Describe the first pain point you are testing."},
    {"code": "H2", "title": "Pain 2", "description": "Describe the second pain point you are testing."},
    {"code": "H3", "title": "Pain 3", "description": "Describe the third pain point you are testing."},
    {"code": "H4", "title": "Pain 4", "description": "Describe the fourth pain point you are testing."},
    {"code": "H5", "title": "Pain 5", "description": "Describe the fifth pain point you are testing."},
    {"code": "H6", "title": "Pain 6", "description": "Describe the sixth pain point you are testing."},
]

# Score thresholds
SCORE_EXCELLENT = 80
SCORE_GOOD = 60

# Daily Claude cap
DAILY_CLAUDE_CAP = 50
