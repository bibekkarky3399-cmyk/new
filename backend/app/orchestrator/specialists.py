"""Ten more agents, working by the same rules as agents.py: typed answers, code checks, and nothing invented."""
from __future__ import annotations
import json
import re
from typing import Literal
from pydantic import BaseModel, Field
from app.compliance import checks as compliance
from app.content import scripts
from app.core import app_settings
from app.core.job_queue import PermanentError, RetryableError, job_log
from app.intelligence import engine as intel
from app.models.analytics import VideoPerformance
from app.models.control import Animation, ContentOpportunity, ThumbnailDesign, VoiceTrack
from app.models.production import MediaAsset, RenderJob
from app.models.publishing import UploadRequest
from app.orchestrator.agents import Run, TopicGuesses, _niche, _project, _version, _viewers, quote_found, ungrounded_numbers
from app.production import engine, images, voice
from app.production.schemas import Overlay, Timeline

Line = Field(max_length=500)
Level = Literal["low", "medium", "high"]


# ---------- Content Strategist ----------
class StrategistIn(BaseModel):
    task: Literal["opportunities", "strategy"] = "opportunities"
    niche: str = Field(default="", max_length=200, description="Leave empty to use the saved channel profile")
    focus: str = Field(default="", max_length=500, description="A subject, audience or goal to concentrate on")
    count: int = Field(default=5, ge=1, le=8)


class Opportunity(BaseModel):
    topic: str = Field(min_length=4, max_length=300)
    target_audience: str = Line
    search_intent: Literal["learn", "how_to", "compare", "entertainment", "news", "unknown"]
    kind: Literal["evergreen", "trending", "seasonal"]
    pillar: str = Field(max_length=160)
    format: Literal["long_form", "shorts", "both"]
    gap: str = Field(max_length=700, description="What existing videos or articles in the evidence leave out")
    appeal: str = Field(max_length=700, description="Why viewers would care. An estimate, not a measurement")
    reason: str = Field(max_length=700, description="Why this channel should make it")
    production_complexity: Level
    copyright_risk: str = Line
    misinformation_risk: str = Line
    confidence: Level
    next_action: str = Line
    evidence_ids: list[int]


class OpportunityOut(BaseModel):
    opportunities: list[Opportunity] = Field(min_length=1, max_length=8)


class PillarOut(BaseModel):
    name: str = Field(max_length=160)
    purpose: str = Field(max_length=600)
    audience_problem: str = Field(max_length=600)
    share: int = Field(ge=5, le=100, description="Percent of all videos")


class SeriesOut(BaseModel):
    name: str = Field(max_length=200)
    pillar: str = Field(max_length=160)
    promise: str = Field(max_length=600)
    episodes: list[str] = Field(min_length=2, max_length=10)


class StrategyPlanOut(BaseModel):
    positioning: str = Field(max_length=1200)
    pillars: list[PillarOut] = Field(min_length=2, max_length=5)
    series: list[SeriesOut] = Field(max_length=5)
    long_form: str = Field(max_length=1200)
    shorts: str = Field(max_length=1200)
    evergreen: str = Field(max_length=1200)
    trending: str = Field(max_length=1200)
    retention: str = Field(max_length=1200)
    videos_per_month: int = Field(ge=1, le=30)
    frequency_reason: str = Field(max_length=800)


