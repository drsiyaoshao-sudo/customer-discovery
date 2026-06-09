"""Keyword-based fallback scorer for hardware engineering ICP. No API calls."""
from __future__ import annotations

_HW_ROLE_SIGNALS = [
    "systems integration", "embedded", "firmware", "hardware engineer",
    "hardware lead", "principal engineer", "electrical engineer", "pcb",
    "fpga", "rtos", "bare metal", "mcu", "mems", "asic",
    "cto", "vp engineering", "engineering manager", "co-founder",
]

_HW_VERTICAL_SIGNALS = [
    "iot", "wearable", "robotics", "drone", "uav", "space", "aerospace",
    "defense", "smart home", "hvac", "rf", "physical ai", "deep tech",
    "medical device", "industrial",
]

_PAIN_SIGNALS = [
    "spec", "requirement", "respin", "board spin", "rework", "handoff",
    "coordination", "hw-sw", "hardware software", "simulation", "compliance",
    "patent", "documentation", "plm", "git", "excel", "monday", "confluence",
    "versioning", "traceability",
]

_ANTI_SIGNALS = [
    "pure software", "saas", "web developer", "frontend", "backend developer",
    "mobile developer", "data scientist", "marketing", "sales", "finance",
    "ansys", "cadence", "siemens plm",  # entrenched enterprise EDA
]


def _text(*parts) -> str:
    return " ".join(str(p) for p in parts if p).lower()


def score_lead_fallback(
    name: str,
    company: str,
    role: str | None,
    description: str | None,
    icp_definition: str = "",
) -> dict:
    text = _text(name, company, role, description)

    role_hits     = sum(1 for s in _HW_ROLE_SIGNALS     if s in text)
    vertical_hits = sum(1 for s in _HW_VERTICAL_SIGNALS if s in text)
    pain_hits     = sum(1 for s in _PAIN_SIGNALS         if s in text)
    anti_hits     = sum(1 for s in _ANTI_SIGNALS         if s in text)

    base = 20
    base += min(role_hits     * 18, 45)
    base += min(vertical_hits * 10, 20)
    base += min(pain_hits     *  5, 15)
    base -= anti_hits * 20
    score = max(0, min(base, 79))

    if score >= 65:
        headline = f"HW engineering ICP signal — {role or company}"
        fit_reasons = [
            "Role or company matches hardware engineering ICP",
            "Vertical or tech stack aligns with target segment",
        ]
        concerns = ["Needs Claude scoring for H1–H6 pain validation"]
    elif score >= 45:
        headline = f"Adjacent hardware signal — {role or company}"
        fit_reasons = ["Partial hardware ICP signal detected"]
        concerns = ["Vertical or stage may not fully align", "Needs Claude scoring"]
    else:
        headline = f"Low ICP signal — {role or company}"
        fit_reasons = []
        concerns = ["Weak hardware engineering signal", "May not be worth prioritizing"]

    return {
        "score": score,
        "headline": headline,
        "fit_reasons": fit_reasons,
        "concerns": concerns,
        "discovery_questions": [
            # H1
            f"When a customer requirement changes mid-project, what actually happens inside your team?",
            # H2
            f"How much time per week would I see your engineers spending on HW-SW coordination rather than building?",
            # H3
            f"Tell me about a hardware design decision that had to change after real physical testing — what did fixing it actually involve?",
            # H4
            f"If a new engineer joined today and asked why a specific design parameter is what it is — could they find the answer without asking a person?",
            # H5
            f"What tool does your team actually use to manage specs and requirements across hardware and software?",
        ],
    }
