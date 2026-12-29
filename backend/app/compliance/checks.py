"""The pre-publication gate: eight assessments of one upload, made from the files and records in this app.

Results are pass, warning, needs_review or blocked. A block can only be fixed, never waved through. Warnings and
review items must each be ticked by a person. Word lists find passages worth reading; they do not judge context.
"""
from __future__ import annotations
import hashlib
import json
import re
from datetime import date, timedelta
from sqlalchemy.orm import Session
from app.content import scripts
from app.models.content import ScriptClaim
from app.models.control import ComplianceReport
from app.models.intelligence import ResearchSource
from app.models.orchestration import AgentRun
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.publishing import UploadRequest
from app.production import engine, quality

RANK = {"pass": 0, "warning": 1, "needs_review": 2, "blocked": 3}
LINK = {k: f"https://support.google.com/youtube/answer/{v}" for k, v in (("monetization", 1311392), ("advertiser", 6162278), ("synthetic", 14328491), ("copyright", 2797466), ("metadata", 2801973))}

# Phrases that match a category of the advertiser-friendly guidelines closely enough to deserve a look.
CATEGORIES: dict[str, str] = {
    "Inappropriate language": r"\b(fuck\w*|shit\w*|bitch\w*|bastards?|asshole\w*|cunt\w*|dickhead\w*|motherfuck\w*)\b",
    "Violence": r"\b(murder\w*|kill(?:ed|ing|ings|s)?|massacre\w*|behead\w*|tortur\w*|stabb\w*|execut(?:ed|ions?)|corpses?|bloodbath|gore|gory|assassinat\w*|slaughter\w*)\b",
    "Adult content": r"\b(porn\w*|nud(?:e|es|ity)|sex(?:ual|ually|y)?|erotic\w*|fetish\w*|prostitut\w*|stripper\w*)\b",
    "Shocking content": r"\b(mutilat\w*|dismember\w*|gruesome|horrific|graphic (?:injur\w*|footage)|autopsy|decapitat\w*)\b",
    "Harmful acts and unreliable claims": r"\b(suicid\w*|self-harm|overdos\w*|miracle cure|cures? cancer|vaccines? cause|flat earth|crisis actors?|hoax\w*|detox cure|get rich quick|guaranteed (?:income|profit|returns?))\b",
    "Hateful or demeaning content": r"\b(subhuman\w*|vermin|ethnic cleansing|master race|white power|inferior race)\b",
    "Drugs": r"\b(cocaine|heroin|meth(?:amphetamine)?|fentanyl|marijuana|cannabis|weed|lsd|ecstasy|opium)\b",
    "Firearms and explosives": r"\b(assault rifles?|ghost guns?|pipe bombs?|build (?:a|your own) (?:gun|bomb)|silencers?|ammunition|explosives?)\b",
    "Controversial or sensitive subjects": r"\b(genocid\w*|terroris\w*|abortion\w*|rape[ds]?|raping|child abuse|sexual assault|school shootings?|war crimes?|holocaust|slavery|pandemic|invasion)\b",
    "Dishonest behaviour": r"\b(hack(?:ing)? (?:an?|into|someone)\b.{0,20}|fake (?:id|passport|documents?)|pirated?|crack(?:ed)? software|credit card fraud)\b",
    "Tobacco": r"\b(cigarettes?|vap(?:e|es|ing)|cigars?|smok(?:e|ing) (?:a|tobacco))\b",
    "Gambling": r"\b(casino\w*|sports? betting|slot machines?|gambling)\b",
}
CLICKBAIT = r"(?i)\b(you won'?t believe|shocking truth|gone wrong|doctors hate|they don'?t want you to know|100% guaranteed|exposed!+)\b"


def shingles(text: str, size: int) -> set[int]:
    words = re.findall(r"\w+", (text or "").lower())
    return {hash(tuple(words[i:i + size])) for i in range(max(0, len(words) - size + 1))}


