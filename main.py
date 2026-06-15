"""Customer Discovery Pipeline — FastAPI application."""
from dotenv import load_dotenv
load_dotenv()

import asyncio
import json
import logging
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from database import Company, Lead, LeadStatus, UserSettings, create_db, get_hypotheses, get_or_create_company, get_session, get_settings, upsert_lead
from finders.manual import parse_csv
from scorer import rescore_lead

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db()
    logger.info("Customer Discovery Pipeline started")
    yield

app = FastAPI(title="Customer Discovery Pipeline", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# ── Find Leads state ──────────────────────────────────────────────────────────

find_status: dict = {"running": False, "started_at": None, "new_leads": 0, "scored": 0, "error": None}
_find_lock = threading.Lock()

# ── Audio analysis state ──────────────────────────────────────────────────────

_audio_executor = ThreadPoolExecutor(max_workers=1)
_analysis_status: dict[int, dict] = {}  # lead_id → {running, result, error}


# ── Helpers ───────────────────────────────────────────────────────────────────

def lead_to_dict(lead: Lead) -> dict:
    return {
        "id": lead.id,
        "name": lead.name,
        "company": lead.company,
        "role": lead.role,
        "location": lead.location,
        "url": lead.url,
        "source": lead.source,
        "description": lead.description,
        "company_size": lead.company_size,
        "vertical": lead.vertical,
        "respondent_type": lead.respondent_type,
        "pain_hypothesis": lead.pain_hypothesis,
        "found_at": lead.found_at.isoformat() if lead.found_at else None,
        "icp_score": lead.icp_score,
        "fit_headline": lead.fit_headline,
        "fit_reasons": json.loads(lead.fit_reasons) if lead.fit_reasons else [],
        "concerns": json.loads(lead.concerns) if lead.concerns else [],
        "discovery_questions": json.loads(lead.discovery_questions) if lead.discovery_questions else [],
        "scored_at": lead.scored_at.isoformat() if lead.scored_at else None,
        "h1_verdict": lead.h1_verdict,
        "h2_verdict": lead.h2_verdict,
        "h3_verdict": lead.h3_verdict,
        "h4_verdict": lead.h4_verdict,
        "h5_verdict": lead.h5_verdict,
        "h6_verdict": lead.h6_verdict,
        "pain_severity": lead.pain_severity,
        "best_quote": lead.best_quote,
        "interview_num": lead.interview_num,
        "status": lead.status,
        "notes": lead.notes,
        "contacted_date": lead.contacted_date.isoformat() if lead.contacted_date else None,
        "call_date": lead.call_date.isoformat() if lead.call_date else None,
        "call_notes": lead.call_notes,
        "interview_synthesis": json.loads(lead.interview_synthesis) if lead.interview_synthesis else None,
        "follow_up_date": lead.follow_up_date.isoformat() if lead.follow_up_date else None,
        "contact_name": lead.contact_name,
        "contact_email": lead.contact_email,
        "interviewer_closeness": lead.interviewer_closeness,
        "interviewer_enthusiasm": lead.interviewer_enthusiasm,
        "debiased_score": debiased_score(lead.icp_score, lead.interviewer_closeness, lead.interviewer_enthusiasm),
    }


def debiased_score(icp_score: Optional[int], closeness: Optional[int], enthusiasm: Optional[int]) -> Optional[int]:
    """Discount the ICP score for interviewer bias.

    Closeness inflates agreement (social desirability); enthusiasm causes over-interpretation.
    Discounts: closeness 2→8%, 3→18%; enthusiasm 2→5%, 3→12%. Max combined ~30%.
    """
    if icp_score is None:
        return None
    c_discount = {1: 0.0, 2: 0.08, 3: 0.18}.get(closeness or 1, 0.0)
    e_discount = {1: 0.0, 2: 0.05, 3: 0.12}.get(enthusiasm or 1, 0.0)
    discount = min(c_discount + e_discount, 0.30)
    return max(0, round(icp_score * (1 - discount)))


def score_color(score: Optional[int]) -> str:
    if score is None: return "gray"
    if score >= 80:   return "green"
    if score >= 60:   return "yellow"
    if score >= 40:   return "orange"
    return "red"


templates.env.globals["score_color"] = score_color
templates.env.globals["LeadStatus"] = LeadStatus


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    status: Optional[str] = None,
    source: Optional[str] = None,
    min_score: int = 0,
    sort: str = "score",
    session: Session = Depends(get_session),
):
    query = select(Lead)
    if status:
        query = query.where(Lead.status == status)
    if source:
        query = query.where(Lead.source == source)
    if min_score > 0:
        query = query.where(Lead.icp_score >= min_score)

    leads = session.exec(query).all()

    if sort == "score":
        leads = sorted(leads, key=lambda l: (l.icp_score or -1), reverse=True)
    elif sort == "date":
        leads = sorted(leads, key=lambda l: (l.found_at or datetime.min), reverse=True)
    elif sort == "company":
        leads = sorted(leads, key=lambda l: l.company.lower())

    all_leads = session.exec(select(Lead)).all()
    _settings = get_settings(session)
    stats = {
        "total": len(all_leads),
        "total_ever": _settings.total_leads_ever,
        "new": sum(1 for l in all_leads if l.status == LeadStatus.NEW),
        "contacted": sum(1 for l in all_leads if l.status == LeadStatus.CONTACTED),
        "in_pipeline": sum(1 for l in all_leads if l.status in (
            LeadStatus.CALL_SCHEDULED, LeadStatus.CALL_DONE, LeadStatus.QUALIFIED, LeadStatus.PILOT
        )),
        "excellent": sum(1 for l in all_leads if (l.icp_score or 0) >= 80),
        "good": sum(1 for l in all_leads if 60 <= (l.icp_score or 0) < 80),
        "unscored": sum(1 for l in all_leads if l.icp_score is None),
    }
    sources = sorted(set(l.source for l in all_leads))

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "leads": [lead_to_dict(l) for l in leads],
        "stats": stats,
        "sources": sources,
        "filters": {"status": status, "source": source, "min_score": min_score, "sort": sort},
        "statuses": [s.value for s in LeadStatus],
    })


