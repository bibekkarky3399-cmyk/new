from fastapi import APIRouter, Depends, HTTPException, Query
from app.system import trash
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.intelligence import NicheProfile, ResearchReport, ResearchSource, IdeaBatch, TrendObservation, CompetitorVideo
from app.intelligence.schemas import NicheUpdate, ResearchRequest, IdeaRequest, TrendSignal, CompetitorImport
from app.intelligence.engine import seed_niche, create_research_report, source_dict, score_ideas, youtube_competitor_search, search_web_sources

router = APIRouter(prefix="/api/intelligence", tags=["Audience & Research Intelligence"])

@router.get("/niche")
def get_niche(db: Session = Depends(get_db)):
    n = seed_niche(db)
    return {"id": n.id, "name": n.name, "description": n.description, "target_audience": n.target_audience, "viewer_interests": n.viewer_interests, "viewer_questions": n.viewer_questions, "recurring_problems": n.recurring_problems, "content_gaps": n.content_gaps, "competitor_channels": n.competitor_channels}

@router.put("/niche")
def update_niche(payload: NicheUpdate, db: Session = Depends(get_db)):
    n = seed_niche(db)
    for key, value in payload.model_dump().items(): setattr(n, key, value)
    db.commit(); db.refresh(n)
    return get_niche(db)

@router.get("/sources/starter")
def starter_sources():
    from app.intelligence.engine import STARTER_SOURCES
    return {"priority": "primary and official sources", "items": STARTER_SOURCES}

@router.get("/search")
def search_sources(query: str, max_results: int = 8):
    return search_web_sources(query, max_results)

@router.post("/research")
def research(payload: ResearchRequest, db: Session = Depends(get_db)):
    search_result = search_web_sources(payload.topic, 8) if payload.search_web else {"status": "disabled", "items": []}
    discovered_urls = [x["url"] for x in search_result.get("items", []) if x.get("url")]
    all_urls = list(dict.fromkeys([str(u) for u in payload.source_urls] + discovered_urls))[:20]
    try:
        report = create_research_report(db, payload.topic, payload.research_question, all_urls, payload.include_starter_sources, {x["url"]: x["title"] for x in search_result.get("items", [])})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Research report could not be saved: {type(exc).__name__}")
    sources = db.scalars(select(ResearchSource).where(ResearchSource.report_id == report.id).order_by(ResearchSource.id)).all()
    return {"id": report.id, "topic": report.topic, "question": report.question, "status": report.status, "source_count": report.source_count, "retrieved_source_count": report.retrieved_source_count, "web_search": search_result, "findings": report.findings, "conflicts": report.conflicts, "limitations": report.limitations, "sources": [source_dict(s) for s in sources], "created_at": report.created_at.isoformat()}

@router.get("/research/reports")
def list_reports(db: Session = Depends(get_db)):
    reports = db.scalars(select(ResearchReport).order_by(ResearchReport.created_at.desc()).limit(100)).all()
    return [{"id": r.id, "topic": r.topic, "status": r.status, "source_count": r.source_count, "created_at": r.created_at.isoformat()} for r in reports]

@router.get("/research/reports/{report_id}")
def report_detail(report_id: int, db: Session = Depends(get_db)):
    r = db.get(ResearchReport, report_id)
    if not r: raise HTTPException(status_code=404, detail="Research report not found")
    sources = db.scalars(select(ResearchSource).where(ResearchSource.report_id == r.id)).all()
    return {"id": r.id, "topic": r.topic, "question": r.question, "status": r.status, "source_count": r.source_count, "retrieved_source_count": r.retrieved_source_count, "findings": r.findings, "conflicts": r.conflicts, "limitations": r.limitations, "synthesis": r.synthesis_json or {}, "sources": [source_dict(s) for s in sources]}

@router.delete("/research/reports/{report_id}")
def delete_report(report_id: int, db: Session = Depends(get_db)):
    r = db.get(ResearchReport, report_id)
    if not r: raise HTTPException(status_code=404, detail="Research report not found")
    trash.put(db, "research report", r.topic, [r, *db.scalars(select(ResearchSource).where(ResearchSource.report_id == r.id))])
    return {"deleted": True, "id": report_id}

