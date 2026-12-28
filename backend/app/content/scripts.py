"""Script versions, code-measured pacing, and the bridge from a script to a production timeline."""
from __future__ import annotations
import re
from sqlalchemy.orm import Session
from app.core.job_queue import PermanentError
from app.models.content import ScriptClaim, ScriptVersion, SeoPackage
from app.models.production import MediaAsset, ProductionProject
from app.production.schemas import Timeline

WORDS_PER_SECOND = 2.5  # about 150 words per minute, a normal documentary pace


def words(text: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", text or ""))


def spoken_seconds(text: str) -> float:
    return round(max(2.0, words(text) / WORDS_PER_SECOND), 1)


def metrics(scenes: list[dict]) -> dict:
    """Measurements only. These describe the text; they do not predict real audience retention."""
    text = " ".join(s.get("narration", "") for s in scenes)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    lengths = [words(s) for s in sentences]
    opening = " ".join(text.split()[:38])  # roughly the first 15 seconds
    flags = []
    for i, s in enumerate(scenes, 1):
        if spoken_seconds(s.get("narration", "")) > 60:
            flags.append(f"Scene {i} runs over 60 seconds without a visual change.")
    if lengths and max(lengths) > 35:
        flags.append(f"The longest sentence has {max(lengths)} words, which is hard to follow by ear.")
    return {"words": words(text), "estimated_seconds": round(sum(spoken_seconds(s.get("narration", "")) for s in scenes), 1), "scenes": len(scenes), "average_sentence_words": round(sum(lengths) / len(lengths), 1) if lengths else 0,
            "opening_text": opening, "opening_has_question_or_number": bool(re.search(r"[?\d]", opening)), "flags": flags}


def clean_scenes(scenes: list[dict]) -> list[dict]:
    out = [{"title": str(s.get("title", ""))[:240], "narration": str(s.get("narration", "")).strip(), "visual": str(s.get("visual", ""))[:2000], "source_ids": [int(x) for x in s.get("source_ids") or []]} for s in scenes]
    if not any(s["narration"] for s in out):
        raise PermanentError("The script has no narration.")
    return out


def version_dict(v: ScriptVersion, full: bool = True) -> dict:
    data = {"id": v.id, "project_id": v.project_id, "version": v.version, "source": v.source, "note": v.note, "report_id": v.report_id, "created_at": v.created_at.isoformat(), "metrics": metrics(v.scenes_json)}
    return {**data, "scenes": v.scenes_json, "analysis": v.analysis_json} if full else data


def latest(db: Session, project_id: int) -> ScriptVersion | None:
    return db.query(ScriptVersion).filter_by(project_id=project_id).order_by(ScriptVersion.version.desc()).first()


def save(db: Session, project_id: int, scenes: list[dict], source: str, note: str = "", report_id: int | None = None) -> ScriptVersion:
    project = db.get(ProductionProject, project_id)
    if not project:
        raise PermanentError("Production project not found.")
    previous = latest(db, project_id)
    v = ScriptVersion(project_id=project_id, version=previous.version + 1 if previous else 1, source=source, note=note[:400], scenes_json=clean_scenes(scenes), report_id=report_id or (previous.report_id if previous else None))
    db.add(v)
    project.script = "\n\n".join(s["narration"] for s in v.scenes_json)
    project.timeline_json = {**Timeline.model_validate(project.timeline_json or {}).model_dump(), "script_approved": False}
    db.commit()
    db.refresh(v)
    return v


def claim_dict(c: ScriptClaim) -> dict:
    return {k: getattr(c, k) for k in ("id", "script_version_id", "scene_index", "claim", "status", "confidence", "explanation", "resolution", "resolution_note")} | {"evidence": c.evidence_json}


def unresolved_claims(db: Session, version_id: int) -> list[ScriptClaim]:
    return [c for c in db.query(ScriptClaim).filter_by(script_version_id=version_id) if c.status != "supported" and not c.resolution]


def build_timeline(db: Session, v: ScriptVersion, approved: bool, plan: dict[int, dict] | None = None) -> ProductionProject:
    """Turn a script into timeline scenes. A scene without cleared footage gets a locally drawn title card."""
    from app.production.images import make_title_card
    from app.production.service import register_asset
    project = db.get(ProductionProject, v.project_id)
    scenes = []
    for i, s in enumerate(v.scenes_json):
        item = (plan or {}).get(i, {})
        asset = db.get(MediaAsset, item["asset_id"]) if item.get("asset_id") else None
        if not asset:
            card = make_title_card(s["title"], "", project.format, i)
            asset = register_asset(db, f"Title card: {s['title']}", card, "image", "permission_granted", "Original graphic drawn by this application. No third-party material.", "", "", True)
        scenes.append({"id": f"scene-{i + 1}", "title": s["title"], "asset_id": asset.id, "duration": min(600, spoken_seconds(s["narration"]) + 0.6), "narration": s["narration"], "transition": item.get("transition", "fade"), "approved": approved, "visual": s["visual"]})
    # Music, subtitle and quality choices belong to the project; only narration is tied to the old scenes.
    kept = Timeline.model_validate(project.timeline_json or {}).model_dump(exclude={"scenes", "script_approved", "narration_path", "narration_approved"})
    project.timeline_json = Timeline(**kept, scenes=scenes, script_approved=approved).model_dump()
    project.script = "\n\n".join(s["narration"] for s in v.scenes_json)
    db.commit()
    return project


def chapters(timeline: dict) -> list[str]:
    """YouTube chapters need at least three entries of ten seconds or more, starting at 0:00."""
    out, at, last = [], 0.0, None
    for s in timeline.get("scenes", []):
        if s.get("title") and (last is None or at - last >= 10):
            t = int(at)
            stamp = f"{t // 3600}:{t % 3600 // 60:02}:{t % 60:02}" if t >= 3600 else f"{t // 60}:{t % 60:02}"
            out.append(f"{stamp} {s['title']}")
            last = at
        at += float(s.get("duration") or 0)
    return out if len(out) >= 3 and last is not None and at - last >= 10 else []


def credits(db: Session, timeline: dict) -> list[str]:
    ids = list(dict.fromkeys(s.get("asset_id") for s in timeline.get("scenes", []) if s.get("asset_id")))
    return list(dict.fromkeys(a.attribution for i in ids if (a := db.get(MediaAsset, i)) and a.attribution and a.source_url))


def seo_dict(p: SeoPackage) -> dict:
    return {"id": p.id, "project_id": p.project_id, "title": p.title, "title_options": p.title_options, "description": p.description, "tags": p.tags, "source": p.source, "created_at": p.created_at.isoformat()}


def clean_tags(tags: list[str]) -> list[str]:
    """YouTube counts quotes around multi-word tags and commas toward its 500-character limit."""
    out, used = [], 0
    for tag in dict.fromkeys(re.sub(r"[<>,\"]", "", t).strip() for t in tags):
        cost = len(tag) + (2 if " " in tag else 0) + 1
        if tag and used + cost <= 500:
            out.append(tag)
            used += cost
    return out
