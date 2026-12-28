"""Transparent, evidence-first research and idea scoring services.

No search-volume or audience-demand figures are fabricated. Signals are marked measured,
manual, inferred, or unavailable so dashboard users can distinguish evidence from hypotheses.
"""
from __future__ import annotations
import hashlib
import html
import io
import re
from urllib.parse import quote, urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.job_queue import PermanentError, RetryableError
from app.core.net import env_key, fetch, fetch_json
from app.models.intelligence import NicheProfile, ResearchReport, ResearchSource

STARTER_SOURCES = [
    {"title": "Military Records Research", "url": "https://www.archives.gov/research/military", "publisher": "National Archives and Records Administration", "kind": "archive", "authority": "primary_official", "description": "Federal military service records, unit records, photographs, motion pictures, sound recordings and research paths across conflicts and service branches."},
    {"title": "Military Reference Reports", "url": "https://www.archives.gov/research/military/reference-reports", "publisher": "National Archives and Records Administration", "kind": "archive", "authority": "primary_official", "description": "Research guides to military service and conflict records, including Civil War, World War I and World War II."},
    {"title": "U.S. Army Center of Military History — Archives and Research Collections", "url": "https://history.army.mil/Archives/About-US/", "publisher": "U.S. Army Center of Military History", "kind": "official_history", "authority": "primary_official", "description": "Army historical collections, official histories, oral histories, manuscripts, photographs and unit records."},
    {"title": "U.S. Military History and National Security: A Research Guide", "url": "https://www.history.navy.mil/research/library/bibliographies-and-research-guides/research-guides/research-guide-u-s-military-history-and-national-security.html", "publisher": "Naval History and Heritage Command", "kind": "official_history", "authority": "primary_official", "description": "Research guide recommending official service history offices, Library of Congress and National Archives, while cautioning that many records are not online."},
    {"title": "Air Force Historical Research Agency", "url": "https://www.dafhistory.af.mil/About-the-Archive/", "publisher": "Department of the Air Force", "kind": "archive", "authority": "primary_official", "description": "Repository for Air Force historical documents, unit histories, oral histories and studies of U.S. air power."},
    {"title": "DVIDS — Defense Visual Information Distribution Service", "url": "https://www.dvidshub.net/", "publisher": "Defense Visual Information Distribution Service", "kind": "media_archive", "authority": "official_media_archive", "description": "Department of Defense visual information distribution platform. Individual asset reuse terms must be checked asset by asset."},
    {"title": "Library of Congress — Veterans History Project", "url": "https://www.loc.gov/programs/veterans-history-project/", "publisher": "Library of Congress", "kind": "oral_history", "authority": "primary_archive", "description": "First-person accounts and archival materials documenting U.S. veterans' experiences."},
]

NICHE_DEFAULT = {
    "name": "US military history and operations",
    "description": "Evidence-led documentary videos about U.S. military history, campaigns, operations, people, decisions, technology and archival footage. Initial format: 10–20 minute incident compilations with restrained narration.",
    "target_audience": ["Viewers interested in U.S. military history and documented operations", "Military-history documentary viewers", "Viewers interested in archival footage and first-person accounts", "Students and general audiences seeking contextual explanations"],
    "viewer_interests": ["Documented operations and campaign timelines", "Declassified records and archival footage", "Personal accounts and unit histories", "Strategic decisions and historical context", "Aircraft, ships, equipment and logistics in historical context"],
    "viewer_questions": ["What happened, and what do primary records show?", "Why was the operation undertaken?", "What did participants experience?", "What is confirmed versus disputed?", "Where can original footage and documents be found?"],
    "recurring_problems": ["Conflicting timelines and casualty/force figures across sources", "Archival footage without clear provenance or reuse terms", "Over-simplified narratives that omit context", "Difficult-to-find unit records and primary documents"],
    "content_gaps": ["Source-led timelines with citations on screen", "Clear separation of documented facts and disputed accounts", "Asset-level footage provenance and rights notes", "Under-covered support, logistics, intelligence and individual experiences"],
    "competitor_channels": []
}