def overlap(text: str, other: str, size: int = 8) -> float:
    """Share of the first text's word runs that also appear in the second."""
    mine = shingles(text, size)
    return len(mine & shingles(other, size)) / len(mine) if mine else 0.0


def _result(cid: str, name: str, status: str, summary: str, findings: list[str] | None = None, fixes: list[str] | None = None, link: str = "") -> dict:
    return {"id": cid, "name": name, "status": status, "summary": summary, "findings": (findings or [])[:12], "fixes": (fixes or [])[:6], "policy_url": LINK.get(link, "")}


def _worst(*statuses: str) -> str:
    return max(statuses, key=RANK.get, default="pass")


class Subject:
    """What is known about one upload: its render, project, script and every file used in it."""

    def __init__(self, db: Session, title: str, description: str, tags: list[str], video: str = "", thumbnail: str = "", synthetic: bool | None = None, project_id: int | None = None):
        self.db, self.title, self.description, self.tags, self.video, self.thumbnail, self.synthetic = db, title, description, tags, video, thumbnail, synthetic
        self.render = db.query(RenderJob).filter_by(output_path=video).order_by(RenderJob.id.desc()).first() if video else None
        self.project = db.get(ProductionProject, project_id or (self.render.project_id if self.render else 0) or 0)
        self.manifest: dict = {}
        if video:
            try:
                sidecar = engine.storage_path(video).with_suffix(".rights.json")
                self.manifest = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else {}
            except ValueError:
                self.manifest = {}
        used = (self.render.options_json or {}).get("timeline") if self.render else None
        self.timeline = used or (self.project.timeline_json if self.project else None) or {}
        self.scenes = self.timeline.get("scenes", [])
        self.script = "\n".join(s.get("narration", "") for s in self.scenes) or (self.project.script if self.project else "")
        self.version = scripts.latest(db, self.project.id) if self.project else None
        ids = [x["asset_id"] for x in [*self.manifest.get("assets", []), *self.manifest.get("audio_assets", [])] if x.get("asset_id")] or [s["asset_id"] for s in self.scenes if s.get("asset_id")]
        self.assets = [a for i in dict.fromkeys(ids) if (a := db.get(MediaAsset, i))]

    @property
    def seconds(self) -> float:
        return sum(float(s.get("duration") or 0) for s in self.scenes)


def originality(s: Subject) -> dict:
    name = "Originality"
    if not s.project:
        return _result("originality", name, "needs_review", "This file was not made from a project here, so its originality cannot be measured.", fixes=["Confirm that you made this video and that it adds something of your own."], link="monetization")
    findings, fixes, status = [], [], "pass"
    words = scripts.words(s.script)
    if words < 25:
        status = "needs_review"
        findings.append("There is almost no narration. Slideshows and clips without commentary are named in YouTube's inauthentic-content policy.")
        fixes.append("Add your own explanation, analysis or story.")
    if s.version and words >= 25:
        cited = {i for x in s.version.scenes_json for i in x.get("source_ids", [])}
        rows = s.db.query(ResearchSource).filter(ResearchSource.report_id == s.version.report_id).all() if s.version.report_id else []
        for row in [r for r in rows if r.id in cited or r.content_text]:
            share = overlap(s.script, row.content_text or row.excerpt or "")
            if share >= 0.05:
                status = _worst(status, "blocked" if share >= 0.4 else "needs_review" if share >= 0.15 else "warning")
                findings.append(f"{share:.0%} of the narration repeats the wording of “{row.title[:80]}”.")
                fixes.append("Rewrite those passages in your own words, or quote them openly and briefly.")
    published = {u.video_path for u in s.db.query(UploadRequest).filter(UploadRequest.upload_status.in_(("uploaded", "uploading", "unknown")))}
    for p in s.db.query(ProductionProject).filter(ProductionProject.id != s.project.id):
        share = overlap(s.script, p.script or "", 5) if words >= 25 and p.script else 0
        if share >= 0.3:
            live = s.db.query(RenderJob).filter(RenderJob.project_id == p.id, RenderJob.output_path.in_(published)).first() if published else None
            status = _worst(status, "blocked" if share >= 0.75 and live else "needs_review" if share >= 0.6 else "warning")
            findings.append(f"{share:.0%} of the narration also appears in your project “{p.title[:80]}”{', which was uploaded' if live else ''}.")
            fixes.append("Give this video its own angle, structure and wording.")
    mix = {w.lower() for w in re.findall(r"\w{4,}", s.title)}
    for u in s.db.query(UploadRequest).filter(UploadRequest.upload_status == "uploaded", UploadRequest.video_path != s.video).order_by(UploadRequest.id.desc()).limit(200):
        other = {w.lower() for w in re.findall(r"\w{4,}", u.title)}
        if len(mix) > 2 and other and len(mix & other) / len(mix | other) >= 0.8:
            status = _worst(status, "warning")
            findings.append(f"The title is almost the same as your upload “{u.title}”.")
    sentences = [x.strip().lower() for x in re.split(r"[.!?]\s+", s.script) if len(x.split()) > 5]
    if len(sentences) > 4 and (twice := len(sentences) - len(set(sentences))) / len(sentences) > 0.15:
        status = _worst(status, "warning")
        findings.append(f"{twice} sentences are repeated inside the script.")
    return _result("originality", name, status, "No repeated or copied wording was found in the records here." if status == "pass" else "Parts of this video may look repeated, copied or thin.", findings, fixes, "monetization")


