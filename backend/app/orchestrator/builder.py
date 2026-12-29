"""The automation builder: the owner's own workflows made of stages, agents, checks and approval points.

A template becomes a normal workflow, so pause, resume, retry, history and every protected gate work the same way.
"""
from __future__ import annotations
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy.orm import Session
from app.ai import gateway
from app.compliance import checks as compliance
from app.content import scripts
from app.core import app_settings
from app.core.audit import audit
from app.core.job_queue import PermanentError, check_cancelled, current_job, dispatch
from app.database.session import SessionLocal, get_db
from app.models.content import ScriptClaim, SeoPackage
from app.models.control import ContentOpportunity, WorkflowTemplate
from app.models.orchestration import WorkflowProject
from app.models.production import MediaAsset, ProductionProject
from app.orchestrator import agents, pipeline
from app.orchestrator.pipeline import Blocked, Ctx, Waiting, WorkflowConfig
from app.orchestrator.registry import AGENT_BY_ID, STAGE_BY_ID, STAGES
from app.production import animation, service, services
from app.production.schemas import Timeline
from app.system import trash
from app.system.notify import notify

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/automation", tags=["automation"])

# What each built-in stage builds on. A workflow that breaks this order cannot be saved.
NEEDS = {"research": ["audience_definition"], "idea_generation": ["research"], "idea_selection": ["idea_generation"], "script_generation": ["idea_selection"], "fact_checking": ["script_generation"], "footage_research": ["script_generation"], "rights_verification": ["footage_research"],
         "production_planning": ["fact_checking", "rights_verification"], "voice_generation": ["production_planning"], "video_rendering": ["voice_generation"], "thumbnail_generation": ["video_rendering"], "seo_packaging": ["voice_generation"],
         "quality_control": ["fact_checking", "video_rendering", "thumbnail_generation", "seo_packaging"], "human_approval": ["quality_control"], "youtube_publishing": ["rights_verification", "human_approval"], "analytics": ["youtube_publishing"], "learning": ["analytics"],
         "visuals": ["production_planning"], "compliance": ["video_rendering", "seo_packaging"]}
FROM_PROJECT = {"audience_definition", "topic_discovery", "research", "idea_generation", "idea_selection", "script_generation"}
PROTECTED = {"rights_verification", "fact_checking", "video_rendering", "quality_control", "human_approval", "youtube_publishing", "compliance"}
KINDS = {"stage": "Built-in stage", "agent": "Agent", "visuals": "Make visuals", "compliance": "Monetization check", "approval": "Your approval", "notify": "Notification"}


class Condition(BaseModel):
    """The step runs only when this is true at that moment; otherwise it is skipped and the reason is logged."""
    fact: Literal["scenes", "title_cards", "video_seconds", "open_claims", "words"]
    op: Literal["at_least", "at_most", "is"]
    value: float


class Step(BaseModel):
    id: str = Field(default="", max_length=60)
    kind: Literal["stage", "agent", "visuals", "compliance", "approval", "notify"]
    stage: str = Field(default="", max_length=60)
    agent_id: str = Field(default="", max_length=60)
    name: str = Field(default="", max_length=160)
    input: dict = Field(default_factory=dict)  # agents only; {project_id} and other names are filled in from the workflow
    message: str = Field(default="", max_length=1000)
    mode: Literal["animation", "images"] = "animation"
    provider_id: int | None = None
    style: str = Field(default="", max_length=500)
    retries: int = Field(default=0, ge=0, le=5)
    condition: Condition | None = None

    @property
    def key(self) -> str:
        return self.stage if self.kind == "stage" else self.kind