@app.get("/lead/{lead_id}", response_class=HTMLResponse)
def lead_detail(
    request: Request,
    lead_id: int,
    session: Session = Depends(get_session),
):
    lead = session.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    company = session.get(Company, lead.company_id) if lead.company_id else None
    # Sibling leads from same company
    siblings = []
    if lead.company_id:
        siblings = [
            lead_to_dict(l) for l in
            session.exec(select(Lead).where(Lead.company_id == lead.company_id, Lead.id != lead_id)).all()
        ]
    return templates.TemplateResponse("lead_detail.html", {
        "request": request,
        "lead": lead_to_dict(lead),
        "company": company,
        "siblings": siblings,
        "hypotheses": get_hypotheses(session),
        "statuses": [s.value for s in LeadStatus],
    })


@app.get("/pipeline", response_class=HTMLResponse)
def pipeline_view(
    request: Request,
    session: Session = Depends(get_session),
):
    active_statuses = [
        LeadStatus.CONTACTED, LeadStatus.CALL_SCHEDULED,
        LeadStatus.CALL_DONE, LeadStatus.QUALIFIED, LeadStatus.PILOT,
    ]
    leads = session.exec(
        select(Lead).where(Lead.status.in_([s.value for s in active_statuses]))
    ).all()
    leads = sorted(leads, key=lambda l: (l.contacted_date or date.min), reverse=True)

    today = date.today()
    overdue_ids = {l.id for l in leads if l.follow_up_date and l.follow_up_date <= today}

    columns = {s.value: [] for s in active_statuses}
    for l in leads:
        if l.status in columns:
            columns[l.status].append(lead_to_dict(l))

    return templates.TemplateResponse("pipeline.html", {
        "request": request,
        "leads": [lead_to_dict(l) for l in leads],
        "columns": columns,
        "overdue_ids": overdue_ids,
        "statuses": [s.value for s in LeadStatus],
    })


@app.get("/add", response_class=HTMLResponse)
def add_lead_page(request: Request):
    return templates.TemplateResponse("add_lead.html", {
        "request": request,
        "statuses": [s.value for s in LeadStatus],
    })


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: bool = False, session: Session = Depends(get_session)):
    import json as _json
    s = get_settings(session)
    try:
        segs = _json.loads(s.target_segments)
    except Exception:
        segs = []
    segments_raw = "\n".join(segs)
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "settings": s,
        "segments_raw": segments_raw,
        "hypotheses": get_hypotheses(session),
        "saved": saved,
    })