def reused(s: Subject) -> dict:
    name = "Reused content"
    if not s.project:
        return _result("reused", name, "needs_review", "The origin of the footage in this file is unknown to the app.", link="monetization")
    outside = {a.id for a in s.assets if a.source_url and not a.ai_generated}
    third = sum(float(x.get("duration") or 0) for x in s.scenes if x.get("asset_id") in outside)
    share = third / s.seconds if s.seconds else 0
    silent = sum(float(x.get("duration") or 0) for x in s.scenes if x.get("asset_id") in outside and scripts.words(x.get("narration", "")) < 4)
    findings, status = [f"{share:.0%} of the running time uses material from other sources."], "pass"
    if silent > 20 and s.seconds and silent / s.seconds > 0.15:
        status = "needs_review"
        findings.append(f"{silent:.0f} seconds of that material play without your commentary.")
    repeated = []
    for p in s.db.query(ProductionProject).filter(ProductionProject.id != s.project.id):
        same = outside & {x.get("asset_id") for x in (p.timeline_json or {}).get("scenes", [])}
        if len(same) >= 3 and len(same) >= len(outside) * 0.5:
            repeated.append(p.title)
    if repeated:
        status = _worst(status, "warning")
        findings.append(f"Half or more of this footage is also used in “{repeated[0]}”.")
    kinds = {a.id: a.media_type for a in s.assets}
    stills = sum(float(x.get("duration") or 0) for x in s.scenes if kinds.get(x.get("asset_id")) == "image")
    if s.seconds and stills / s.seconds > 0.9 and len(s.scenes) > 2:
        status = _worst(status, "warning")
        findings.append("Almost the whole video is still pictures. YouTube names image slideshows with little added value as an example of ineligible content.")
    return _result("reused", name, status, "Outside material is accompanied by your narration." if status == "pass" else "YouTube may see this as reused or slideshow content.", findings, ["Speak over outside footage, cut it shorter, and add your own graphics, maps or animation."] if status != "pass" else [], "monetization")


