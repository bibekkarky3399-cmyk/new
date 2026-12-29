"""Opportunities, the measured SEO report, and insights from real channel numbers."""
from __future__ import annotations
import csv
import io
import json
import re
from datetime import date, datetime
from statistics import median
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.compliance import checks
from app.content import scripts
from app.core import app_settings
from app.database.session import get_db
from app.models.analytics import VideoPerformance
from app.models.content import SeoPackage
from app.models.control import ContentOpportunity
from app.models.production import ProductionProject
from app.models.publishing import UploadRequest
from app.models.studio import PlanEntry
from app.system import trash

router = APIRouter(prefix="/api/growth", tags=["growth"])
STOP = set("the a an of and or to in on for with how why what is are was were from by at it its this that you your".split())


# ---------- opportunities ----------
def opportunity_dict(o: ContentOpportunity) -> dict:
    d = o.data_json or {}
    return {"id": o.id, "topic": o.topic, "status": o.status, "pillar": o.pillar, "kind": o.kind, "confidence": o.confidence, "verified": d.get("verified", []), "competitors": d.get("competitors", []), "estimates": d.get("estimates", {}), "note": d.get("note", ""), "created_at": o.created_at.isoformat()}


class OpportunityIn(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    pillar: str = Field(default="", max_length=160)
    kind: Literal["evergreen", "trending", "seasonal", "unknown"] = "unknown"
    note: str = Field(default="", max_length=4000)


class OpportunityEdit(BaseModel):
    topic: str | None = Field(default=None, min_length=3, max_length=300)
    status: Literal["new", "saved", "planned", "rejected"] | None = None
    pillar: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=4000)


def _opportunity(db: Session, oid: int) -> ContentOpportunity:
    row = db.get(ContentOpportunity, oid)
    if not row:
        raise HTTPException(404, "Opportunity not found.")
    return row


@router.get("/opportunities")
def list_opportunities(db: Session = Depends(get_db)):
    return [opportunity_dict(o) for o in db.query(ContentOpportunity).order_by(ContentOpportunity.id.desc())]


@router.post("/opportunities", status_code=201)
def add_opportunity(body: OpportunityIn, db: Session = Depends(get_db)):
    """The owner's own idea. It has no evidence, and says so."""
    row = ContentOpportunity(topic=body.topic, pillar=body.pillar, kind=body.kind, confidence="low", status="saved", data_json={"note": body.note, "verified": [], "estimates": {}})
    db.add(row)
    db.commit()
    return opportunity_dict(row)


@router.patch("/opportunities/{oid}")
def edit_opportunity(oid: int, body: OpportunityEdit, db: Session = Depends(get_db)):
    row = _opportunity(db, oid)
    for k, v in body.model_dump(exclude_none=True, exclude={"note"}).items():
        setattr(row, k, v)
    if body.note is not None:
        row.data_json = {**row.data_json, "note": body.note}
    db.commit()
    return opportunity_dict(row)


@router.delete("/opportunities/{oid}")
def delete_opportunity(oid: int, db: Session = Depends(get_db)):
    row = _opportunity(db, oid)
    return {"deleted": True, "id": oid, "trash_id": trash.put(db, "opportunity", row.topic, [row]).id}


@router.post("/opportunities/{oid}/plan")
def plan_opportunity(oid: int, publish_on: date, db: Session = Depends(get_db)):
    from app.orchestrator.routes import saved_niche
    row = _opportunity(db, oid)
    if not (niche := saved_niche(db)):
        raise HTTPException(409, "Describe your channel under Settings first.")
    entry = PlanEntry(topic=row.topic[:240], niche=niche, publish_on=publish_on, config_json={})
    row.status = "planned"
    db.add(entry)
    db.commit()
    return {"plan_id": entry.id, "opportunity": opportunity_dict(row)}


@router.get("/opportunities/export")
def export_opportunities(db: Session = Depends(get_db)):
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["topic", "status", "pillar", "kind", "confidence", "target_audience (estimate)", "search_intent (estimate)", "gap (estimate)", "appeal (estimate)", "format", "next_action", "sources"])
    safe = lambda v: f"'{v}" if str(v)[:1] in "=+-@" else v  # a spreadsheet must not run a topic as a formula
    for o in db.query(ContentOpportunity).order_by(ContentOpportunity.id):
        d, e = o.data_json or {}, (o.data_json or {}).get("estimates", {})
        out.writerow([safe(x) for x in (o.topic, o.status, o.pillar, o.kind, o.confidence, *(e.get(k, "") for k in ("target_audience", "search_intent", "gap", "appeal", "format", "next_action")), " ".join(v["url"] for v in d.get("verified", []) if v.get("url")))])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="opportunities.csv"'})


# ---------- SEO ----------
class SeoCheck(BaseModel):
    project_id: int
    title: str = Field(max_length=200)
    description: str = Field(default="", max_length=10_000)
    tags: list[str] = Field(default_factory=list, max_length=200)
    thumbnail_text: str = Field(default="", max_length=200)


