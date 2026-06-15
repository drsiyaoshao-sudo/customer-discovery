"""SQLite database setup using SQLModel."""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine, select, text

import json
import os
_db_file = os.getenv("CD_DB", "leads.db")
DATABASE_URL = f"sqlite:///./{_db_file}"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


class LeadStatus(str, Enum):
    NEW = "new"
    CONTACTED = "contacted"
    CALL_SCHEDULED = "call_scheduled"
    CALL_DONE = "call_done"
    QUALIFIED = "qualified"
    PILOT = "pilot"
    NOT_A_FIT = "not_a_fit"
    ARCHIVED = "archived"


class Company(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    website: Optional[str] = None
    size: Optional[str] = None        # "1-10", "11-50", "51-200", "201-1000", "1000+"
    vertical: Optional[str] = None
    description: Optional[str] = None  # what the company does
    tech_stack: Optional[str] = None   # relevant tech / stack context
    notes: Optional[str] = None        # internal research notes
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Lead(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    # Identity
    name: str
    company: str
    company_id: Optional[int] = None   # FK → Company.id
    role: Optional[str] = None
    location: Optional[str] = None
    url: str = Field(unique=True, index=True)
    source: str

    # Research context
    description: Optional[str] = None
    company_size: Optional[str] = None
    vertical: Optional[str] = None
    respondent_type: Optional[str] = None
    pain_hypothesis: Optional[str] = None

    found_at: datetime = Field(default_factory=datetime.utcnow)

    # ICP scoring
    icp_score: Optional[int] = None
    fit_headline: Optional[str] = None
    fit_reasons: Optional[str] = None
    concerns: Optional[str] = None
    discovery_questions: Optional[str] = None
    scored_at: Optional[datetime] = None

    # Hypothesis verdicts (filled after discovery call)
    # values: "confirmed" | "partial" | "not_heard" | None
    h1_verdict: Optional[str] = None
    h2_verdict: Optional[str] = None
    h3_verdict: Optional[str] = None
    h4_verdict: Optional[str] = None
    h5_verdict: Optional[str] = None
    h6_verdict: Optional[str] = None
    pain_severity: Optional[int] = None
    best_quote: Optional[str] = None
    interview_num: Optional[str] = None

    # Bias debiasing
    interviewer_closeness: Optional[int] = None
    interviewer_enthusiasm: Optional[int] = None

    # Pipeline tracking
    status: str = Field(default=LeadStatus.NEW)
    notes: Optional[str] = None
    contacted_date: Optional[date] = None
    call_date: Optional[date] = None
    call_notes: Optional[str] = None
    interview_synthesis: Optional[str] = None  # JSON from transcript_synthesizer
    follow_up_date: Optional[date] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None


class UserSettings(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    owner_name: str = Field(default="Founder")
    product_description: str = Field(default="")
    icp_definition: str = Field(default="")
    target_segments: str = Field(default="[]")       # JSON list[str]
    hypotheses_config: str = Field(default="[]")     # JSON list[{code,title,description}]
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    total_leads_ever: int = Field(default=0)


def alter_db():
    """Add new columns to existing tables without dropping data."""
    import json as _json
    with engine.connect() as conn:
        # ── usersettings ──────────────────────────────────────────────────────
        us_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(usersettings)"))]
        if "total_leads_ever" not in us_cols:
            conn.execute(text("ALTER TABLE usersettings ADD COLUMN total_leads_ever INTEGER DEFAULT 0"))
            count = conn.execute(text("SELECT COUNT(*) FROM lead")).scalar() or 0
            conn.execute(text(f"UPDATE usersettings SET total_leads_ever = {count}"))
        if "hypotheses_config" not in us_cols:
            conn.execute(text("ALTER TABLE usersettings ADD COLUMN hypotheses_config TEXT DEFAULT '[]'"))

        # ── lead ─────────────────────────────────────────────────────────────
        lead_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(lead)"))]
        new_lead_cols = {
            "vertical":               "TEXT",
            "respondent_type":        "TEXT",
            "h1_verdict":             "TEXT",
            "h2_verdict":             "TEXT",
            "h3_verdict":             "TEXT",
            "h4_verdict":             "TEXT",
            "h5_verdict":             "TEXT",
            "h6_verdict":             "TEXT",
            "pain_severity":          "INTEGER",
            "best_quote":             "TEXT",
            "interview_num":          "TEXT",
            "interviewer_closeness":  "INTEGER",
            "interviewer_enthusiasm": "INTEGER",
            "company_id":             "INTEGER",
            "interview_synthesis":    "TEXT",
        }
        for col, col_type in new_lead_cols.items():
            if col not in lead_cols:
                conn.execute(text(f"ALTER TABLE lead ADD COLUMN {col} {col_type}"))

        # ── backfill Company records from existing leads ───────────────────
        tables = [r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))]
        if "company" in tables:
            unlinked = conn.execute(
                text("SELECT id, company FROM lead WHERE company_id IS NULL")
            ).fetchall()
            company_map: dict[str, int] = {}
            for lead_id, company_name in unlinked:
                if not company_name:
                    continue
                key = company_name.strip().lower()
                if key not in company_map:
                    row = conn.execute(
                        text("SELECT id FROM company WHERE LOWER(name) = :n"), {"n": key}
                    ).fetchone()
                    if row:
                        company_map[key] = row[0]
                    else:
                        result = conn.execute(
                            text("INSERT INTO company (name, updated_at) VALUES (:n, :d)"),
                            {"n": company_name.strip(), "d": datetime.utcnow().isoformat()},
                        )
                        company_map[key] = result.lastrowid
                conn.execute(
                    text("UPDATE lead SET company_id = :cid WHERE id = :lid"),
                    {"cid": company_map[key], "lid": lead_id},
                )

        conn.commit()


def create_db():
    SQLModel.metadata.create_all(engine)
    alter_db()


def get_session():
    with Session(engine) as session:
        yield session


def get_settings(session: Session) -> "UserSettings":
    from config import DEFAULT_PRODUCT_DESCRIPTION, DEFAULT_ICP_DEFINITION, DEFAULT_SEGMENTS, DEFAULT_HYPOTHESES
    import json
    settings = session.exec(select(UserSettings)).first()
    if not settings:
        settings = UserSettings(
            owner_name="Founder",
            product_description=DEFAULT_PRODUCT_DESCRIPTION.strip(),
            icp_definition=DEFAULT_ICP_DEFINITION.strip(),
            target_segments=json.dumps(DEFAULT_SEGMENTS),
            hypotheses_config=json.dumps(DEFAULT_HYPOTHESES),
        )
        session.add(settings)
        session.commit()
        session.refresh(settings)
    # Backfill hypotheses_config if empty or still contains placeholder titles
    _hyps = json.loads(settings.hypotheses_config or "[]")
    _stale = not _hyps or any(h.get("title", "").startswith("Pain ") for h in _hyps)
    if _stale:
        settings.hypotheses_config = json.dumps(DEFAULT_HYPOTHESES)
        session.add(settings)
        session.commit()
    return settings


def get_hypotheses(session: Session) -> list[dict]:
    """Return the 6 hypothesis dicts from UserSettings."""
    import json
    from config import DEFAULT_HYPOTHESES
    s = get_settings(session)
    try:
        hyps = json.loads(s.hypotheses_config or "[]")
        if len(hyps) == 6:
            return hyps
    except Exception:
        pass
    return DEFAULT_HYPOTHESES


def get_or_create_company(session: Session, name: str) -> Company:
    """Return existing Company by name or create a new one."""
    company = session.exec(
        select(Company).where(Company.name == name)
    ).first()
    if not company:
        company = Company(name=name)
        session.add(company)
        session.commit()
        session.refresh(company)
    return company


def upsert_lead(session: Session, data: dict) -> tuple[Lead, bool]:
    """Insert a new lead or skip if URL already exists. Returns (lead, created)."""
    existing = session.exec(select(Lead).where(Lead.url == data["url"])).first()
    if existing:
        return existing, False

    # Auto-link company
    company_name = data.get("company", "").strip()
    if company_name and "company_id" not in data:
        company = get_or_create_company(session, company_name)
        data["company_id"] = company.id

    lead = Lead(**data)
    session.add(lead)

    settings = session.exec(select(UserSettings)).first()
    if settings:
        settings.total_leads_ever += 1
        session.add(settings)

    session.commit()
    session.refresh(lead)
    return lead, True
