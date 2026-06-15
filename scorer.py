"""
Claude-powered ICP fit scorer for Crucible customer discovery.
Falls back to keyword scorer if ANTHROPIC_API_KEY is not set.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime

from sqlmodel import Session, select

from database import Lead
from scorer_fallback import score_lead_fallback

logger = logging.getLogger(__name__)


def _build_system_prompt(product_desc: str, icp_def: str) -> str:
    return f"""You are a customer discovery advisor helping a deep-tech hardware founder
evaluate potential customers for Crucible, an AI-native engineering governance platform.

PRODUCT:
{product_desc}

ICP DEFINITION:
{icp_def}

SCORING RUBRIC (0–100):
- 85–100: Excellent fit — hardware engineering lead or CTO at a deep-tech startup
          in the exact ICP vertical (IoT, wearables, robotics, space, drones, defense, HVAC/RF).
          Strong pain signal on at least one of H1–H3 (the high-severity hypotheses).
- 65–84:  Good fit — right role or right vertical but not both perfectly.
- 45–64:  Adjacent — hardware background but no clear pain signal.
- 20–44:  Weak — general software engineer or enterprise with entrenched EDA.
- 0–19:   Not relevant — pure software, consumer, or no physical product.

HYPOTHESIS FRAMEWORK — use these when generating discovery_questions:
  H1 Spec change cost: Do late spec changes cause rework or board respins?
  H2 Comms burden: Is >1 day/week per engineer lost to HW-SW coordination?
  H3 Dev-to-real gap: Has a sim/spec assumption ever forced a post-deploy respin?
  H4 Documentation: Are trade-off decisions documented or in someone's head?
  H5 PLM workarounds: Is the team using Git, Monday, Excel, or Slack as PLM?
  H6 AI blockers: Have AI tools been tried and blocked by IP leakage or cost?

For `discovery_questions` return exactly 5 questions — one per H1–H5, specific to this lead.
The H3 question should end with "…what did fixing it actually involve?"
The H5 question should surface what tool the team actually uses.

Return ONLY valid JSON — no markdown, no extra text.
"""


def _score_with_claude(lead: Lead, product: str, icp: str) -> dict | None:
    try:
        import anthropic
        from pydantic import BaseModel

        class LeadFitResult(BaseModel):
            score: int
            headline: str
            fit_reasons: list[str]
            concerns: list[str]
            discovery_questions: list[str]

        parts = [
            f"Name: {lead.name}",
            f"Company: {lead.company}",
            f"Role: {lead.role or 'Unknown'}",
            f"Location: {lead.location or 'Unknown'}",
            f"Vertical: {lead.vertical or 'Unknown'}",
        ]
        if lead.description:
            parts.append(f"\nCONTEXT:\n{lead.description[:5000]}")
        if lead.notes:
            parts.append(f"\nINTERVIEW NOTES:\n{lead.notes}")
        # Prefer structured synthesis over raw verdicts when available
        if lead.interview_synthesis:
            import json as _j
            syn = _j.loads(lead.interview_synthesis)
            parts.append(f"\nINTERVIEW SYNTHESIS:\n{syn.get('synthesis', '')}")
            if syn.get("best_quote"):
                parts.append(f"Best quote: \"{syn['best_quote']}\"")
            if syn.get("budget_signals"):
                parts.append("Budget signals: " + "; ".join(syn["budget_signals"]))
            if syn.get("tool_mentions"):
                parts.append("Tools mentioned: " + ", ".join(syn["tool_mentions"]))
            sig_lines = []
            for i in range(1, 7):
                v = syn.get(f"h{i}_verdict")
                q = syn.get(f"h{i}_quote")
                if v and v != "not_heard":
                    line = f"  H{i}: {v}"
                    if q:
                        line += f' — "{q}"'
                    sig_lines.append(line)
            if sig_lines:
                parts.append("Confirmed signals:\n" + "\n".join(sig_lines))
        else:
            verdicts = {
                f"H{i}": getattr(lead, f"h{i}_verdict")
                for i in range(1, 7)
                if getattr(lead, f"h{i}_verdict")
            }
            if verdicts:
                parts.append("\nHYPOTHESIS VERDICTS:\n" + "\n".join(
                    f"  {k}: {v}" for k, v in verdicts.items()
                ))

        client = anthropic.Anthropic()
        response = client.messages.parse(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            system=_build_system_prompt(product, icp),
            messages=[{"role": "user", "content": "\n".join(parts)}],
            output_format=LeadFitResult,
        )
        r = response.parsed_output
        return {
            "score": r.score,
            "headline": r.headline,
            "fit_reasons": r.fit_reasons,
            "concerns": r.concerns,
            "discovery_questions": r.discovery_questions,
        }
    except Exception as e:
        logger.warning(f"[scorer] Claude failed for {lead.name}: {e}")
        return None


def _get_profile():
    from database import engine, get_settings
    from sqlmodel import Session as _S
    with _S(engine) as sess:
        settings = get_settings(sess)
    from icp_profile import get_product_description, get_icp_definition
    return get_product_description(settings), get_icp_definition(settings)


def _apply_result(lead: Lead, result: dict) -> Lead:
    lead.icp_score = result["score"]
    lead.fit_headline = result["headline"]
    lead.fit_reasons = json.dumps(result["fit_reasons"])
    lead.concerns = json.dumps(result["concerns"])
    lead.discovery_questions = json.dumps(result["discovery_questions"])
    lead.scored_at = datetime.utcnow()
    return lead


def score_lead_sync(session: Session, lead: Lead) -> Lead:
    product, icp = _get_profile()
    result = None
    if os.getenv("ANTHROPIC_API_KEY"):
        result = _score_with_claude(lead, product, icp)
    if result is None:
        result = score_lead_fallback(
            name=lead.name,
            company=lead.company,
            role=lead.role,
            description=lead.description,
            icp_definition=icp,
        )
        result["headline"] += " [fallback]"

    lead = _apply_result(lead, result)
    session.add(lead)
    session.commit()
    session.refresh(lead)
    logger.info(f"[scorer] Scored '{lead.name}' at {lead.company}: {result['score']}/100")
    return lead


def rescore_lead(session: Session, lead_id: int) -> Lead | None:
    lead = session.get(Lead, lead_id)
    if not lead:
        return None
    return score_lead_sync(session, lead)


def score_unscored_leads(session: Session) -> int:
    """Score call_done leads that haven't been scored yet, up to DAILY_CLAUDE_CAP."""
    from config import DAILY_CLAUDE_CAP
    leads = session.exec(
        select(Lead).where(Lead.icp_score == None, Lead.status == "call_done")
    ).all()
    count = 0
    for lead in leads[:DAILY_CLAUDE_CAP]:
        score_lead_sync(session, lead)
        count += 1
    return count