@router.post("/ideas/generate")
def generate_ideas(payload: IdeaRequest, db: Session = Depends(get_db)):
    report = db.get(ResearchReport, payload.report_id) if payload.report_id else None
    if payload.report_id and not report: raise HTTPException(status_code=404, detail="Research report not found")
    payload.niche = payload.niche.strip() or seed_niche(db).name
    if not payload.niche and not payload.topic_seed.strip(): raise HTTPException(status_code=422, detail="Enter a topic, or save your channel's subject under Settings first.")
    ideas = score_ideas(payload.niche, payload.topic_seed, payload.count, report)
    batch = IdeaBatch(niche=payload.niche, topic_seed=payload.topic_seed, ideas=ideas)
    db.add(batch); db.commit(); db.refresh(batch)
    return {"batch_id": batch.id, "niche": batch.niche, "topic_seed": batch.topic_seed, "count": len(ideas), "shortlist": ideas[:20], "production_candidates": ideas[:5], "ideas": ideas, "scoring_method": {"weights": {"audience_interest": 20, "search_opportunity": 15, "originality": 15, "evidence_availability": 15, "footage_availability": 15, "retention_potential": 10, "commercial_suitability": 5, "production_complexity_inverse": 5}, "scale": "0-10 per dimension; weighted total converted to 0-100", "caveat": "Search opportunity is neutral/unmeasured unless a search-demand integration is connected. Audience and commercial scores are editorial hypotheses, not measured analytics or revenue predictions."}}

@router.get("/ideas/batches")
def idea_batches(db: Session = Depends(get_db)):
    batches = db.scalars(select(IdeaBatch).order_by(IdeaBatch.created_at.desc()).limit(50)).all()
    return [{"id": b.id, "niche": b.niche, "topic_seed": b.topic_seed, "count": len(b.ideas or []), "created_at": b.created_at.isoformat()} for b in batches]

@router.get("/ideas/batches/{batch_id}")
def idea_batch(batch_id: int, db: Session = Depends(get_db)):
    b = db.get(IdeaBatch, batch_id)
    if not b: raise HTTPException(status_code=404, detail="Idea batch not found")
    return {"id": b.id, "niche": b.niche, "topic_seed": b.topic_seed, "ideas": b.ideas}

@router.delete("/ideas/batches/{batch_id}")
def delete_idea_batch(batch_id: int, db: Session = Depends(get_db)):
    b = db.get(IdeaBatch, batch_id)
    if not b: raise HTTPException(status_code=404, detail="Idea batch not found")
    trash.put(db, "idea list", f"Ideas {batch_id}", [b])
    return {"deleted": True, "id": batch_id}

@router.get("/trends/discover")
def discover_trends(query: str = Query(min_length=2, max_length=200), max_results: int = 10, db: Session = Depends(get_db)):
    result = youtube_competitor_search(query, max_results)
    observations = db.scalars(select(TrendObservation).where(TrendObservation.topic.ilike(f"%{query}%")).order_by(TrendObservation.created_at.desc()).limit(100)).all()
    historical = {"status": "observations_available" if observations else "not_available", "note": "These are user-imported dated observations, not independently collected Google Trends data." if observations else "Import dated observations from Google Trends exports or another licensed dataset to compare periods.", "observations": [{"topic": o.topic, "source": o.source, "signal_type": o.signal_type, "value": o.value, "period": o.period} for o in observations]}
    current_status = "competing_content_signal_only" if result.get("items") else "not_measured"
    return {"query": query, "current_interest": {"status": current_status, "note": "YouTube search results indicate competing content and discoverability, not search volume or viewer demand."}, "historical_interest": historical, "competing_videos": result, "research_opportunity": "Compare source depth, angle, recency and unanswered questions manually; no demand estimate is inferred from result count."}

@router.post("/trends/observations")
def add_trend_observation(payload: TrendSignal, db: Session = Depends(get_db)):
    row = TrendObservation(**payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, **payload.model_dump(), "created_at": row.created_at.isoformat()}

@router.get("/trends/observations")
def list_trend_observations(topic: str | None = None, db: Session = Depends(get_db)):
    q = select(TrendObservation).order_by(TrendObservation.created_at.desc())
    if topic: q = q.where(TrendObservation.topic.ilike(f"%{topic}%"))
    rows = db.scalars(q.limit(200)).all()
    return [{"id": x.id, "topic": x.topic, "source": x.source, "signal_type": x.signal_type, "value": x.value, "period": x.period, "notes": x.notes, "created_at": x.created_at.isoformat()} for x in rows]

@router.get("/competitors/search")
def competitor_search(query: str = Query(min_length=2, max_length=200), max_results: int = 10):
    return youtube_competitor_search(query, max_results)

@router.post("/competitors/import")
def import_competitor(payload: CompetitorImport, db: Session = Depends(get_db)):
    row = CompetitorVideo(**payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, **payload.model_dump()}

@router.get("/competitors")
def list_competitors(db: Session = Depends(get_db)):
    rows = db.scalars(select(CompetitorVideo).order_by(CompetitorVideo.created_at.desc()).limit(200)).all()
    return [{"id": x.id, "video_title": x.video_title, "channel_title": x.channel_title, "video_url": x.video_url, "published_at": x.published_at, "view_count": x.view_count, "source": x.source} for x in rows]