# Subject x editorial angle matrix creates 100 candidate concepts, not claims of market demand.
SUBJECTS = [
    "the Normandy campaign", "the Battle of Midway", "the Battle of the Bulge", "the Korean War", "the Vietnam War", "Operation Desert Storm", "Operation Iraqi Freedom", "the Berlin Airlift", "the Pacific island campaigns", "the Doolittle Raid"
]
ANGLES = [
    ("A source-led timeline of", "Timeline reconstruction", 7.5, 6.0, 5.0),
    ("What primary records reveal about", "Archival investigation", 8.0, 7.0, 6.0),
    ("The overlooked logistics behind", "Behind-the-scenes systems", 7.0, 6.5, 5.5),
    ("The decisions that shaped", "Decision analysis", 8.0, 6.5, 6.5),
    ("First-person accounts from", "Human experience", 8.0, 7.0, 5.5),
    ("The air and naval operations of", "Operational comparison", 7.5, 7.0, 6.0),
    ("What the archival footage does — and does not — show about", "Footage analysis", 8.5, 8.5, 5.0),
    ("A unit-level history of", "Unit history", 7.0, 8.0, 6.0),
    ("Common myths and verified facts about", "Myth checking", 8.5, 7.5, 5.0),
    ("How the campaign changed after", "Turning point analysis", 8.0, 6.5, 6.5),
]
WEIGHTS = {"audience_interest": .20, "search_opportunity": .15, "originality": .15, "evidence_availability": .15, "footage_availability": .15, "retention_potential": .10, "commercial_suitability": .05, "complexity_score": .05}


def seed_niche(db: Session) -> NicheProfile:
    item = db.scalar(select(NicheProfile).order_by(NicheProfile.id))
    if item:
        return item
    item = NicheProfile(**NICHE_DEFAULT)
    db.add(item); db.commit(); db.refresh(item)
    return item


def authority_for(url: str) -> tuple[str, str]:
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("archives.gov") or host.endswith("history.army.mil") or host.endswith("history.navy.mil") or host.endswith("dafhistory.af.mil"):
        return "primary_official", host
    if host.endswith("dvidshub.net") or host.endswith("defense.gov") or host.endswith("army.mil") or host.endswith("navy.mil") or host.endswith("af.mil") or host.endswith("marines.mil"):
        return "official_government", host
    if host.endswith("loc.gov") or host.endswith("si.edu"):
        return "primary_archive", host
    if host.endswith(".gov"):
        return "government_secondary", host
    return "unassessed", host


def _strip_html(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style|noscript|nav|header|footer|svg)\b.*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def fetch_source(url: str) -> tuple[str, str]:
    """Return (readable text, retrieval status) for a public page or PDF."""
    data, content_type = fetch(url, 6_000_000)
    if "pdf" in content_type:
        from pypdf import PdfReader
        pages = PdfReader(io.BytesIO(data)).pages[:80]
        text = re.sub(r"\s+", " ", " ".join(page.extract_text() or "" for page in pages)).strip()
        return (text, "retrieved") if len(text) > 200 else ("", "failed: the PDF has no readable text (probably a scan)")
    if not any(x in content_type for x in ("text/html", "text/plain", "xhtml")):
        raise ValueError(f"Unsupported content type: {content_type}")
    text = _strip_html(data)
    return (text, "retrieved") if len(text) > 200 else ("", "failed: the page has too little readable text")