@app.post("/api/settings")
async def update_settings(
    request: Request,
    session: Session = Depends(get_session),
):
    import json as _json
    form = await request.form()
    s = get_settings(session)

    owner_name = form.get("owner_name", "").strip()
    if owner_name:
        s.owner_name = owner_name
    s.product_description = form.get("product_description", "").strip()
    s.icp_definition = form.get("icp_definition", "").strip()
    segs_raw = form.get("target_segments_raw", "")
    segs = [line.strip() for line in segs_raw.splitlines() if line.strip()]
    s.target_segments = _json.dumps(segs)

    # Hypotheses: h1_title/h1_desc … h6_title/h6_desc
    hyps = []
    for i in range(1, 7):
        hyps.append({
            "code": f"H{i}",
            "title": form.get(f"h{i}_title", f"Pain {i}").strip() or f"Pain {i}",
            "description": form.get(f"h{i}_desc", "").strip(),
        })
    s.hypotheses_config = _json.dumps(hyps)
    s.updated_at = datetime.utcnow()
    session.add(s)
    session.commit()
    return RedirectResponse(url="/settings?saved=true", status_code=303)


# ── Company pages ─────────────────────────────────────────────────────────────

@app.get("/company/{company_id}", response_class=HTMLResponse)
def company_page(request: Request, company_id: int, session: Session = Depends(get_session)):
    company = session.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    leads = session.exec(select(Lead).where(Lead.company_id == company_id)).all()
    leads_sorted = sorted(leads, key=lambda l: (l.icp_score or -1), reverse=True)
    return templates.TemplateResponse("company.html", {
        "request": request,
        "company": company,
        "leads": [lead_to_dict(l) for l in leads_sorted],
        "statuses": [s.value for s in LeadStatus],
    })


@app.post("/api/companies/{company_id}/update")
def update_company(
    company_id: int,
    website: Optional[str] = Form(None),
    size: Optional[str] = Form(None),
    vertical: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    tech_stack: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    session: Session = Depends(get_session),
):
    company = session.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    if website is not None:   company.website = website.strip() or None
    if size is not None:      company.size = size or None
    if vertical is not None:  company.vertical = vertical or None
    if description is not None: company.description = description.strip() or None
    if tech_stack is not None:  company.tech_stack = tech_stack.strip() or None
    if notes is not None:       company.notes = notes.strip() or None
    company.updated_at = datetime.utcnow()
    session.add(company)
    session.commit()
    return RedirectResponse(url=f"/company/{company_id}?saved=true", status_code=303)


# ── API: Lead management ──────────────────────────────────────────────────────

@app.post("/api/leads/add")
def add_lead(
    name: str = Form(...),
    company: str = Form(...),
    url: str = Form(...),
    role: str = Form(""),
    location: str = Form(""),
    vertical: str = Form(""),
    description: str = Form(""),
    notes: str = Form(""),
    session: Session = Depends(get_session),
):
    data = {
        "name": name.strip(),
        "company": company.strip(),
        "url": url.strip(),
        "role": role.strip() or None,
        "location": location.strip() or None,
        "vertical": vertical.strip() or None,
        "description": description.strip(),
        "source": "manual",
        "found_at": datetime.utcnow(),
    }
    lead, created = upsert_lead(session, data)
    if notes.strip():
        lead.notes = notes.strip()
        session.add(lead)
        session.commit()
    return RedirectResponse(url=f"/lead/{lead.id}", status_code=303)


@app.post("/api/leads/import-csv")
async def import_csv(
    csv_text: str = Form(""),
    session: Session = Depends(get_session),
):
    if not csv_text.strip():
        raise HTTPException(status_code=400, detail="No CSV content provided")
    leads = parse_csv(csv_text)
    new_count = 0
    for data in leads:
        lead, created = upsert_lead(session, data)
        if created:
            new_count += 1
    return JSONResponse({"imported": new_count, "total_parsed": len(leads)})