def keywords(text: str, count: int = 8) -> list[str]:
    seen: dict[str, int] = {}
    for w in re.findall(r"[^\W\d_]{4,}", (text or "").lower()):
        if w not in STOP:
            seen[w] = seen.get(w, 0) + 1
    return [w for w, n in sorted(seen.items(), key=lambda x: -x[1]) if n > 1][:count]


@router.post("/seo/report")
def seo_report(body: SeoCheck, db: Session = Depends(get_db)):
    """Checks that can be measured from the text. This is not a ranking score; YouTube publishes none."""
    p = db.get(ProductionProject, body.project_id)
    if not p:
        raise HTTPException(404, "Project not found.")
    main, title = keywords(p.script), body.title.strip()
    has = lambda text: [w for w in main if w[:5] in text.lower()]
    items: list[dict] = []
    add = lambda area, ok, detail, fix="": items.append({"area": area, "ok": ok, "detail": detail, "fix": "" if ok else fix})
    add("Title length", 0 < len(title) <= 70, f"{len(title)} characters.", "Long titles are cut off in lists. Aim for 70 characters or fewer; 100 is YouTube's limit." if title else "Write a title.")
    if main:
        add("Title and content", bool(has(title)), f"The script talks mostly about: {', '.join(main[:5])}.", "Name the main subject in the title.")
        add("Thumbnail and content", not body.thumbnail_text or bool(has(f"{title} {body.thumbnail_text}")), "The thumbnail text and title were compared with the script.", "The thumbnail should show what the video is about.")
    repeated = body.thumbnail_text and checks.overlap(body.thumbnail_text, title, 2) > 0.7
    add("Thumbnail text", not repeated, "The thumbnail adds to the title." if body.thumbnail_text else "No thumbnail text was given.", "The thumbnail repeats the title. Use it to add a second idea.")
    bait = re.search(checks.CLICKBAIT, f"{title} {body.thumbnail_text}")
    add("Honest promise", not bait, "No clickbait phrase was found." if not bait else f"“{bait.group(0)}” is a clickbait phrase.", "Say what the video really shows.")
    first = " ".join(body.description.split())[:150]
    add("Description opening", len(first) >= 80 and (not main or bool(has(first))), "The first 150 characters appear in search results.", "Start with one or two sentences that name the subject and what the viewer learns.")
    chapters = re.findall(r"(?m)^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s+\S", body.description)
    seconds = sum(float(s.get("duration", 0)) for s in (p.timeline_json or {}).get("scenes", []))
    if seconds > 180:
        add("Chapters", len(chapters) >= 3 and chapters[0] in ("0:00", "00:00"), f"{len(chapters)} chapters found.", "Add at least three chapters, the first at 0:00 and each at least 10 seconds long.")
    hashtags = re.findall(r"(?<!\w)#\w+", body.description)
    add("Hashtags", len(hashtags) <= 5, f"{len(hashtags)} hashtags.", "Use up to three to five. YouTube ignores all hashtags when there are more than 60.")
    words = re.findall(r"\w+", body.description.lower())
    stuffed = [w for w in set(words) if len(w) > 3 and w not in STOP and words.count(w) > max(8, len(words) * 0.06)]
    add("Natural wording", not stuffed, "No word is repeated unnaturally." if not stuffed else f"Repeated very often: {', '.join(stuffed[:4])}.", "Write for people. Keyword stuffing breaks YouTube's metadata policy.")
    total = sum(len(t) + 1 for t in body.tags)
    add("Tags", total <= 500, f"{len(body.tags)} tags, {total} of 500 characters. Tags matter little; they help mainly with misspellings.", "Remove some tags.")
    missing = [x for x in scripts.credits(db, p.timeline_json or {}) if x not in body.description]
    add("Credits", not missing, "All required credits are present." if not missing else f"{len(missing)} required credits are missing.", "Add: " + "; ".join(missing)[:600])
    captions = bool((p.timeline_json or {}).get("subtitles_enabled", True))
    add("Captions", captions, "Subtitles are made with the video and can be uploaded." if captions else "Subtitles are switched off for this project.", "Switch subtitles on in the editor. Captions help viewers and search.")
    same = [u.title for u in db.query(UploadRequest).filter(UploadRequest.upload_status == "uploaded") if u.title.strip().lower() == title.lower()]
    add("Different from earlier videos", not same, "No earlier upload has this title." if not same else "An earlier upload has exactly this title.", "Choose a different title.")
    return {"checks": items, "passed": sum(x["ok"] for x in items), "total": len(items), "main_words": main, "note": "A checklist of measurable facts. It does not predict ranking, views or clicks."}


