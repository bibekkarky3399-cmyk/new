from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy.orm import Session
from app.content import footage, scripts
from app.core.job_queue import PermanentError, RetryableError
from app.database.session import get_db
from app.models.content import FootageCandidate, ScriptClaim, ScriptVersion, SeoPackage
from app.models.intelligence import ResearchReport
from app.models.production import ProductionProject

router = APIRouter(prefix="/api/content", tags=["content"])


class SceneIn(BaseModel):
    title: str = Field(default="", max_length=240)
    narration: str = Field(default="", max_length=20000)
    visual: str = Field(default="", max_length=2000)
    source_ids: list[int] = Field(default_factory=list, max_length=50)


class ScriptIn(BaseModel):
    scenes: list[SceneIn] = Field(min_length=1, max_length=400)
    note: str = Field(default="", max_length=400)
    report_id: int | None = None


class ClaimDecision(BaseModel):
    resolution: Literal["accepted", ""]
    note: str = Field(default="", max_length=2000)


class FootageSearch(BaseModel):
    query: str = Field(min_length=2, max_length=300)
    providers: list[Literal["wikimedia", "internet_archive", "nasa", "pexels"]] = Field(default=["wikimedia"], min_length=1)
    project_id: int | None = None
    scene_index: int | None = Field(default=None, ge=0)


class FootageClear(BaseModel):
    approved_by: str = Field(min_length=1, max_length=160)
    basis: str = Field(min_length=10, max_length=2000)


class SeoIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=100)


def _get(db: Session, model, row_id: int, name: str):
    row = db.get(model, row_id)
    if not row:
        raise HTTPException(404, f"{name} not found.")
    return row


@router.get("/projects/{project_id}/scripts")
def list_scripts(project_id: int, db: Session = Depends(get_db)):
    _get(db, ProductionProject, project_id, "Project")
    return [scripts.version_dict(v, False) for v in db.query(ScriptVersion).filter_by(project_id=project_id).order_by(ScriptVersion.version.desc())]


@router.get("/scripts/{version_id}")
def get_script(version_id: int, db: Session = Depends(get_db)):
    return scripts.version_dict(_get(db, ScriptVersion, version_id, "Script version"))


@router.post("/projects/{project_id}/scripts", status_code=201)
def save_script(project_id: int, body: ScriptIn, db: Session = Depends(get_db)):
    _get(db, ProductionProject, project_id, "Project")
    if body.report_id:
        _get(db, ResearchReport, body.report_id, "Research report")
    try:
        return scripts.version_dict(scripts.save(db, project_id, [s.model_dump() for s in body.scenes], "manual", body.note, body.report_id))
    except PermanentError as exc:
        raise HTTPException(422, str(exc))


@router.post("/scripts/{version_id}/restore", status_code=201)
def restore_script(version_id: int, db: Session = Depends(get_db)):
    v = _get(db, ScriptVersion, version_id, "Script version")
    return scripts.version_dict(scripts.save(db, v.project_id, v.scenes_json, "restore", f"Restored version {v.version}", v.report_id))


@router.post("/scripts/{version_id}/timeline")
def script_to_timeline(version_id: int, db: Session = Depends(get_db)):
    """Build an editable timeline from a script. Scenes stay unapproved until the owner approves them."""
    from app.production.service import project_dict
    return project_dict(scripts.build_timeline(db, _get(db, ScriptVersion, version_id, "Script version"), approved=False))


@router.get("/scripts/{version_id}/claims")
def list_claims(version_id: int, db: Session = Depends(get_db)):
    _get(db, ScriptVersion, version_id, "Script version")
    rows = [scripts.claim_dict(c) for c in db.query(ScriptClaim).filter_by(script_version_id=version_id).order_by(ScriptClaim.scene_index, ScriptClaim.id)]
    return {"claims": rows, "unresolved": sum(c["status"] != "supported" and not c["resolution"] for c in rows)}


@router.patch("/claims/{claim_id}")
def decide_claim(claim_id: int, body: ClaimDecision, db: Session = Depends(get_db)):
    c = _get(db, ScriptClaim, claim_id, "Claim")
    if body.resolution and len(body.note.strip()) < 10:
        raise HTTPException(422, "Explain why this claim may stay in the script.")
    c.resolution, c.resolution_note = body.resolution, body.note.strip()
    db.commit()
    return scripts.claim_dict(c)


@router.get("/footage/providers")
def footage_providers():
    return footage.provider_status()


@router.post("/footage/search")
def search_footage(body: FootageSearch, db: Session = Depends(get_db)):
    if body.project_id:
        _get(db, ProductionProject, body.project_id, "Project")
    found, errors = footage.search(body.query, list(body.providers), 12)
    return {"items": [footage.candidate_dict(c) for c in footage.store(db, found, body.project_id, body.scene_index, body.query)], "errors": errors}


@router.get("/footage")
def list_footage(project_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(FootageCandidate)
    if project_id:
        q = q.filter_by(project_id=project_id)
    return [footage.candidate_dict(c) for c in q.order_by(FootageCandidate.scene_index, FootageCandidate.id.desc()).limit(500)]


@router.post("/footage/{candidate_id}/download")
def download_footage(candidate_id: int, db: Session = Depends(get_db)):
    from app.production.service import asset_dict
    c = _get(db, FootageCandidate, candidate_id, "Footage")
    try:
        asset = footage.download(db, c)
    except (PermanentError, ValueError) as exc:
        raise HTTPException(409, str(exc))
    except RetryableError as exc:
        raise HTTPException(503, str(exc))
    if c.project_id is not None and c.scene_index is not None:
        db.query(FootageCandidate).filter_by(project_id=c.project_id, scene_index=c.scene_index).update({"selected": False})
        c.selected = True
        db.commit()
    return {"footage": footage.candidate_dict(c), "asset": asset_dict(asset)}


@router.post("/footage/{candidate_id}/clear")
def clear_footage(candidate_id: int, body: FootageClear, db: Session = Depends(get_db)):
    """Record the owner's own rights decision for an item the licence rules could not clear."""
    c = _get(db, FootageCandidate, candidate_id, "Footage")
    if c.rights_decision == "blocked":
        raise HTTPException(409, c.rights_note)
    try:
        footage.clear_asset(db, c, body.approved_by.strip(), body.basis.strip())
    except PermanentError as exc:
        raise HTTPException(409, str(exc))
    return footage.candidate_dict(c)


@router.delete("/footage/{candidate_id}")
def delete_footage(candidate_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, FootageCandidate, candidate_id, "Footage"))
    db.commit()
    return {"deleted": True, "id": candidate_id, "note": "A downloaded file stays in the media library."}


@router.get("/projects/{project_id}/seo")
def list_seo(project_id: int, db: Session = Depends(get_db)):
    return [scripts.seo_dict(p) for p in db.query(SeoPackage).filter_by(project_id=project_id).order_by(SeoPackage.id.desc())]


@router.post("/projects/{project_id}/seo", status_code=201)
def save_seo(project_id: int, body: SeoIn, db: Session = Depends(get_db)):
    _get(db, ProductionProject, project_id, "Project")
    if any(ch in body.title + body.description for ch in "<>"):
        raise HTTPException(422, "YouTube does not allow < or > in titles or descriptions.")
    p = SeoPackage(project_id=project_id, title=body.title.strip(), title_options=[body.title.strip()], description=body.description, tags=scripts.clean_tags(body.tags), source="manual")
    db.add(p)
    db.commit()
    return scripts.seo_dict(p)