def create_research_report(db: Session, topic: str, question: str, source_urls: list[str], include_starters: bool, titles: dict[str, str] | None = None) -> ResearchReport:
    report = ResearchReport(topic=topic, question=question, status="collecting")
    db.add(report); db.commit(); db.refresh(report)
    records: list[dict] = []
    if include_starters:
        for source in STARTER_SOURCES:
            records.append({**source, "excerpt": source["description"], "retrieval": "catalog_reference_not_fetched"})
    if source_urls:
        from concurrent.futures import ThreadPoolExecutor

        def _fetch_one(url: str) -> dict:
            auth, host = authority_for(url)
            try:
                excerpt, retrieval = fetch_source(url)
                title = (titles or {}).get(url) or excerpt[:140].strip() or host
                return {"title": title, "url": url, "publisher": host, "kind": "web", "authority": auth, "description": "", "excerpt": excerpt[:4000], "text": excerpt[:120000], "retrieval": retrieval}
            except Exception as exc:
                return {"title": host, "url": url, "publisher": host, "kind": "web", "authority": auth, "description": "", "excerpt": "", "retrieval": f"failed: {type(exc).__name__}: {str(exc)[:180]}"}

        with ThreadPoolExecutor(max_workers=min(5, len(source_urls))) as pool:
            records.extend(list(pool.map(_fetch_one, source_urls)))
    retrieved_count = sum(1 for rec in records if rec.get("retrieval") == "retrieved")
    for rec in records:
        digest = hashlib.sha256((rec["url"] + rec.get("excerpt", "")).encode()).hexdigest()
        db.add(ResearchSource(report_id=report.id, title=rec["title"], url=rec["url"], publisher=rec.get("publisher", ""), source_type=rec.get("kind", "web"), authority_level=rec.get("authority", "unassessed"), retrieval_status=rec.get("retrieval", "catalog_reference_not_fetched"), excerpt=rec.get("excerpt", ""), content_text=rec.get("text", ""), content_hash=digest))
    # Only extract candidate statements from fetched text; catalog descriptions are not treated as extracted claims.
    candidates = []
    for rec in records:
        if rec.get("retrieval") != "retrieved":
            continue
        sentences = re.split(r"(?<=[.!?])\s+", rec.get("excerpt", ""))
        for sentence in sentences:
            if len(sentence) >= 45 and (re.search(r"\b(19|20)\d{2}\b", sentence) or re.search(r"\b(operation|campaign|battle|unit|division|aircraft|ship)\b", sentence, re.I)):
                candidates.append({"claim_candidate": sentence[:500], "source_url": rec["url"], "authority": rec["authority"], "verification": "candidate_requires_human_review"})
                if len(candidates) >= 30: break
    conflicts = []
    stopwords = {"the", "and", "for", "with", "from", "that", "this", "were", "was", "are", "has", "had", "into", "during", "after", "before", "about", "their", "they", "them", "its", "his", "her", "not", "but", "than", "then", "when", "where"}
    token_sets = []
    for claim in candidates:
        tokens = {t.lower() for t in re.findall(r"[a-zA-Z]{4,}", claim["claim_candidate"]) if t.lower() not in stopwords}
        token_sets.append(tokens)
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            if candidates[i]["source_url"] == candidates[j]["source_url"]:
                continue
            union = token_sets[i] | token_sets[j]
            similarity = len(token_sets[i] & token_sets[j]) / max(1, len(union))
            nums_i = set(re.findall(r"\b(?:18|19|20)\d{2}\b|\b\d{1,3}(?:,\d{3})+\b", candidates[i]["claim_candidate"]))
            nums_j = set(re.findall(r"\b(?:18|19|20)\d{2}\b|\b\d{1,3}(?:,\d{3})+\b", candidates[j]["claim_candidate"]))
            if similarity >= 0.45 and nums_i and nums_j and nums_i != nums_j:
                conflicts.append({"status": "potential_numeric_discrepancy", "similarity": round(similarity, 2), "claim_a": candidates[i]["claim_candidate"], "source_a": candidates[i]["source_url"], "claim_b": candidates[j]["claim_candidate"], "source_b": candidates[j]["source_url"], "resolution": "Human review required; differences may reflect different definitions, dates or scope."})
    # Add a cautious cross-source similarity count; it is a lead for corroboration, not proof.
    for i, claim in enumerate(candidates):
        related = sum(1 for j, other in enumerate(candidates) if i != j and claim["source_url"] != other["source_url"] and len(token_sets[i] & token_sets[j]) / max(1, len(token_sets[i] | token_sets[j])) >= 0.45)
        claim["similar_claims_other_sources"] = related

    report.findings = candidates
    report.conflicts = conflicts
    report.limitations = ["Starter links are a curated source directory, not evidence that each page was retrieved in this run.", "User-supplied URLs are fetched only when publicly reachable over HTTPS.", "Extracted statements are candidate claims, not verified facts; inspect the cited source and corroborate important claims.", "Rights to reuse photographs and video are asset-specific and are not established by this research report."]
    report.source_count = len(records)
    report.retrieved_source_count = retrieved_count
    report.status = "completed"
    db.commit(); db.refresh(report)
    return report


def source_dict(s: ResearchSource) -> dict:
    return {"id": s.id, "title": s.title, "url": s.url, "publisher": s.publisher, "source_type": s.source_type, "authority_level": s.authority_level, "retrieval_status": s.retrieval_status, "excerpt": s.excerpt, "retrieved_at": s.retrieved_at.isoformat()}