# ---------- insights ----------
@router.get("/insights")
def insights(db: Session = Depends(get_db)):
    """What the stored numbers show. Each statement carries its sample size; small samples are called small."""
    latest: dict[str, VideoPerformance] = {}
    for v in db.query(VideoPerformance).order_by(VideoPerformance.period_end, VideoPerformance.id):
        latest[v.video_id] = v
    has = lambda v, name: name in json.loads(v.measured_json or "[]") if v.measured_json else bool(getattr(v, name))
    uploads = {u.youtube_video_id: u for u in db.query(UploadRequest).filter(UploadRequest.youtube_video_id != "")}
    rows = []
    for v in latest.values():
        u = uploads.get(v.video_id)
        project = checks.of_upload(db, u).project if u else None
        seconds = sum(float(s.get("duration", 0)) for s in (project.timeline_json or {}).get("scenes", [])) if project else 0
        curve = json.loads(v.retention_json or "{}")
        points = curve.get("rows", []) if isinstance(curve, dict) else []
        rows.append({"video_id": v.video_id, "title": v.title or v.video_id, "views": v.views, "published": (v.published_at or "")[:10], "length_seconds": round(seconds) or None, "format": project.format if project else None, "average_view_seconds": v.average_view_duration if has(v, "average_view_duration") else None, "ctr": v.ctr if has(v, "ctr") else None, "impressions": v.impressions if has(v, "impressions") else None, "subscribers": v.subscribers_gained if has(v, "subscribers_gained") else None,
                     "revenue": v.estimated_revenue if has(v, "estimated_revenue") else None, "watch_hours": round(v.watch_minutes / 60, 1), "retention": points})
    if not rows:
        return {"videos": [], "groups": {}, "findings": [], "note": "No results are stored yet. Connect YouTube and sync, or import a CSV file under Analytics."}
    n, middle = len(rows), median(r["views"] for r in rows)
    findings: list[dict] = []
    say = lambda kind, text, videos, action: findings.append({"kind": kind, "text": text, "video_ids": [r["video_id"] for r in videos], "action": action, "sample": len(videos)})
    for r in rows:
        r["times_median"] = round(r["views"] / middle, 1) if middle else None
        r["viewed_share"] = round(r["average_view_seconds"] / r["length_seconds"], 2) if r["average_view_seconds"] and r["length_seconds"] else None
        r["rpm"] = round(r["revenue"] / r["views"] * 1000, 2) if r["revenue"] and r["views"] else None
    if n >= 4:
        if up := [r for r in rows if (r["times_median"] or 0) >= 2]:
            say("outperforming", f"{len(up)} of {n} videos have at least twice the median of {middle:g} views.", up, "Look at what these videos share, then test one follow-up on the same subject.")
        rated = [r for r in rows if r["ctr"] is not None and (r["impressions"] or 0) >= 1000]
        if len(rated) >= 4:
            mid = median(r["ctr"] for r in rated)
            if low := [r for r in rated if r["ctr"] < mid * 0.6]:
                say("thumbnail", f"{len(low)} videos have a click-through rate well below your own median of {mid:.1f}%.", low, "Try a clearer thumbnail or title on one of them, and change only one thing at a time.")
    weak = []
    for r in rows:
        early = [p for p in r["retention"] if 0 < float(p.get("elapsedVideoTimeRatio") or 0) <= 0.15]
        value = early and float(early[-1].get("audienceWatchRatio") or 0)
        if value and value < 0.6:
            weak.append(r)
    if weak:
        say("weak_opening", f"{len(weak)} videos lose more than 40% of viewers in the first 15% of their length.", weak, "Shorten the introduction and show the promised subject in the first sentence.")
    groups: dict[str, list] = {}
    pillars = [p.name for p in app_settings.read("strategy").pillars]
    band = lambda s: "unknown" if not s else "under 1 minute" if s < 60 else "1 to 5 minutes" if s < 300 else "5 to 10 minutes" if s < 600 else "over 10 minutes"
    weekday = lambda d: datetime.fromisoformat(d).strftime("%A") if re.match(r"\d{4}-\d\d-\d\d$", d) else "unknown"
    topic = lambda t: next((p for p in pillars if any(w in t.lower() for w in re.findall(r"\w{4,}", p.lower()))), "other")
    for name, key in (("format", lambda r: r["format"] or "unknown"), ("length", lambda r: band(r["length_seconds"])), ("publishing day", lambda r: weekday(r["published"])), ("content pillar", lambda r: topic(r["title"]))):
        found: dict[str, list] = {}
        for r in rows:
            found.setdefault(key(r), []).append(r["views"])
        groups[name] = sorted(({"group": k, "videos": len(v), "median_views": median(v), "small_sample": len(v) < 5} for k, v in found.items()), key=lambda x: -x["median_views"])
    for r in rows:
        r.pop("retention")
    return {"videos": sorted(rows, key=lambda r: -r["views"]), "groups": groups, "findings": findings, "median_views": middle, "note": ("There are fewer than four videos, too few to compare. " if n < 4 else "") + "These numbers show what happened together, not what caused it. Groups with fewer than five videos are marked as small samples."}


@router.get("/seo/{project_id}/latest")
def latest_seo(project_id: int, db: Session = Depends(get_db)):
    row = db.query(SeoPackage).filter_by(project_id=project_id).order_by(SeoPackage.id.desc()).first()
    return scripts.seo_dict(row) if row else None
