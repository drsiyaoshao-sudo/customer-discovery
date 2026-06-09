"""SQLite database setup using SQLModel."""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine, select, text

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


class Lead(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    # Identity
    name: str                           # person name or company name
    company: str                        # company name (same as name if lead is a company)
    role: Optional[str] = None          # job title of the contact
    location: Optional[str] = None
    url: str = Field(unique=True, index=True)   # LinkedIn URL, website, or HN thread
    source: str                         # "linkedin", "hn", "twitter", "manual", "referral", "producthunt"

    # Research context
    description: Optional[str] = None
    company_size: Optional[str] = None      # "1-10", "11-50", "51-200", "201-1000", "1000+"
    vertical: Optional[str] = None         # Space, Robotics, Drones, Defense, IoT, HVAC/RF, Other
    respondent_type: Optional[str] = None  # "hw" | "sw" | "lead"
    pain_hypothesis: Optional[str] = None

    found_at: datetime = Field(default_factory=datetime.utcnow)

    # Claude ICP scoring
    icp_score: Optional[int] = None
    fit_headline: Optional[str] = None
    fit_reasons: Optional[str] = None       # JSON list[str]
    concerns: Optional[str] = None          # JSON list[str]
    discovery_questions: Optional[str] = None  # JSON list[str] — 5 questions keyed to H1–H5
    scored_at: Optional[datetime] = None

    # Hypothesis verdicts — filled after a discovery call
    # values: "confirmed" | "partial" | "not_heard" | None
    h1_verdict: Optional[str] = None   # Spec change cost
    h2_verdict: Optional[str] = None   # Inter-team comms burden
    h3_verdict: Optional[str] = None   # Dev-to-real iteration cost
    h4_verdict: Optional[str] = None   # Patent & reg documentation
    h5_verdict: Optional[str] = None   # PLM tool workarounds
    h6_verdict: Optional[str] = None   # AI adoption blockers
    pain_severity: Optional[int] = None  # 1 annoying | 2 recurring overhead | 3 blocking
    best_quote: Optional[str] = None    # strongest verbatim quote from the call
    interview_num: Optional[str] = None  # e.g. "004"

    # Bias debiasing factors — filled after the call to correct for interviewer bias
    # 1=cold stranger, 2=warm referral/acquaintance, 3=colleague/close friend
    interviewer_closeness: Optional[int] = None
    # 1=skeptical going in, 2=neutral, 3=bullish/very excited about the product
    interviewer_enthusiasm: Optional[int] = None

    # Pipeline tracking
    status: str = Field(default=LeadStatus.NEW)
    notes: Optional[str] = None
    contacted_date: Optional[date] = None
    call_date: Optional[date] = None
    call_notes: Optional[str] = None
    follow_up_date: Optional[date] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None


class UserSettings(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    owner_name: str = Field(default="Founder")
    product_description: str = Field(default="")   # what we're building and for whom
    icp_definition: str = Field(default="")        # detailed ICP: industry, size, role, pain
    target_segments: str = Field(default="[]")     # JSON list[str] of target customer segments
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    total_leads_ever: int = Field(default=0)


def alter_db():
    """Add new columns to existing tables without dropping data."""
    with engine.connect() as conn:
        # usersettings migrations
        us_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(usersettings)"))]
        if "total_leads_ever" not in us_cols:
            conn.execute(text("ALTER TABLE usersettings ADD COLUMN total_leads_ever INTEGER DEFAULT 0"))
            count = conn.execute(text("SELECT COUNT(*) FROM lead")).scalar() or 0
            conn.execute(text(f"UPDATE usersettings SET total_leads_ever = {count}"))

        # lead migrations — new columns added in v2
        lead_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(lead)"))]
        new_lead_cols = {
            "vertical":        "TEXT",
            "respondent_type": "TEXT",
            "h1_verdict":      "TEXT",
            "h2_verdict":      "TEXT",
            "h3_verdict":      "TEXT",
            "h4_verdict":      "TEXT",
            "h5_verdict":      "TEXT",
            "h6_verdict":      "TEXT",
            "pain_severity":   "INTEGER",
            "best_quote":      "TEXT",
            "interview_num":   "TEXT",
        }
        for col, col_type in new_lead_cols.items():
            if col not in lead_cols:
                conn.execute(text(f"ALTER TABLE lead ADD COLUMN {col} {col_type}"))

        # v3 — bias debiasing fields
        bias_cols = {"interviewer_closeness": "INTEGER", "interviewer_enthusiasm": "INTEGER"}
        for col, col_type in bias_cols.items():
            if col not in lead_cols:
                conn.execute(text(f"ALTER TABLE lead ADD COLUMN {col} {col_type}"))

        conn.commit()


def create_db():
    SQLModel.metadata.create_all(engine)
    alter_db()


def get_session():
    with Session(engine) as session:
        yield session


def get_settings(session: Session) -> "UserSettings":
    from config import DEFAULT_PRODUCT_DESCRIPTION, DEFAULT_ICP_DEFINITION, DEFAULT_SEGMENTS
    import json
    settings = session.exec(select(UserSettings)).first()
    if not settings:
        settings = UserSettings(
            owner_name="Siyao Shao",
            product_description=DEFAULT_PRODUCT_DESCRIPTION.strip(),
            icp_definition=DEFAULT_ICP_DEFINITION.strip(),
            target_segments=json.dumps(DEFAULT_SEGMENTS),
        )
        session.add(settings)
        session.commit()
        session.refresh(settings)
    return settings


def upsert_lead(session: Session, data: dict) -> tuple[Lead, bool]:
    """Insert a new lead or skip if URL already exists. Returns (lead, created)."""
    existing = session.exec(select(Lead).where(Lead.url == data["url"])).first()
    if existing:
        return existing, False

    lead = Lead(**data)
    session.add(lead)

    settings = session.exec(select(UserSettings)).first()
    if settings:
        settings.total_leads_ever += 1
        session.add(settings)

    session.commit()
    session.refresh(lead)
    return lead, True