GENERAL_SUBJECT_TEMPLATES = [
    "core fundamentals of {focus}",
    "common mistakes in {focus}",
    "real-world case studies in {focus}",
    "data and evidence behind {focus}",
    "the hidden trade-offs of {focus}",
    "beginner-to-advanced roadmap for {focus}",
    "the history and evolution of {focus}",
    "tools and systems shaping {focus}",
    "high-impact decisions in {focus}",
    "what experts disagree on in {focus}",
]
GENERAL_ANGLES = [
    ("A clear breakdown of", "Structured explainer", 8.0, 7.0, 5.0),
    ("What evidence actually shows about", "Evidence review", 8.0, 7.0, 6.0),
    ("The overlooked systems behind", "Systems analysis", 7.5, 6.5, 5.5),
    ("Key decisions that change", "Decision analysis", 8.0, 7.0, 6.0),
    ("Lessons from real outcomes in", "Case study", 8.5, 6.5, 5.5),
    ("Comparing two approaches to", "Comparison", 7.5, 7.0, 5.5),
    ("Myths versus verified facts about", "Myth checking", 8.5, 7.5, 5.0),
    ("Step-by-step guide to", "Practical walkthrough", 8.0, 7.5, 5.5),
    ("A timeline of major shifts in", "Trend & history", 7.0, 7.0, 5.5),
    ("What actually works long term for", "Long-form deep dive", 8.0, 7.0, 6.0),
]


def score_ideas(niche: str, topic_seed: str, count: int, report: ResearchReport | None = None) -> list[dict]:
    ideas = []
    source_evidence = min(10.0, 4.0 + (report.retrieved_source_count * .8)) if report else 4.5
    official_evidence = bool(report and report.retrieved_source_count)
    niche_clean = (niche or "").strip() or "your topic"
    is_military = "military" in niche_clean.lower()
    if is_military:
        subjects = SUBJECTS
        angles = ANGLES
    else:
        focus = topic_seed.strip() or niche_clean
        subjects = [tpl.format(focus=focus) for tpl in GENERAL_SUBJECT_TEMPLATES]
        angles = GENERAL_ANGLES
    for subject in subjects:
        for prefix, angle, audience, footage, complexity in angles:
            if is_military:
                title = f"{prefix} {subject}".replace("  ", " ")
                if topic_seed.strip():
                    title = f"{prefix} {topic_seed.strip()}: {subject}" if subject.lower() not in topic_seed.lower() else f"{prefix} {subject}"
            else:
                title = f"{prefix} {subject}".replace("  ", " ")
            originality = 7.2 if angle in {"Footage analysis", "Unit history", "Behind-the-scenes systems"} else 6.3
            evidence = min(9.5, source_evidence + (1.0 if official_evidence and angle in {"Timeline reconstruction", "Archival investigation", "Unit history"} else 0))
            search_score = 5.0
            # Search is deliberately neutral and labelled unmeasured until an external provider is connected.
            retention = 8.0 if angle in {"Timeline reconstruction", "Turning point analysis", "Decision analysis", "Myth checking"} else 7.0
            commercial = 5.5  # neutral editorial suitability hypothesis; not an RPM estimate.
            components = {
                "audience_interest": round(audience, 1),
                "search_opportunity": search_score,
                "originality": originality,
                "evidence_availability": round(evidence, 1),
                "footage_availability": footage,
                "production_complexity": complexity,
                "retention_potential": retention,
                "commercial_suitability": commercial,
            }
            total = (components["audience_interest"] * .20 + components["search_opportunity"] * .15 + components["originality"] * .15 + components["evidence_availability"] * .15 + components["footage_availability"] * .15 + components["retention_potential"] * .10 + components["commercial_suitability"] * .05 + (10 - components["production_complexity"]) * .05) * 10
            ideas.append({"title": title, "editorial_angle": angle, "scores": components, "total_score": round(total, 1), "search_demand_status": "not_measured", "search_score_note": "Neutral placeholder (5/10); no search-volume provider is connected.", "audience_score_note": "Editorial fit hypothesis based on the configured niche, not observed channel analytics.", "commercial_score_note": "Neutral suitability hypothesis; not a revenue or RPM prediction.", "explanation": f"Strongest fit comes from {angle.lower()}; evidence score reflects {'a saved research report and its source count' if report else 'the niche source-directory baseline'}. Verify footage at asset level and measure demand before production.", "production_recommendation": "research_candidate"})
    ideas.sort(key=lambda x: (-x["total_score"], x["title"]))
    for idx, idea in enumerate(ideas[:count], start=1):
        idea["rank"] = idx
        idea["production_recommendation"] = "shortlist" if idx <= 20 else "reserve"
        if idx <= 5: idea["production_recommendation"] = "production_candidate_pending_validation"
    return ideas[:count]