def copyright_check(s: Subject) -> dict:
    name = "Copyright and licences"
    findings, status = [], "pass"
    problem = engine.release_problem(s.video, s.db) if s.video else (engine.approval_problem(s.project, s.db) if s.project else "")
    if problem:
        return _result("copyright", name, "blocked", problem, fixes=["Correct the rights record in the asset library, or replace the file and render again."], link="copyright")
    if not s.assets:
        return _result("copyright", name, "needs_review", "There is no rights record for this file.", ["The app did not render this video, so it cannot tell who owns its pictures and sound."], ["Confirm that you own or have licensed everything in it."], "copyright")
    for a in s.assets:
        if a.attribution and a.source_url and a.attribution not in s.description:
            status = "blocked"
            findings.append(f"The credit for “{a.name}” is missing from the description: {a.attribution}")
        if a.license_expires and a.license_expires <= date.today() + timedelta(days=30):
            status = _worst(status, "warning")
            findings.append(f"The licence of “{a.name}” ends on {a.license_expires}.")
        if a.commercial_use == "unknown" and a.source_url and a.rights_status not in ("public_domain", "owned"):
            status = _worst(status, "warning")
            findings.append(f"Commercial use of “{a.name}” is not recorded. A monetized channel is commercial use.")
        if a.source_url and not a.creator:
            status = _worst(status, "warning")
            findings.append(f"The creator of “{a.name}” is not recorded.")
    return _result("copyright", name, status, f"All {len(s.assets)} files have approved rights records." if status == "pass" else "Some rights records are incomplete.", findings, ["Complete the records under Asset library, and add missing credits to the description."] if findings else [], "copyright")


def advertiser(s: Subject) -> dict:
    title_hits, body_hits = [], []
    headline = " ".join(m.group(1) for a in [s.db.query(MediaAsset).filter_by(path=s.thumbnail).first() if s.thumbnail else None] if a and (m := re.match(r"Thumbnail: (.+)", a.name)))
    for category, pattern in CATEGORIES.items():
        if found := sorted({m.group(0).lower() for m in re.finditer(pattern, f"{s.title} {headline}", re.I)}):
            title_hits.append(f"{category} in the title or thumbnail: {', '.join(found[:5])}")
        if found := sorted({m.group(0).lower() for m in re.finditer(pattern, f"{s.script}\n{s.description}", re.I)}):
            body_hits.append(f"{category}: {', '.join(found[:6])}")
    status = "needs_review" if title_hits else "warning" if body_hits else "pass"
    findings = title_hits + body_hits
    if s.project and (run := s.db.query(AgentRun).filter_by(agent_id="compliance_officer", status="completed").order_by(AgentRun.id.desc()).all()):
        mine = next((r for r in run if (r.input_json or {}).get("project_id") == s.project.id and (r.output_json or {}).get("script_hash") == digest(s.script)), None)
        if mine:
            for risk in mine.output_json.get("risks", []):
                findings.append(f"AI review, {risk['category']} ({risk['level']}): {risk['reason']}")
                status = _worst(status, {"low": "warning", "medium": "warning", "high": "needs_review"}[risk["level"]])
    advice = ["Read each passage in context. Facts and history can be fine; graphic detail, slurs and shock value usually are not.", "Soften the title and thumbnail first, because advertisers see them first."]
    return _result("advertiser", "Advertiser-friendly", status, "No terms from the watched categories were found. YouTube makes the final decision." if status == "pass" else "Some wording belongs to categories that can limit ads. YouTube makes the final decision.", findings, advice if findings else [], "advertiser")