@app.post("/api/leads/{lead_id}/update")
def update_lead(
    lead_id: int,
    status: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    contacted_date: Optional[str] = Form(None),
    call_date: Optional[str] = Form(None),
    call_notes: Optional[str] = Form(None),
    follow_up_date: Optional[str] = Form(None),
    contact_name: Optional[str] = Form(None),
    contact_email: Optional[str] = Form(None),
    pain_hypothesis: Optional[str] = Form(None),
    vertical: Optional[str] = Form(None),
    respondent_type: Optional[str] = Form(None),
    h1_verdict: Optional[str] = Form(None),
    h2_verdict: Optional[str] = Form(None),
    h3_verdict: Optional[str] = Form(None),
    h4_verdict: Optional[str] = Form(None),
    h5_verdict: Optional[str] = Form(None),
    h6_verdict: Optional[str] = Form(None),
    pain_severity: Optional[str] = Form(None),
    best_quote: Optional[str] = Form(None),
    interview_num: Optional[str] = Form(None),
    interviewer_closeness: Optional[str] = Form(None),
    interviewer_enthusiasm: Optional[str] = Form(None),
    session: Session = Depends(get_session),
):
    lead = session.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if status is not None:           lead.status = status
    if notes is not None:            lead.notes = notes
    if call_notes is not None:       lead.call_notes = call_notes
    if contact_name is not None:     lead.contact_name = contact_name
    if contact_email is not None:    lead.contact_email = contact_email
    if pain_hypothesis is not None:  lead.pain_hypothesis = pain_hypothesis
    if vertical is not None:         lead.vertical = vertical
    if respondent_type is not None:  lead.respondent_type = respondent_type
    if h1_verdict is not None:       lead.h1_verdict = h1_verdict or None
    if h2_verdict is not None:       lead.h2_verdict = h2_verdict or None
    if h3_verdict is not None:       lead.h3_verdict = h3_verdict or None
    if h4_verdict is not None:       lead.h4_verdict = h4_verdict or None
    if h5_verdict is not None:       lead.h5_verdict = h5_verdict or None
    if h6_verdict is not None:       lead.h6_verdict = h6_verdict or None
    if best_quote is not None:       lead.best_quote = best_quote
    if interview_num is not None:    lead.interview_num = interview_num
    if interviewer_closeness:
        try: lead.interviewer_closeness = int(interviewer_closeness)
        except ValueError: pass
    if interviewer_enthusiasm:
        try: lead.interviewer_enthusiasm = int(interviewer_enthusiasm)
        except ValueError: pass
    if pain_severity:
        try: lead.pain_severity = int(pain_severity)
        except ValueError: pass
    if contacted_date:
        lead.contacted_date = date.fromisoformat(contacted_date)
    if call_date:
        lead.call_date = date.fromisoformat(call_date)
    if follow_up_date:
        lead.follow_up_date = date.fromisoformat(follow_up_date)

    session.add(lead)
    session.commit()
    return RedirectResponse(url=f"/lead/{lead_id}", status_code=303)