def strategist(run: Run, i: StrategistIn) -> dict:
    db, own = run.db, app_settings.read("strategy")
    niche = run.tools.use("niche_profile_read", _niche, db, i.niche)
    if not niche.get("name"):
        raise PermanentError("Describe your channel under Settings first, or enter a niche.")
    if i.task == "strategy":
        videos = [{"title": v.title, "views": v.views, "average_view_seconds": round(v.average_view_duration)} for v in db.query(VideoPerformance).order_by(VideoPerformance.views.desc()).limit(15)]
        saved = [{"topic": o.topic, "pillar": o.pillar, "kind": o.kind} for o in db.query(ContentOpportunity).filter(ContentOpportunity.status.in_(("saved", "planned"))).limit(20)]
        material = {"channel": niche, "focus": i.focus, "goals": own.goals, "hours_available_per_week": own.hours_per_week or "unknown", "saved_opportunities": saved, "measured_videos": videos, "monetization_goal": "Meet the YouTube Partner Program requirements with original videos."}

        def check(o: StrategyPlanOut) -> list[str]:
            total, names = sum(p.share for p in o.pillars), {p.name for p in o.pillars}
            problems = [f"The pillar shares add up to {total}. They must add up to 100."] if total != 100 else []
            return problems + [f"The series “{s.name}” names a pillar that is not in the list." for s in o.series if s.pillar not in names]

        out = run.ask("content_strategy", "Write a content strategy. Every pillar and series must answer a real problem or curiosity of this audience. Prefer fewer, better videos: recommend a frequency one person can sustain with the hours available, and never more uploads for their own sake. Do not promise results.", material, StrategyPlanOut, "heavy", 4000, check)
        return {**out.model_dump(), "based_on": {"measured_videos": len(videos), "saved_opportunities": len(saved)}, "note": "A proposal. It takes effect only when you save it."}
    known = [o.topic for o in db.query(ContentOpportunity).order_by(ContentOpportunity.id.desc()).limit(60)]
    guesses = run.ask("trend_topics", f"Propose {i.count} specific video topics for this channel that are not in the known list. Pair each with the closest English Wikipedia article title.", {"channel": {k: v for k, v in niche.items() if v}, "focus": i.focus, "pillars": [p.name for p in own.pillars], "known_topics": known}, TopicGuesses, "light", 1200).topics[: i.count]
    evidence: list[dict] = []

    def add(topic: str, kind: str, source: str, data, url: str = "", date: str = "") -> None:
        evidence.append({"evidence_id": len(evidence) + 1, "topic": topic, "kind": kind, "source": source, "url": url, "date": date, "data": data})

    for g in guesses:
        try:
            views = run.tools.use("wikipedia_pageviews", intel.pageviews, g.wikipedia_title)
            if len(views["months"]) >= 3:
                add(g.topic, "wikipedia_readers_per_month", f"Wikipedia: {g.wikipedia_title}", views["months"][-12:], f"https://en.wikipedia.org/wiki/{g.wikipedia_title.replace(' ', '_')}", views["months"][-1]["month"])
        except (PermanentError, RetryableError, ValueError) as exc:
            job_log(f"No pageviews for {g.wikipedia_title}: {exc}", "warning")
        for v in run.tools.use("competitor_search", intel.youtube_competitor_search, g.topic, 6)["items"]:
            add(g.topic, "competing_video", v["channel"], {"title": v["title"], "views": v["view_count"]}, v.get("url", ""), (v["published_at"] or "")[:10])
        for query, kind in ((g.topic, "article"), (f"{g.topic} forum question", "audience_discussion")):
            for x in run.tools.use("web_search", intel.search_web_sources, query, 4)["items"][:3]:
                add(g.topic, kind, x["title"], x.get("description") or x["title"], x["url"], x.get("published_at", "") or "")
    if not evidence:
        raise PermanentError("No evidence could be collected for any topic. Check the internet connection and try again.")
    ids, text = {e["evidence_id"] for e in evidence}, json.dumps(evidence, ensure_ascii=False)

    def check(o: OpportunityOut) -> list[str]:
        problems = []
        for x in o.opportunities:
            if bad := set(x.evidence_ids) - ids:
                problems.append(f"“{x.topic}” cites evidence that does not exist: {sorted(bad)[:5]}.")
            if x.confidence == "high" and len(set(x.evidence_ids)) < 3:
                problems.append(f"“{x.topic}” has fewer than three pieces of evidence, so its confidence cannot be high.")
        if bad := ungrounded_numbers(" ".join(f"{x.gap} {x.appeal} {x.reason}" for x in o.opportunities), text + i.focus):
            problems.append(f"These numbers are not in the evidence: {bad[:6]}. Quote figures exactly or leave them out.")
        return problems

    room = run.room("standard", 4000)
    out = run.ask("content_opportunities", "Judge each topic as a video opportunity for this channel. Cite evidence_ids. Wikipedia readers show curiosity, not YouTube searches; never state a search volume or competition score. A gap must follow from what the cited items cover.", {"channel": _viewers(db, niche["name"]), "pillars": [p.name for p in own.pillars], "topics": [g.topic for g in guesses], "evidence": evidence if len(text) < room else [{**e, "data": str(e["data"])[:160]} for e in evidence][: room // 260]}, OpportunityOut, "standard", 4000, check)
    made = []
    for x in out.opportunities:
        cited = [e for e in evidence if e["evidence_id"] in x.evidence_ids]
        row = ContentOpportunity(topic=x.topic, pillar=x.pillar, kind=x.kind, confidence=x.confidence, data_json={"verified": cited, "estimates": x.model_dump(exclude={"evidence_ids", "topic", "pillar", "kind", "confidence"}), "competitors": [e for e in cited if e["kind"] == "competing_video"]})
        db.add(row)
        db.flush()
        made.append(row.id)
    db.commit()
    return {"opportunity_ids": made, "topics": [x.topic for x in out.opportunities], "evidence_items": len(evidence)}


# ---------- SEO ----------
class SeoIn(BaseModel):
    project_id: int
    language: str = Field(default="English", max_length=60)


class TitleConcept(BaseModel):
    title: str = Field(min_length=5, max_length=100)
    thumbnail_text: str = Field(min_length=2, max_length=36)
    promise: str = Field(max_length=400, description="What the viewer is promised, and where the script delivers it")


class SeoReview(BaseModel):
    search_intent: Literal["learn", "how_to", "compare", "entertainment", "news", "unknown"]
    viewer_expectation: str = Field(max_length=600)
    title_concepts: list[TitleConcept] = Field(min_length=3, max_length=5)
    search_phrases: list[str] = Field(min_length=3, max_length=15)
    improvements: list[str] = Field(max_length=8)


def seo(run: Run, i: SeoIn) -> dict:
    project = _project(run.db, i.project_id)
    if not (text := project.script.strip()):
        raise PermanentError("Write the script first.")
    package = run.tools.use("seo_package_read", lambda: next((scripts.seo_dict(p) for p in _packages(run, project.id)), None))
    rivals = run.tools.use("competitor_search", intel.youtube_competitor_search, project.title, 8)["items"]

    def check(o: SeoReview) -> list[str]:
        words = " ".join(f"{c.title} {c.thumbnail_text} {c.promise}" for c in o.title_concepts)
        problems = [f"These figures are not in the script: {bad[:5]}."] if (bad := ungrounded_numbers(words, text + project.title)) else []
        return problems + ([f"“{hit.group(0)}” is clickbait. Describe what the video really shows."] if (hit := re.search(compliance.CLICKBAIT, words)) else [])

    out = run.ask("seo_review", f"Propose title and thumbnail pairs in {i.language} that describe the video truthfully, and name the phrases a viewer would really type. Do not predict rankings or clicks.", {"title": project.title, "script": text[: run.room("standard", 2500)], "current_metadata": package, "competing_videos": [{k: v[k] for k in ("title", "channel", "view_count")} for v in rivals]}, SeoReview, "standard", 2500, check)
    return {**out.model_dump(), "competing_videos_read": len(rivals), "note": "Suggestions based on your script. YouTube does not publish ranking scores, so none is shown."}


def _packages(run: Run, project_id: int):
    from app.models.content import SeoPackage
    return run.db.query(SeoPackage).filter_by(project_id=project_id).order_by(SeoPackage.id.desc()).limit(1)


# ---------- Voice ----------
class VoiceIn(BaseModel):
    track_id: int
    apply: bool = Field(default=False, description="Add the pronunciations to the dictionary and the pauses to the track")


class Say(BaseModel):
    written: str = Field(min_length=1, max_length=120)
    spoken: str = Field(min_length=1, max_length=200, description="The word respelled so that a voice reads it correctly")


class Breath(BaseModel):
    line: int = Field(ge=1)
    pause_after: float = Field(ge=0, le=3)
    delivery: str = Field(max_length=200, description="How to say it, in a few words")


class VoiceOut(BaseModel):
    pronunciations: list[Say] = Field(max_length=20)
    pauses: list[Breath] = Field(max_length=40)
    advice: str = Field(max_length=800)


def voice_director(run: Run, i: VoiceIn) -> dict:
    track = run.tools.use("voice_track_read", run.db.get, VoiceTrack, i.track_id)
    if not track:
        raise PermanentError("Voice track not found.")
    lines = track.lines_json
    text = " ".join(x["text"] for x in lines)

    def check(o: VoiceOut) -> list[str]:
        gone = [p.written for p in o.pronunciations if not re.search(rf"(?<!\w){re.escape(p.written)}(?!\w)", text)]
        far = [b.line for b in o.pauses if b.line > len(lines)]
        return ([f"These words are not in the text: {gone[:5]}."] if gone else []) + ([f"There are only {len(lines)} lines."] if far else [])

    out = run.ask("voice_direction", "Prepare this narration for a synthetic voice. Respell only names, abbreviations and foreign words that a voice is likely to misread. Suggest longer pauses only where the meaning needs one.", {"lines": [{"line": n, "text": x["text"], "pause_after": x["gap"]} for n, x in enumerate(lines, 1)]}, VoiceOut, "light", 2000, check)
    if i.apply:
        own = app_settings.read("voice")
        have = {p.written for p in own.dictionary}
        app_settings.write("voice", {**own.model_dump(), "dictionary": [*own.model_dump()["dictionary"], *(p.model_dump() for p in out.pronunciations if p.written not in have)]})
        changed = [dict(x) for x in lines]
        for b in out.pauses:
            changed[b.line - 1]["gap"], changed[b.line - 1]["style"] = b.pause_after, b.delivery
        track.lines_json = changed
        run.db.commit()
    return {**out.model_dump(), "applied": i.apply}


# ---------- Visuals ----------
class VisualIn(BaseModel):
    project_id: int
    scene_index: int | None = Field(default=None, ge=0, description="Leave empty for every scene that has no picture of its own")
    style: str = Field(default="", max_length=500, description="For example: flat vector illustration in two colours")


class ScenePrompt(BaseModel):
    scene_index: int = Field(ge=0)
    prompt: str = Field(min_length=20, max_length=1500)
    negative: str = Field(max_length=500)
    realistic: bool = Field(description="True when the picture could be mistaken for a photograph of a real person, place or event")


class VisualOut(BaseModel):
    prompts: list[ScenePrompt] = Field(min_length=1, max_length=60)


def card_scenes(db, t: Timeline) -> list[int]:
    """Scenes that show only a drawn title card."""
    return [n for n, s in enumerate(t.scenes) if not s.asset_id or ((a := db.get(MediaAsset, s.asset_id)) and a.name.startswith("Title card: "))]


def visual_artist(run: Run, i: VisualIn) -> dict:
    t = Timeline.model_validate(_project(run.db, i.project_id).timeline_json or {})
    wanted = [i.scene_index] if i.scene_index is not None else card_scenes(run.db, t)
    if not t.scenes or any(n >= len(t.scenes) for n in wanted):
        raise PermanentError("Build the timeline first, then choose one of its scenes.")
    if not wanted:
        raise PermanentError("Every scene already has a picture or clip.")
    scenes = run.tools.use("timeline_read", lambda: [{"scene_index": n, "title": t.scenes[n].title, "narration": t.scenes[n].narration[:600], "visual": t.scenes[n].visual} for n in wanted])
    out = run.ask("image_prompts", "Write one image-generation prompt for each scene: subject, setting, composition, light and medium. Never ask for a real person's likeness, a brand, a living artist's style, or text in the picture. Do not show a historical event as if it were a genuine photograph; use illustration for those.", {"style": i.style or "clean editorial illustration", "scenes": scenes}, VisualOut, "standard", 3000,
                  lambda o: [] if sorted(p.scene_index for p in o.prompts) == sorted(wanted) else [f"Return exactly one prompt for each scene_index in {wanted}."])
    return out.model_dump()


# ---------- Animation ----------
class AnimIn(BaseModel):
    instruction: str = Field(min_length=5, max_length=2000)
    project_id: int | None = None
    scene_index: int | None = Field(default=None, ge=0)
    format: Literal["landscape", "vertical", "square"] = "landscape"
    seconds: float = Field(default=6, ge=2, le=60)


class AnimItem(BaseModel):
    label: str = Field(max_length=60)
    detail: str = Field(default="", max_length=80)
    value: float | None = None


class AnimOut(BaseModel):
    layout: Literal["title", "chart", "counter", "timeline", "explainer"]
    heading: str = Field(max_length=100)
    text: str = Field(default="", max_length=160)
    number: float | None = None
    unit: str = Field(default="", max_length=20)
    items: list[AnimItem] = Field(max_length=6)


def animator(run: Run, i: AnimIn) -> dict:
    from app.production import animation
    narration, fmt = "", i.format
    if i.project_id:
        p = _project(run.db, i.project_id)
        fmt, scenes = p.format, (p.timeline_json or {}).get("scenes", [])
        narration = scenes[i.scene_index]["narration"] if i.scene_index is not None and i.scene_index < len(scenes) else p.script[:4000]
    known = f"{i.instruction} {narration}"

    def check(o: AnimOut) -> list[str]:
        problems = []
        shown = " ".join([o.heading, o.text, *(f"{x.label} {x.detail}" for x in o.items), *(f"{x.value:g}" for x in o.items if x.value is not None), f"{o.number:g}" if o.number is not None else ""])
        if bad := ungrounded_numbers(shown, known):
            problems.append(f"These figures are not in the material: {bad[:5]}. Use only given figures.")
        if o.layout == "chart" and (len(o.items) < 2 or any(x.value is None or x.value < 0 for x in o.items)):
            problems.append("A chart needs at least two items with a value of zero or more.")
        if o.layout == "timeline" and len(o.items) < 2:
            problems.append("A timeline needs at least two items.")
        if o.layout == "counter" and o.number is None:
            problems.append("A counter needs a number.")
        return problems

    out = run.ask("animation_plan", "Choose the layout that explains this best and fill it with short text. title: heading and text. chart: items with values. counter: one number with its unit, and the heading says what it counts. timeline: items in order, label is the date and detail the event. explainer: a character beside the heading.", {"instruction": i.instruction, "narration": narration}, AnimOut, "light", 1200, check)
    spec = animation.build(fmt, i.seconds, out.layout, out.heading, out.text, [x.model_dump() for x in out.items], out.number, out.unit)
    row = Animation(project_id=i.project_id, title=out.heading[:240] or "Animation", engine="2d", spec_json=spec)
    run.db.add(row)
    run.db.commit()
    run.tools.use("animation_studio", lambda: animation.still(run.db, row, i.seconds * 0.7))  # proves that the scene can be drawn
    return {"animation_id": row.id, "title": row.title, "layout": out.layout}


# ---------- Editing ----------
class EditIn(BaseModel):
    project_id: int
    apply: bool = Field(default=False, description="Write the suggestions into the timeline")


class SceneEdit(BaseModel):
    scene_index: int = Field(ge=0)
    motion: Literal["auto", "none", "zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down"]
    transition: Literal["cut", "fade", "fade_white"]
    overlay_text: str = Field(max_length=60, description="A short caption that adds a fact or name, or empty")
    reason: str = Line


class EditOut(BaseModel):
    edits: list[SceneEdit] = Field(min_length=1, max_length=200)
    pacing: str = Field(max_length=800)


def video_editor(run: Run, i: EditIn) -> dict:
    from app.production.service import busy_workflow
    p = _project(run.db, i.project_id)
    t = Timeline.model_validate(p.timeline_json or {})
    if not t.scenes:
        raise PermanentError("Build the timeline first.")
    scenes = run.tools.use("timeline_read", lambda: [{"scene_index": n, "title": s.title, "seconds": s.duration, "narration": s.narration[:400], "motion": s.motion, "transition": s.transition} for n, s in enumerate(t.scenes)])

    def check(o: EditOut) -> list[str]:
        problems = [] if len({e.scene_index for e in o.edits}) == len(o.edits) and all(e.scene_index < len(t.scenes) for e in o.edits) else ["Use each existing scene_index at most once."]
        return problems + ([f"These figures are not in the script: {bad[:5]}."] if (bad := ungrounded_numbers(" ".join(e.overlay_text for e in o.edits), p.script + " ".join(s.narration for s in t.scenes))) else [])

    out = run.ask("edit_suggestions", "Improve the edit: camera movement that serves the content, transitions, and a few on-screen captions at names, places or key facts. Most scenes need no caption.", {"title": p.title, "scenes": scenes}, EditOut, "light", 4000, check)
    if i.apply:
        if (title := busy_workflow(run.db, p.id)) and not run.workflow_id:
            raise PermanentError(f"The workflow “{title}” is working on this project. Pause it first.")
        run.tools.use("timeline_editor", _apply_edits, t, out)
        p.timeline_json = t.model_dump()
        run.db.commit()
    return {**out.model_dump(), "applied": i.apply}


def _apply_edits(t: Timeline, out: EditOut) -> int:
    for e in out.edits:
        s = t.scenes[e.scene_index]
        s.motion, s.transition = e.motion, e.transition
        s.overlays = [o for o in s.overlays if not o.id.startswith("agent-")]
        if e.overlay_text.strip():
            s.overlays.append(Overlay(id=f"agent-{e.scene_index}", text=e.overlay_text.strip(), start=min(0.5, s.duration / 4), duration=max(0.5, min(4, s.duration - 1)), y=0.16, size=0.05, background="#101828"))
    return len(out.edits)


# ---------- Thumbnails ----------
class ThumbIn(BaseModel):
    project_id: int


class ThumbIdea(BaseModel):
    headline: str = Field(min_length=2, max_length=36)
    scene_index: int = Field(ge=0)
    style: Literal["clean", "banner", "boxed"]
    reason: str = Line


class ThumbDesigns(BaseModel):
    designs: list[ThumbIdea] = Field(min_length=2, max_length=4)


def thumbnail_designer(run: Run, i: ThumbIn) -> dict:
    from app.production import pictures
    db, p = run.db, _project(run.db, i.project_id)
    t = Timeline.model_validate(p.timeline_json or {})
    if not t.scenes:
        raise PermanentError("Build the timeline first, so that a scene can supply the background.")
    out = run.ask("thumbnail_designs", "Propose different thumbnail ideas. Headlines: 2 to 5 words, truthful, not a copy of the title. scene_index is the scene whose picture fits.", {"title": p.title, "scenes": [{"scene_index": n, "title": s.title, "visual": s.visual} for n, s in enumerate(t.scenes)]}, ThumbDesigns, "light", 1200,
                  lambda o: ([f"scene_index must be below {len(t.scenes)}."] if any(d.scene_index >= len(t.scenes) for d in o.designs) else []) + ([f"These figures are not in the script: {bad}."] if (bad := ungrounded_numbers(" ".join(d.headline for d in o.designs), p.script + p.title)) else []))
    made = []
    for d in out.designs:
        asset = db.get(MediaAsset, t.scenes[d.scene_index].asset_id or 0)
        if asset and (asset.name.startswith("Title card: ") or engine.asset_problem(asset)):
            asset = None  # a card already carries text, and unapproved media must not spread
        if asset and asset.media_type == "video":
            frame = engine.THUMBNAILS / f"thumb_frame_{asset.id}_{len(made)}_{i.project_id}.png"
            images.frame_from_video(engine.storage_path(asset.path), (asset.duration or 2) / 2).save(frame)
            asset = voice.child(db, asset, frame, f"Frame of {asset.name}", {"frame_of": asset.id}, "image")
        design = pictures.starter(d.headline, asset.id if asset else None, d.style)
        row = ThumbnailDesign(project_id=p.id, title=d.headline, spec_json=design.model_dump())
        db.add(row)
        db.commit()
        row.analysis_json = run.tools.use("thumbnail_studio", pictures.analyse, db, design)
        db.commit()
        made.append({"design_id": row.id, "headline": d.headline, "reason": d.reason, "issues": row.analysis_json["issues"]})
    return {"designs": made, "note": "Compare them at phone size. Nobody can promise a click-through rate."}


# ---------- Monetization compliance ----------
class ComplianceIn(BaseModel):
    project_id: int


class Risk(BaseModel):
    category: Literal["Inappropriate language", "Violence", "Adult content", "Shocking content", "Harmful acts and unreliable claims", "Hateful or demeaning content", "Drugs", "Firearms and explosives", "Controversial or sensitive subjects", "Dishonest behaviour", "Tobacco", "Gambling", "Low originality", "Misleading title"]
    level: Level
    quote: str = Field(max_length=300, description="Exact words from the script or title")
    reason: str = Line
    correction: str = Line


class ComplianceOut(BaseModel):
    risks: list[Risk] = Field(max_length=15)
    original_contribution: str = Field(max_length=800, description="What this video adds beyond its sources, or that it adds little")
    disclosure_advice: str = Field(max_length=600)


def compliance_officer(run: Run, i: ComplianceIn) -> dict:
    p = _project(run.db, i.project_id)
    subject = run.tools.use("compliance_rules", compliance.Subject, run.db, p.title, "", [], project_id=p.id)
    text = subject.script
    if not text.strip():
        raise PermanentError("There is no script to review.")
    out = run.ask("compliance_review", "Review this video for advertiser-friendly and originality problems. Judge context: factual, educational treatment is usually acceptable, graphic or sensational treatment is not. Quote the exact words. Report nothing when nothing is wrong. You cannot decide monetization; YouTube does.", {"title": p.title, "script": text[: run.room("standard", 2500)], "uses_ai_pictures": any(a.ai_generated for a in subject.assets)}, ComplianceOut, "standard", 2500,
                  lambda o: [f"“{r.quote[:60]}” is not in the script or title. Quote exactly." for r in o.risks if r.quote.strip() and r.quote.lower() not in f"{p.title}\n{text}".lower() and not quote_found(r.quote, f"{p.title} {text}")][:3])
    return {**out.model_dump(), "script_hash": compliance.digest(text), "note": "This review is added to the pre-publication check of this exact script."}


# ---------- Publishing ----------
class PublishIn(BaseModel):
    upload_id: int


class PublishOut(BaseModel):
    pinned_comment: str = Field(max_length=600, description="A comment that asks viewers a genuine question about the subject")
    community_post: str = Field(max_length=600)
    playlist_name: str = Field(max_length=150)
    checklist: list[str] = Field(max_length=8)


def publisher(run: Run, i: PublishIn) -> dict:
    db = run.db
    row = run.tools.use("upload_read", db.get, UploadRequest, i.upload_id)
    if not row:
        raise PermanentError("Upload request not found.")
    report = run.tools.use("compliance_rules", compliance.run_for_upload, db, row)
    out = run.ask("release_notes", "Write the texts that go with this upload. Be honest and specific. No requests for fake engagement, no promises, no links.", {"title": row.title, "description": row.description[:3000]}, PublishOut, "light", 1200, lambda o: [f"These figures are not in the description: {bad[:4]}."] if (bad := ungrounded_numbers(f"{o.pinned_comment} {o.community_post}", row.title + row.description)) else [])
    return {**out.model_dump(), "compliance_status": report.status, "problem": compliance.problem(report), "note": "Nothing was sent. Approve and upload under Publishing, then post the texts yourself."}


# ---------- Quality ----------
class QualityIn(BaseModel):
    project_id: int


class Issue(BaseModel):
    scene_index: int | None = None
    severity: Level
    problem: str = Line
    fix: str = Line


class QualityOut(BaseModel):
    viewer_value: str = Field(max_length=700, description="What a viewer gains, or that they gain little")
    title_is_accurate: bool
    issues: list[Issue] = Field(max_length=15)
    strengths: list[str] = Field(max_length=6)


def quality_inspector(run: Run, i: QualityIn) -> dict:
    p, v = _project(run.db, i.project_id), _version(run.db, i.project_id)
    render = run.db.query(RenderJob).filter_by(project_id=p.id, status="completed").order_by(RenderJob.id.desc()).first()
    measured = run.tools.use("quality_checks", lambda: {"script": scripts.metrics(v.scenes_json), "render": {k: (render.validation_json or {}).get(k) for k in ("width", "height", "duration_seconds", "problems")} if render else "not rendered yet"})
    out = run.ask("quality_review", "Review this video as a demanding editor would before release: opening, clarity, repetition, missing explanation, abrupt changes, and whether the title is honest. This is judgement, not a prediction.", {"title": p.title, "measured": measured, "scenes": [{"scene_index": n, "title": s["title"], "narration": s["narration"]} for n, s in enumerate(v.scenes_json)]}, QualityOut, "standard", 2500,
                  lambda o: [f"scene_index must be below {len(v.scenes_json)}."] if any((x.scene_index or 0) >= len(v.scenes_json) for x in o.issues) else [])
    return {**out.model_dump(), "measured": measured}


def _entry(aid, name, department, stage, responsibility, inputs, outputs, tools, memory=()):
    return {"id": aid, "name": name, "department": department, "stage": stage, "responsibility": responsibility, "inputs": inputs, "outputs": outputs, "tools": tools, "memory": list(memory)}


SPECIALISTS = [
    _entry("content_strategist", "Content Strategist", "Research", "", "Find content opportunities with evidence and shape them into a sustainable strategy.", ["niche", "focus"], ["opportunities", "strategy"], ["niche_profile_read", "wikipedia_pageviews", "competitor_search", "web_search"], ["strategy_memory", "channel_goals"]),
    _entry("seo_specialist", "SEO Specialist", "Content", "seo_packaging", "Match titles, thumbnails and search phrases to what the video really delivers.", ["project_id"], ["title_concepts", "search_phrases"], ["seo_package_read", "competitor_search"], ["approved_style_guide"]),
    _entry("voice_director", "Voice Production", "Media", "voice_generation", "Prepare narration for a synthetic voice: pronunciation, pauses and delivery.", ["track_id"], ["pronunciations", "pauses"], ["voice_track_read"], ["approved_style_guide"]),
    _entry("visual_artist", "Visual Generation", "Media", "", "Write safe, specific image prompts for scenes that have no footage.", ["project_id"], ["prompts"], ["timeline_read"], ["approved_style_guide"]),
    _entry("animator", "Animation", "Media", "", "Turn facts from the script into animated charts, timelines, counters and explainers.", ["instruction"], ["animation"], ["animation_studio"], ["approved_style_guide"]),
    _entry("video_editor", "Video Editor", "Media", "", "Suggest camera movement, transitions and captions that serve the story.", ["project_id"], ["edits"], ["timeline_read", "timeline_editor"], ["editing_presets"]),
    _entry("thumbnail_designer", "Thumbnail Designer", "Media", "thumbnail_generation", "Design readable, truthful thumbnails and measure them at phone size.", ["project_id"], ["designs"], ["thumbnail_studio"], ["approved_style_guide"]),
    _entry("compliance_officer", "Monetization Compliance", "Business", "", "Find advertiser-friendly and originality risks and suggest corrections.", ["project_id"], ["risks"], ["compliance_rules"], ["correction_log"]),
    _entry("publishing_manager", "Publishing", "Business", "youtube_publishing", "Check an upload request and write the texts that go with it.", ["upload_id"], ["pinned_comment", "checklist"], ["upload_read", "compliance_rules"], ["channel_goals"]),
    _entry("quality_inspector", "Quality Assurance", "Content", "quality_control", "Review the finished script and video as a demanding editor.", ["project_id"], ["issues"], ["quality_checks"], ["correction_log"]),
]
SPECIALIST_WORK = {"content_strategist": (StrategistIn, strategist), "seo_specialist": (SeoIn, seo), "voice_director": (VoiceIn, voice_director), "visual_artist": (VisualIn, visual_artist), "animator": (AnimIn, animator), "video_editor": (EditIn, video_editor),
                   "thumbnail_designer": (ThumbIn, thumbnail_designer), "compliance_officer": (ComplianceIn, compliance_officer), "publishing_manager": (PublishIn, publisher), "quality_inspector": (QualityIn, quality_inspector)}