def metadata(s: Subject) -> dict:
    findings, status = [], "pass"
    def add(level: str, text: str):
        nonlocal status
        status = _worst(status, level)
        findings.append(text)
    if not s.title.strip() or len(s.title) > 100:
        add("blocked", "The title must have 1 to 100 characters.")
    if len(s.description) > 5000:
        add("blocked", "The description is longer than 5,000 characters.")
    if re.search(r"[<>]", s.title + s.description):
        add("blocked", "YouTube does not accept < or > in the title or description.")
    letters = [c for c in s.title if c.isalpha() and c.upper() != c.lower()]
    if len(letters) > 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        add("warning", "Most of the title is in capitals.")
    if m := re.search(CLICKBAIT, s.title):
        add("needs_review", f"The title uses a clickbait phrase: “{m.group(0)}”. It must match what the video shows.")
    if len(re.findall(r"#\w+", s.description)) > 15:
        add("blocked", "There are more than 15 hashtags. YouTube ignores all of them then, and may remove the video.")
    counts: dict[str, int] = {}
    for w in re.findall(r"\w{5,}", s.description.lower()):
        counts[w] = counts.get(w, 0) + 1
    total = sum(counts.values())
    if total > 60 and (top := max(counts, key=counts.get)) and counts[top] > max(8, total * 0.08):
        add("warning", f"“{top}” appears {counts[top]} times in the description, which can look like keyword stuffing.")
    if re.search(r"(?i)\btags?\s*:\s*(\w+[, ]+){8,}", s.description):
        add("needs_review", "The description contains a list of tags. YouTube's spam policy does not allow that.")
    if s.script:
        spoken = s.script.lower()
        terms = [w for w in re.findall(r"\w{5,}", s.title.lower())]
        if terms and not any(t[:5] in spoken for t in terms):
            add("needs_review", "None of the title's main words are spoken in the video. Make sure the title describes it.")
    if len(s.description.strip()) < 80:
        add("warning", "The description is very short. Two or three plain sentences help viewers and search.")
    return _result("metadata", "Title and description", status, "Title, description and tags are within the limits and match the video." if status == "pass" else "The metadata needs attention.", findings, link="metadata")


def disclosure(s: Subject) -> dict:
    made = [a for a in s.assets if a.ai_generated]
    real = [a.name for a in made if a.realistic]
    findings = [f"{len(made)} AI-generated files are used; {len(real)} of them are marked as realistic."] if made else ["No picture or clip here is marked as AI-generated."]
    if any("Synthetic narration" in (a.rights_basis or "") or "Generated with" in (a.rights_basis or "") for a in s.assets if a.media_type == "audio"):
        findings.append("The narrator is a synthetic voice. A voice that imitates a real person must be disclosed; YouTube's page does not list an ordinary synthetic narrator as an example.")
    name = "AI disclosure"
    if s.synthetic is None:
        return _result("disclosure", name, "blocked", "Answer whether the video contains realistic altered or synthetic content.", findings, ["Choose Yes if a viewer could mistake something generated or altered for a real person, place or event. When unsure, choose Yes: it does not reduce reach or earnings."], "synthetic")
    if real and not s.synthetic:
        return _result("disclosure", name, "blocked", "Realistic AI-generated material is used, but the answer is No.", [*findings, *real[:5]], ["Answer Yes, or remove the “realistic” mark if the picture is clearly not real."], "synthetic")
    if made and not s.synthetic:
        return _result("disclosure", name, "needs_review", "AI-generated material is used and will not be disclosed.", findings, ["Confirm that nothing in it could be taken for real."], "synthetic")
    return _result("disclosure", name, "pass", "The upload will carry YouTube's altered-content label." if s.synthetic else "No disclosure is needed according to the records and your answer.", findings, link="synthetic")


def technical(s: Subject) -> dict:
    if not s.video:
        return _result("technical", "Technical quality", "needs_review", "Render the video first.")
    path = engine.storage_path(s.video)
    expected = (s.render.validation_json or {}).get("duration_seconds") if s.render else None
    found = quality.inspect(path, float(expected or engine.duration_of(path) or 0))
    bad = [x for x in found if not x["passed"]]
    status = _worst("pass", *("blocked" if x["blocking"] else "warning" for x in bad))
    if not s.render and status == "blocked":
        status = "needs_review"  # a file made elsewhere may be quiet or dark on purpose
    return _result("technical", "Technical quality", status, "Length, picture and loudness checks passed." if not bad else "The file has technical problems.", [f"{x['check'].replace('_', ' ')}: {x['detail']}" for x in (bad or found)])


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _facts(s: Subject) -> dict | None:
    """Unsupported claims are a monetization and trust problem, so they are part of the advertiser result."""
    if not s.version or not s.db.query(ScriptClaim).filter_by(script_version_id=s.version.id).count():
        return None
    return {"open": len(scripts.unresolved_claims(s.db, s.version.id))}