class Trigger(BaseModel):
    kind: Literal["manual", "interval", "weekly"] = "manual"
    every_hours: int = Field(default=168, ge=6, le=8760)
    weekdays: list[int] = Field(default_factory=list, max_length=7)  # 0 is Monday
    time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    topic_from: Literal["fixed", "saved_opportunities"] = "fixed"


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    steps: list[Step] = Field(min_length=1, max_length=60)
    config: dict = Field(default_factory=dict)
    trigger: Trigger = Trigger()
    enabled: bool = True
    starts_from: Literal["topic", "project"] = "topic"

    @model_validator(mode="after")
    def _check(self):
        self.starts_from = self.config.get("starts_from", self.starts_from)
        self.config = {**WorkflowConfig.model_validate({k: v for k, v in self.config.items() if k != "starts_from"}).model_dump(), "starts_from": self.starts_from}
        done, seen = set(FROM_PROJECT) if self.starts_from == "project" else set(), set()
        for n, s in enumerate(self.steps, 1):
            label = f"Step {n}"
            if s.kind == "stage":
                if s.stage not in STAGE_BY_ID:
                    raise ValueError(f"{label} names an unknown stage.")
                if s.stage in seen:
                    raise ValueError(f"{label}: “{STAGE_BY_ID[s.stage]['name']}” is already in this workflow.")
                s.id, s.name, s.agent_id = s.stage, s.name or STAGE_BY_ID[s.stage]["name"], STAGE_BY_ID[s.stage]["agent_id"]
            else:
                s.id = s.id if s.id and s.id not in STAGE_BY_ID and s.id not in seen else f"{s.kind}-{uuid.uuid4().hex[:6]}"
                if s.kind == "agent" and s.agent_id not in agents.IMPLEMENTATIONS:
                    raise ValueError(f"{label}: choose an agent.")
                s.name = s.name or (AGENT_BY_ID[s.agent_id]["name"] if s.kind == "agent" else KINDS[s.kind])
            seen.add(s.id)
            if missing := [x for x in NEEDS.get(s.key, []) if x not in done]:
                raise ValueError(f"{label} (“{s.name}”) needs “{STAGE_BY_ID[missing[0]]['name']}” before it.")
            if s.kind == "visuals" and "video_rendering" in seen:
                raise ValueError(f"{label}: visuals must be made before the video is rendered.")
            if s.kind == "visuals" and s.mode == "images" and not s.provider_id:
                raise ValueError(f"{label}: choose an image service, or use animations.")
            if s.condition and s.key in PROTECTED:
                raise ValueError(f"{label}: “{s.name}” protects your channel, so it cannot be made conditional.")
            done.add(s.key)
        if self.trigger.kind == "weekly" and (not self.trigger.weekdays or any(d not in range(7) for d in self.trigger.weekdays)):
            raise ValueError("Choose at least one weekday.")
        if self.trigger.kind != "manual" and self.starts_from == "project":
            raise ValueError("A workflow that starts from an existing project can only be started by hand.")
        return self


def stage_rows(steps: list[Step]) -> list[dict]:
    blank = {"status": "not_started", "artifact_ref": "", "notes": "", "approved_by": "", "approved_at": ""}
    return [{"id": s.id, "name": s.name, "agent_id": s.agent_id or "orchestrator", "kind": s.kind, "step": s.model_dump(), **blank} for s in steps]


# ---------- running the extra steps ----------
def facts(c: Ctx) -> dict[str, float]:
    project = c.db.get(ProductionProject, c.data.get("project_id") or 0)
    if not project:
        return {}
    from app.orchestrator.specialists import card_scenes
    t, version = Timeline.model_validate(project.timeline_json or {}), scripts.latest(c.db, project.id)
    out = {"scenes": len(t.scenes), "title_cards": len(card_scenes(c.db, t)), "video_seconds": sum(s.duration for s in t.scenes), "words": scripts.words(project.script)}
    if version and c.db.query(ScriptClaim).filter_by(script_version_id=version.id).count():
        out["open_claims"] = len(scripts.unresolved_claims(c.db, version.id))
    return out


