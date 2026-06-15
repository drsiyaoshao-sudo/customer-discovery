"""
Post-interview transcript synthesis using Claude.
Extracts structured H1-H6 signals, key quotes, and a plain-English summary
from a raw FunASR transcript — noise-tolerant by design.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


def synthesize_transcript(
    transcript: str,
    lead_name: str,
    lead_company: str,
    lead_role: str,
    product_desc: str,
    icp_def: str,
    hypotheses: list[dict],
) -> dict | None:
    if not os.getenv("ANTHROPIC_API_KEY"):
        return None

    try:
        import anthropic
        from pydantic import BaseModel

        class HSignal(BaseModel):
            verdict: str          # "confirmed" | "partial" | "not_heard"
            quote: Optional[str] = None

        class TranscriptSynthesis(BaseModel):
            h1: HSignal
            h2: HSignal
            h3: HSignal
            h4: HSignal
            h5: HSignal
            h6: HSignal
            pain_severity: int    # 1–5
            best_quote: Optional[str] = None
            budget_signals: list[str]
            tool_mentions: list[str]
            anti_icp_signals: list[str]
            synthesis: str        # 2–3 sentence plain-English summary

        hyp_text = "\n".join(
            f"  {h['code']} — {h['title']}: {h['description']}"
            for h in hypotheses
        )

        system = f"""You are a customer discovery analyst for Crucible.

PRODUCT:
{product_desc}

ICP:
{icp_def}

HYPOTHESIS FRAMEWORK:
{hyp_text}

You will receive a raw interview transcript. It may contain transcription errors,
filler words, mixed languages, and noise. Ignore surface quality — extract signal.

For each hypothesis H1–H6:
  verdict: "confirmed" = interviewee clearly named or described this pain
           "partial"   = mentioned but vague, indirect, or weak signal
           "not_heard" = topic didn't come up
  quote: best verbatim fragment from the transcript supporting the verdict
         (can be noisy/imperfect — pick the most meaningful fragment, null if not_heard)

pain_severity: 1 = no pain heard, 2 = mild/single pain, 3 = recurring cost,
               4 = blocking multiple workflows, 5 = acute pain across ≥3 hypotheses

Return structured JSON only. No markdown."""

        user = f"""Interviewee: {lead_name} ({lead_role} at {lead_company})

TRANSCRIPT:
{transcript[:12000]}"""

        client = anthropic.Anthropic()
        response = client.messages.parse(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=TranscriptSynthesis,
        )
        r = response.parsed_output
        return {
            "h1_verdict": r.h1.verdict, "h1_quote": r.h1.quote,
            "h2_verdict": r.h2.verdict, "h2_quote": r.h2.quote,
            "h3_verdict": r.h3.verdict, "h3_quote": r.h3.quote,
            "h4_verdict": r.h4.verdict, "h4_quote": r.h4.quote,
            "h5_verdict": r.h5.verdict, "h5_quote": r.h5.quote,
            "h6_verdict": r.h6.verdict, "h6_quote": r.h6.quote,
            "pain_severity": r.pain_severity,
            "best_quote": r.best_quote,
            "budget_signals": r.budget_signals,
            "tool_mentions": r.tool_mentions,
            "anti_icp_signals": r.anti_icp_signals,
            "synthesis": r.synthesis,
        }

    except Exception as e:
        logger.warning(f"[synthesizer] Claude synthesis failed: {e}")
        return None