@app.post("/api/leads/{lead_id}/rescore")
def trigger_rescore(lead_id: int, session: Session = Depends(get_session)):
    lead = rescore_lead(session, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return RedirectResponse(url=f"/lead/{lead_id}", status_code=303)


@app.delete("/api/leads/{lead_id}")
def delete_lead(lead_id: int, session: Session = Depends(get_session)):
    lead = session.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    session.delete(lead)
    session.commit()
    return JSONResponse({"status": "deleted"})


@app.get("/api/stats")
def get_stats(session: Session = Depends(get_session)):
    leads = session.exec(select(Lead)).all()
    return {
        "total": len(leads),
        "by_status": {s.value: sum(1 for l in leads if l.status == s.value) for s in LeadStatus},
        "score_dist": {
            "excellent": sum(1 for l in leads if (l.icp_score or 0) >= 80),
            "good": sum(1 for l in leads if 60 <= (l.icp_score or 0) < 80),
            "moderate": sum(1 for l in leads if 40 <= (l.icp_score or 0) < 60),
            "weak": sum(1 for l in leads if 0 < (l.icp_score or 0) < 40),
            "unscored": sum(1 for l in leads if l.icp_score is None),
        },
    }


# ── API: Find Leads (SerpAPI) ─────────────────────────────────────────────────

def _run_find_background():
    from finders import find_serpapi_linkedin_leads, find_hn_leads
    from scorer import score_unscored_leads
    from database import engine as _engine, get_settings as _get_settings, upsert_lead as _upsert
    from config import LINKEDIN_QUERIES
    from sqlmodel import Session as _S
    try:
        with _S(_engine) as sess:
            settings = _get_settings(sess)
        try:
            from icp_profile import get_linkedin_queries
            queries = get_linkedin_queries(settings)
        except Exception:
            queries = LINKEDIN_QUERIES

        leads_found = []
        leads_found.extend(find_serpapi_linkedin_leads(queries))
        leads_found.extend(find_hn_leads(queries[:3]))

        new_count = 0
        with _S(_engine) as sess:
            for data in leads_found:
                _, created = _upsert(sess, data)
                if created:
                    new_count += 1
            scored = score_unscored_leads(sess)

        with _find_lock:
            find_status.update({"running": False, "new_leads": new_count, "scored": scored, "error": None})
        logger.info(f"[find] Done — +{new_count} leads, {scored} scored")
    except Exception as e:
        logger.error(f"[find] Background run failed: {e}")
        with _find_lock:
            find_status.update({"running": False, "error": str(e)})


@app.post("/api/find")
def trigger_find(background_tasks: BackgroundTasks):
    with _find_lock:
        if find_status["running"]:
            return JSONResponse({"status": "already_running"}, status_code=409)
        find_status.update({
            "running": True,
            "started_at": datetime.utcnow().isoformat(),
            "new_leads": 0, "scored": 0, "error": None,
        })
    background_tasks.add_task(_run_find_background)
    return JSONResponse({"status": "started"})


@app.get("/api/find-status")
def get_find_status():
    return JSONResponse(find_status)


# ── API: Audio recording analysis ────────────────────────────────────────────

ALLOWED_AUDIO_EXTS = {".m4a", ".mp3", ".flac", ".wav", ".aac", ".ogg", ".avi", ".mov"}


@app.post("/api/leads/{lead_id}/analyze-recording")
async def analyze_recording_endpoint(
    lead_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    lead = session.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {ext or '(none)'}. Allowed: m4a mp3 flac wav aac ogg")

    contents = await file.read()
    tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
    tmp.write(contents)
    tmp.flush()
    tmp_path = tmp.name
    tmp.close()

    original_filename = file.filename or "recording"
    _analysis_status[lead_id] = {"running": True, "stage": "transcribing", "result": None, "error": None}

    loop = asyncio.get_event_loop()

    def _run_synthesis(transcript: str, lead_name: str, lead_company: str, lead_role: str) -> dict | None:
        from transcript_synthesizer import synthesize_transcript
        from database import engine as _engine, get_settings, get_hypotheses
        from sqlmodel import Session as _S
        from icp_profile import get_product_description, get_icp_definition
        with _S(_engine) as s:
            settings = get_settings(s)
            hypotheses = get_hypotheses(s)
            product = get_product_description(settings)
            icp = get_icp_definition(settings)
        return synthesize_transcript(
            transcript=transcript,
            lead_name=lead_name,
            lead_company=lead_company,
            lead_role=lead_role or "",
            product_desc=product,
            icp_def=icp,
            hypotheses=hypotheses,
        )

    async def _run_and_update():
        try:
            from audio_analyzer import analyze_recording
            result = await loop.run_in_executor(_audio_executor, analyze_recording, tmp_path)

            from database import engine as _engine
            from sqlmodel import Session as _S

            # Save transcript immediately
            with _S(_engine) as s:
                l = s.get(Lead, lead_id)
                if l:
                    separator = f"\n\n--- {original_filename} ---\n"
                    l.call_notes = (l.call_notes + separator if l.call_notes else "") + result["transcript"]
                    current = l.interviewer_enthusiasm or 0
                    l.interviewer_enthusiasm = max(current, result["suggested_enthusiasm"])
                    s.add(l)
                    s.commit()
                    lead_name = l.name
                    lead_company = l.company or ""
                    lead_role = l.role or ""

            # Step 2: synthesize signals from transcript
            _analysis_status[lead_id]["stage"] = "synthesizing"
            synthesis = await loop.run_in_executor(
                None, _run_synthesis, result["transcript"], lead_name, lead_company, lead_role
            )

            if synthesis:
                with _S(_engine) as s:
                    l = s.get(Lead, lead_id)
                    if l:
                        import json as _json
                        l.interview_synthesis = _json.dumps(synthesis)
                        # Pre-fill verdicts only where not already set manually
                        for i in range(1, 7):
                            field = f"h{i}_verdict"
                            if getattr(l, field) is None:
                                setattr(l, field, synthesis.get(f"h{i}_verdict"))
                        if l.pain_severity is None:
                            l.pain_severity = synthesis.get("pain_severity")
                        if not l.best_quote:
                            l.best_quote = synthesis.get("best_quote")
                        s.add(l)
                        s.commit()

            result["synthesis"] = synthesis
            _analysis_status[lead_id] = {"running": False, "stage": "done", "result": result, "error": None}
        except Exception as e:
            logger.error(f"[audio] Analysis failed for lead {lead_id}: {e}")
            _analysis_status[lead_id] = {"running": False, "stage": "error", "result": None, "error": str(e)}
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    asyncio.create_task(_run_and_update())
    return JSONResponse({"status": "started", "lead_id": lead_id})


@app.get("/api/leads/{lead_id}/analyze-status")
def get_analysis_status(lead_id: int):
    status = _analysis_status.get(lead_id, {"running": False, "result": None, "error": None})
    return JSONResponse(status)