def search_web_sources(query: str, count: int = 8) -> dict:
    """Live search. Brave when a key is set, otherwise Wikipedia, which is free and needs no account."""
    key = env_key("BRAVE_SEARCH_API_KEY")
    provider = "Brave Search API" if key else "Wikipedia"
    try:
        if key:
            data = fetch_json("https://api.search.brave.com/res/v1/web/search", {"q": query, "count": min(count, 20), "safesearch": "moderate"}, {"Accept": "application/json", "X-Subscription-Token": key})
            items = [{"title": x.get("title", ""), "url": x.get("url", ""), "description": _strip_html(x.get("description", "").encode()), "publisher": urlparse(x.get("url", "")).hostname or ""} for x in data.get("web", {}).get("results", []) if x.get("url", "").startswith("https://")]
        else:
            data = fetch_json("https://en.wikipedia.org/w/api.php", {"action": "query", "format": "json", "list": "search", "srsearch": query, "srlimit": min(count, 20)})
            items = [{"title": x["title"], "url": "https://en.wikipedia.org/wiki/" + quote(x["title"].replace(" ", "_")), "description": _strip_html(x.get("snippet", "").encode()), "publisher": "en.wikipedia.org"} for x in data.get("query", {}).get("search", [])]
        note = "" if key else "Searching Wikipedia only. Set BRAVE_SEARCH_API_KEY to search the whole web."
        return {"status": "live_results", "provider": provider, "items": items, "message": note}
    except (PermanentError, RetryableError, ValueError) as exc:
        return {"status": "error", "provider": provider, "items": [], "message": f"Search failed: {exc}"}


def pageviews(title: str, months: int = 13) -> dict:
    """Monthly readers of one English Wikipedia article: a measured interest signal, not search volume."""
    from datetime import date, timedelta
    end = date.today().replace(day=1) - timedelta(days=1)
    start = date(end.year - (months // 12), end.month, 1)
    article = quote(title.strip().replace(" ", "_"), safe="")
    data = fetch_json(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{article}/monthly/{start:%Y%m%d}/{end:%Y%m%d}")
    return {"article": title, "source": "Wikimedia Pageviews", "months": [{"month": f"{x['timestamp'][:4]}-{x['timestamp'][4:6]}", "views": x["views"]} for x in data.get("items", [])]}


def youtube_competitor_search(query: str, max_results: int = 10) -> dict:
    """Live competing videos with their public view counts."""
    key = env_key("YOUTUBE_API_KEY")
    if not key:
        return {"status": "not_configured", "provider": "YouTube Data API v3", "message": "Set YOUTUBE_API_KEY to retrieve live competing videos. No competitor metrics have been invented.", "items": []}
    base = "https://www.googleapis.com/youtube/v3/"
    try:
        found = fetch_json(base + "search", {"part": "snippet", "q": query, "type": "video", "maxResults": max(1, min(max_results, 25)), "order": "relevance", "key": key}).get("items", [])
        ids = [x["id"]["videoId"] for x in found]
        stats = {x["id"]: x.get("statistics", {}) for x in fetch_json(base + "videos", {"part": "statistics", "id": ",".join(ids), "key": key}).get("items", [])} if ids else {}
        views = lambda vid: int(stats[vid]["viewCount"]) if stats.get(vid, {}).get("viewCount") else None
        items = [{"video_id": vid, "title": html.unescape(x["snippet"]["title"]), "channel": html.unescape(x["snippet"]["channelTitle"]), "published_at": x["snippet"]["publishedAt"], "view_count": views(vid), "url": "https://www.youtube.com/watch?v=" + vid, "description": x["snippet"].get("description", "")[:500]} for vid, x in zip(ids, found)]
        return {"status": "measured_api_results", "provider": "YouTube Data API v3", "items": items}
    except (PermanentError, RetryableError, ValueError) as exc:
        return {"status": "error", "provider": "YouTube Data API v3", "message": f"API request failed: {exc}", "items": []}