def unmet(c: Ctx, step: dict) -> str:
    """Why a conditional step does not run, or an empty string."""
    if not (cond := step.get("condition")):
        return ""
    value = facts(c).get(cond["fact"])
    name = cond["fact"].replace("_", " ")
    if value is None:
        raise Blocked(f"The condition needs “{name}”, which is not known yet. Move this step later or change its condition.")
    ok = {"at_least": value >= cond["value"], "at_most": value <= cond["value"], "is": value == cond["value"]}[cond["op"]]
    return "" if ok else f"Skipped: {name} is {value:g}, and the step runs only when it {'is' if cond['op'] == 'is' else 'is ' + cond['op'].replace('_', ' ')} {cond['value']:g}."


def _fill(value, data: dict):
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        name = value[1:-1]
        if data.get(name) in (None, ""):
            raise Blocked(f"This step needs “{name.replace('_', ' ')}”, which earlier steps have not produced.")
        return data[name]
    return [_fill(v, data) for v in value] if isinstance(value, list) else {k: _fill(v, data) for k, v in value.items()} if isinstance(value, dict) else value


def run_agent(c: Ctx, step: dict):
    data = {**c.data, "niche": c.row.niche, "topic": c.config.topic or c.row.title, "title": c.row.title}
    fields = agents.IMPLEMENTATIONS[step["agent_id"]][0].model_fields
    given = _fill(step["input"], data)
    for name in ("project_id", "niche", "report_id", "upload_id"):  # filled in without being asked for
        if name in fields and name not in given and data.get(name):
            given[name] = data[name]
    try:
        out = c.agent(step["agent_id"], **given)
    except ValidationError as exc:
        raise Blocked("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:4]))
    c.put(results={**c.data.get("results", {}), step["id"]: {k: v for k, v in out.items() if k != "scenes"}})
    run = c.db.query(agents.AgentRun).filter_by(workflow_id=c.row.id, agent_id=step["agent_id"]).order_by(agents.AgentRun.id.desc()).first()
    return str(run.id), f"Finished. The result is agent run {run.id}."


def make_visuals(c: Ctx, step: dict):
    """Give scenes that only have a title card an animation or a generated picture. Generated pictures need approval."""
    from app.models.control import Animation
    from app.orchestrator.specialists import card_scenes
    from app.production import pictures
    project = c.project()
    t = Timeline.model_validate(project.timeline_json or {})
    todo = card_scenes(c.db, t)
    made: dict[str, int] = dict(c.data.get("visuals") or {})
    if not todo and not made:
        return "", "Every scene already has footage."
    prompts = {}
    if step["mode"] == "images" and any(str(n) not in made for n in todo):
        services.get(c.db, step["provider_id"], "image")
        prompts = {p["scene_index"]: p for p in c.agent("visual_artist", project_id=project.id, style=step["style"])["prompts"]}
    for k, n in enumerate(todo, 1):
        check_cancelled()
        if ctx := current_job():
            ctx.progress(round(k / len(todo) * 95), f"Making visual {k} of {len(todo)}")
        if made.get(str(n)) and c.db.get(MediaAsset, made[str(n)]):
            continue
        scene = t.scenes[n]
        if step["mode"] == "images":
            p = prompts.get(n)
            if not p:
                continue
            aspect = {"landscape": "16:9", "vertical": "9:16", "square": "1:1"}[project.format]
            made[str(n)] = pictures.generate_job({"request": {"provider_id": step["provider_id"], "prompt": p["prompt"], "negative": p["negative"], "aspect": aspect, "realistic": p["realistic"], "project_id": project.id}})["asset_ids"][0]
        else:
            out = c.agent("animator", instruction=f"{scene.title}. {scene.visual} {step['style']}"[:2000], project_id=project.id, scene_index=n, seconds=min(60, max(2, scene.duration)))
            c.db.expire_all()
            c.db.get(Animation, out["animation_id"]).status = "queued"
            c.db.commit()
            made[str(n)] = animation.job({"animation_id": out["animation_id"]})["asset_id"]
        c.put(visuals=made)
    project = c.project()
    fresh = Timeline.model_validate(project.timeline_json or {})
    for n, asset_id in made.items():
        if int(n) < len(fresh.scenes):
            fresh.scenes[int(n)].asset_id = asset_id
    project.timeline_json = fresh.model_dump()
    c.db.commit()
    if step["mode"] == "images":
        raise Waiting(f"{len(made)} pictures were generated and placed. Look at each one and check the service's licence terms. Approving records your permission to use them.", str(project.id))
    return str(project.id), f"{len(made)} animations were made and placed."


def approve_visuals(db: Session, row: WorkflowProject, actor: str) -> None:
    for asset_id in (row.context_json.get("visuals") or {}).values():
        a = db.get(MediaAsset, asset_id)
        if a and not a.approved:
            a.rights_status, a.approved = "permission_granted", True
            a.rights_basis += f" Approved by {actor} on {datetime.now(timezone.utc):%Y-%m-%d}."
    db.commit()


def check_monetization(c: Ctx, step: dict):
    project, render = c.project(), pipeline._render(c)
    seo = c.db.get(SeoPackage, c.need("seo_id", "Create the SEO package first."))
    c.agent("compliance_officer", project_id=project.id)
    c.db.expire_all()
    thumb = c.db.get(MediaAsset, c.data.get("thumbnail_id") or 0)
    found = compliance.assess(compliance.Subject(c.db, seo.title, seo.description, seo.tags, render.output_path, thumb.path if thumb else "", project_id=project.id))
    c.put(compliance=found)
    # The disclosure question can only be answered on the upload itself, where it still blocks until it is.
    if blocked := [x for x in found if x["status"] == "blocked" and x["id"] != "disclosure"]:
        raise Blocked("The monetization check blocks this video. " + " ".join(f"{x['name']}: {x['summary']}" for x in blocked))
    open_ = [x["name"] for x in found if x["status"] != "pass"]
    if open_:
        raise Waiting(f"Read these items before you continue: {', '.join(open_)}. You will confirm each one again when you approve the upload.", str(render.id))
    return str(render.id), "All seven automatic checks passed. Your approval is the eighth."


def ask_owner(c: Ctx, step: dict):
    raise Waiting(step["message"] or "Look at the results so far, then approve to continue.")


def tell_owner(c: Ctx, step: dict):
    notify("action", step["name"], step["message"] or f"“{c.row.title}” reached this step.", "Workflows", f"workflow-{c.row.id}-{step['id']}")
    return "", "Notification sent."


EXTRA = {"agent": run_agent, "visuals": make_visuals, "compliance": check_monetization, "approval": ask_owner, "notify": tell_owner}


# ---------- templates ----------
def _steps(*names) -> list[dict]:
    return [{"kind": "stage", "stage": n} if isinstance(n, str) else n for n in names]


ALL = [s[0] for s in STAGES]
STARTERS = [
    {"key": "full", "name": "Topic to published video", "description": "All 20 stages, with animated visuals for scenes without footage, and a monetization check before your release decision.", "steps": _steps(*ALL[:11], {"kind": "visuals", "mode": "animation"}, *ALL[11:16], {"kind": "compliance"}, *ALL[16:])},
    {"key": "produce", "name": "Finish an existing script", "description": "Starts from a project that already has a script: checks facts, finds footage, records, renders and packages it.", "starts_from": "project", "steps": _steps(*ALL[7:11], {"kind": "visuals", "mode": "animation"}, *ALL[11:16], {"kind": "compliance"}, "human_approval")},
    {"key": "ideas", "name": "Weekly opportunity research", "description": "Collects evidence for new topics every Monday and tells you when they are ready. Makes no video.", "steps": [{"kind": "agent", "agent_id": "content_strategist", "input": {"task": "opportunities", "count": 5}, "retries": 2}, {"kind": "notify", "name": "New content opportunities", "message": "New topics with evidence are waiting under Opportunities."}], "trigger": {"kind": "weekly", "weekdays": [0], "time": "09:00"}},
]


def view(db: Session, t: WorkflowTemplate) -> dict:
    runs = [w for w in db.query(WorkflowProject).order_by(WorkflowProject.id.desc()).limit(300) if (w.context_json or {}).get("template_id") == t.id]
    due = next_start(t)
    return {"id": t.id, "name": t.name, "description": t.description, "steps": t.steps_json, "config": t.config_json, "trigger": t.trigger_json, "enabled": t.enabled, "starts_from": (t.config_json or {}).get("starts_from", "topic"), "last_started_at": t.last_started_at.isoformat() if t.last_started_at else None, "next_start": due.isoformat() if due else None,
            "runs": [{"id": w.id, "title": w.title, "status": w.status, "run_state": w.run_state, "created_at": w.created_at.isoformat()} for w in runs[:20]]}


def next_start(t: WorkflowTemplate) -> datetime | None:
    """In the computer's local time, because that is the time the owner typed."""
    trigger = Trigger.model_validate(t.trigger_json or {})
    if trigger.kind == "manual" or not t.enabled:
        return None
    zone = lambda d: (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone()
    base = zone(t.last_started_at or t.created_at)
    if trigger.kind == "interval":
        return base + timedelta(hours=trigger.every_hours) if t.last_started_at else base
    hour, minute = map(int, trigger.time.split(":"))
    for n in range(8):
        day = (base + timedelta(days=n)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if day.weekday() in trigger.weekdays and day > base:
            return day
    return None


def _get(db: Session, template_id: int) -> WorkflowTemplate:
    row = db.get(WorkflowTemplate, template_id)
    if not row:
        raise HTTPException(404, "Workflow template not found.")
    return row


def _save(row: WorkflowTemplate, body: TemplateIn) -> None:
    row.name, row.description, row.steps_json, row.config_json, row.trigger_json, row.enabled = body.name, body.description, [s.model_dump() for s in body.steps], body.config, body.trigger.model_dump(), body.enabled


@router.get("/options")
def options():
    return {"kinds": KINDS, "stages": [{**STAGE_BY_ID[s], "needs": NEEDS.get(s, [])} for s in ALL], "protected": sorted(PROTECTED), "agents": [{"id": a, "name": AGENT_BY_ID[a]["name"], "schema": agents.IMPLEMENTATIONS[a][0].model_json_schema()} for a in agents.IMPLEMENTATIONS], "facts": Condition.model_fields["fact"].annotation.__args__,
            "starters": [{**s, "steps": [x.model_dump() for x in TemplateIn.model_validate({**s}).steps]} for s in STARTERS], "scheduling_on": app_settings.read("automation").run_templates}


@router.get("/templates")
def list_templates(db: Session = Depends(get_db)):
    return [view(db, t) for t in db.query(WorkflowTemplate).order_by(WorkflowTemplate.id)]


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, db: Session = Depends(get_db)):
    row = WorkflowTemplate(name=body.name)
    _save(row, body)
    db.add(row)
    db.commit()
    return view(db, row)


@router.put("/templates/{template_id}")
def update_template(template_id: int, body: TemplateIn, db: Session = Depends(get_db)):
    """Running workflows keep the steps they started with."""
    row = _get(db, template_id)
    _save(row, body)
    db.commit()
    return view(db, row)


@router.post("/templates/{template_id}/duplicate", status_code=201)
def duplicate_template(template_id: int, db: Session = Depends(get_db)):
    old = _get(db, template_id)
    row = WorkflowTemplate(name=f"{old.name[:190]} (copy)", description=old.description, steps_json=old.steps_json, config_json=old.config_json, trigger_json=old.trigger_json, enabled=False)
    db.add(row)
    db.commit()
    return view(db, row)


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, db: Session = Depends(get_db)):
    row = _get(db, template_id)
    return {"deleted": True, "id": template_id, "trash_id": trash.put(db, "workflow template", row.name, [row]).id, "note": "Workflows it started are kept."}


class StartIn(BaseModel):
    topic: str = Field(default="", max_length=300)
    niche: str = Field(default="", max_length=200)
    project_id: int | None = None


def begin(db: Session, t: WorkflowTemplate, body: StartIn, by: str = "owner"):
    """Create a workflow from a template and queue it."""
    from app.orchestrator.routes import saved_niche
    clean = TemplateIn.model_validate({"name": t.name, "steps": t.steps_json, "config": t.config_json, "trigger": t.trigger_json})
    context: dict = {"template_id": t.id}
    topic = body.topic or clean.config.get("topic") or ""
    if clean.starts_from == "project":
        project, version = db.get(ProductionProject, body.project_id or 0), scripts.latest(db, body.project_id or 0)
        if not project or not version:
            raise PermanentError("Choose a project that already has a saved script.")
        if other := service.busy_workflow(db, project.id):
            raise PermanentError(f"The workflow “{other}” is already working on this project.")
        context |= {"project_id": project.id, "idea": {"title": project.title, "angle": "", "hook": ""}, "report_id": version.report_id}
        if version.source not in ("manual", "restore") and (project.timeline_json or {}).get("script_approved"):
            context["approved_version_id"] = version.id
        topic = topic or project.title
    elif any(s.kind == "stage" for s in clean.steps) and not topic:
        raise PermanentError("Enter a topic for this workflow.")
    niche = body.niche or saved_niche(db)
    if not niche:
        raise PermanentError("Describe your channel under Settings first, or enter a niche.")
    config = {k: v for k, v in clean.config.items() if k != "starts_from"} | {"topic": topic}
    row = WorkflowProject(title=(topic or f"{t.name} {datetime.now():%Y-%m-%d}")[:240], niche=niche, status="active", stages_json=stage_rows(clean.steps), config_json=config, context_json=context)
    t.last_started_at = datetime.now(timezone.utc)
    db.add(row)
    db.commit()
    audit("template.started", f"template:{t.id}", f"workflow {row.id}", by)
    return row, pipeline.start(db, row)


@router.post("/templates/{template_id}/start", status_code=201)
def start_template(template_id: int, body: StartIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    row, job = begin(db, _get(db, template_id), body)
    dispatch(background, job)
    return {"workflow_id": row.id, "job_id": job.id}


def auto_start() -> list[int]:
    """Start templates whose time has come, within the owner's limits."""
    auto, started = app_settings.read("automation"), []
    if not auto.run_templates:
        return started
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        for t in db.query(WorkflowTemplate).filter_by(enabled=True).all():
            due = next_start(t)
            if not due or due > now:
                continue
            mine = [w for w in db.query(WorkflowProject).filter(WorkflowProject.status != "completed") if (w.context_json or {}).get("template_id") == t.id and w.run_state != "cancelled"]
            trigger, chosen, reason = Trigger.model_validate(t.trigger_json), None, ""
            if not gateway.status()["configured"]:
                reason = "No AI model is set up."
            elif len(mine) >= auto.max_open_workflows:
                reason = f"{len(mine)} of its workflows are still open."
            elif trigger.topic_from == "saved_opportunities" and not (chosen := db.query(ContentOpportunity).filter_by(status="saved").order_by(ContentOpportunity.id).first()):
                reason = "There is no saved opportunity left to use."
            try:
                if reason:
                    raise PermanentError(reason)
                row, _ = begin(db, t, StartIn(topic=chosen.topic if chosen else ""), "automation")
                if chosen:
                    chosen.status = "planned"
                    db.commit()
                started.append(row.id)
            except (PermanentError, ValidationError) as exc:
                db.rollback()
                logger.warning("Template %s was not started: %s", t.id, exc)
                notify("action", f"“{t.name}” did not start", str(exc), "Automation", f"template-{t.id}")
    return started