def assess(s: Subject, technical_result: dict | None = None) -> list[dict]:
    out = [originality(s), reused(s), copyright_check(s), advertiser(s), metadata(s), disclosure(s), technical_result or technical(s)]
    if (claims := _facts(s)) and claims["open"]:
        ad = out[3]
        ad["status"] = _worst(ad["status"], "needs_review")
        ad["findings"].insert(0, f"{claims['open']} factual claims are still unsupported. Misleading claims fall under harmful acts and unreliable content.")
    return out


def of_upload(db: Session, row: UploadRequest) -> Subject:
    return Subject(db, row.title, row.description, json.loads(row.tags_json or "[]"), row.video_path, row.thumbnail_path, row.synthetic_media)


def fingerprint(s: Subject, sha: str) -> str:
    """Changes whenever anything the assessment looked at changes."""
    rights = [(a.id, a.approved, a.rights_status, a.creator, a.commercial_use, str(a.license_expires), a.ai_generated, a.realistic, a.attribution) for a in s.assets]
    return hashlib.sha256(json.dumps([sha, s.title, s.description, s.tags, s.thumbnail, s.synthetic, s.script, rights], sort_keys=True).encode()).hexdigest()


def run_for_upload(db: Session, row: UploadRequest, fresh: bool = False) -> ComplianceReport:
    """The current report of an upload. It is reused only while nothing it depends on has changed."""
    s = of_upload(db, row)
    mark = fingerprint(s, row.file_sha256)
    last = db.query(ComplianceReport).filter_by(upload_id=row.id).order_by(ComplianceReport.id.desc()).first()
    kept = None
    if last and last.fingerprint == mark and not fresh:
        kept = next((c for c in last.checks_json if c["id"] == "technical"), None)  # the file has not changed, so its slow checks still hold
    checks = assess(s, kept)
    status = _worst("pass", *(c["status"] for c in checks))
    if last and last.fingerprint == mark and [(c["id"], c["status"], c["findings"]) for c in last.checks_json] == [(c["id"], c["status"], c["findings"]) for c in checks]:
        return last
    report = ComplianceReport(upload_id=row.id, project_id=s.project.id if s.project else None, fingerprint=mark, status=status, checks_json=checks)
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def open_items(report: ComplianceReport) -> tuple[list[dict], list[dict]]:
    """(blocked checks, checks that still need a person's tick)."""
    seen = set(report.acknowledged_json or [])
    return [c for c in report.checks_json if c["status"] == "blocked"], [c for c in report.checks_json if c["status"] in ("warning", "needs_review") and c["id"] not in seen]


def problem(report: ComplianceReport) -> str:
    blocked, waiting = open_items(report)
    if blocked:
        return "The compliance check blocks this upload. " + " ".join(f"{c['name']}: {c['summary']}" for c in blocked)
    if waiting:
        return "Read and tick these compliance items first: " + ", ".join(c["name"] for c in waiting) + "."
    return ""


def report_dict(r: ComplianceReport, upload: UploadRequest | None = None) -> dict:
    blocked, waiting = open_items(r)
    human = {"id": "human_approval", "name": "Your approval", "status": "pass" if upload and upload.approval_status == "approved" else "needs_review", "summary": f"Approved by {upload.approved_by}." if upload and upload.approval_status == "approved" else "A person must approve the exact file and text.", "findings": [], "fixes": [], "policy_url": ""}
    return {"id": r.id, "upload_id": r.upload_id, "project_id": r.project_id, "status": r.status, "checks": [*r.checks_json, human], "acknowledged": r.acknowledged_json or [], "reviewed_by": r.reviewed_by, "blocked": [c["id"] for c in blocked], "waiting": [c["id"] for c in waiting], "created_at": r.created_at.isoformat(),
            "note": "These checks use the files and records in this app. They lower the risk; they cannot promise that YouTube will monetize a video."}
