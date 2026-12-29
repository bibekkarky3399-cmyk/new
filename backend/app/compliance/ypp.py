"""Progress towards the YouTube Partner Program, from figures the owner enters or YouTube reports. Nothing is estimated silently."""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.job_queue import PermanentError
from app.core.secrets import redact
from app.models.publishing import MonetizationSnapshot, YouTubeChannel

CHANGE = date(2027, 2, 1)
EXPANDED = {"subscribers": 500, "uploads": 3, "hours": 3000, "shorts": 3_000_000}


def full_rule(on: date) -> dict:
    return {"subscribers": 1000, "hours": 8000, "shorts": 20_000_000} if on >= CHANGE else {"subscribers": 1000, "hours": 4000, "shorts": 10_000_000}


def _need(key: str, name: str, have, need) -> dict:
    return {"key": key, "name": name, "have": have, "need": need, "remaining": None if have is None else max(0, round(need - have, 1)), "met": have is not None and have >= need, "percent": None if have is None else min(100, round(have / need * 100, 1))}


def _tier(tier_id: str, name: str, rule: dict, now: dict, available: bool | None, note: str) -> dict:
    must = [_need("subscribers", "Subscribers", now["subscribers"], rule["subscribers"])]
    if "uploads" in rule:
        must.append(_need("uploads", "Public uploads, last 90 days", now["uploads"], rule["uploads"]))
    either = [_need("hours", "Qualified watch hours, last 365 days", now["hours"], rule["hours"]), _need("shorts", "Qualified Shorts views, last 90 days", now["shorts"], rule["shorts"])]
    return {"id": tier_id, "name": name, "available": available, "note": note, "all_of": must, "one_of": either, "numbers_met": all(x["met"] for x in must) and any(x["met"] for x in either)}


def _snapshot(db: Session) -> MonetizationSnapshot | None:
    return db.query(MonetizationSnapshot).order_by(MonetizationSnapshot.id.desc()).first()


def _pace(db: Session, latest: MonetizationSnapshot) -> dict | None:
    """Net change per week between the newest figures and older ones. Rolling windows can also shrink."""
    old = next((s for s in db.query(MonetizationSnapshot).filter(MonetizationSnapshot.channel_id == latest.channel_id, MonetizationSnapshot.id != latest.id).order_by(MonetizationSnapshot.captured_at) if (latest.captured_at - s.captured_at).days >= 7), None)
    if not old:
        return None
    weeks = (latest.captured_at - old.captured_at).total_seconds() / 604_800
    per_week = lambda a, b: round((a - b) / weeks, 1)
    return {"from": old.captured_at.date().isoformat(), "to": latest.captured_at.date().isoformat(), "subscribers": per_week(latest.subscribers, old.subscribers),
            "hours": per_week(latest.public_watch_hours_365d, old.public_watch_hours_365d), "shorts": per_week(latest.public_shorts_views_90d, old.public_shorts_views_90d)}


def _scenarios(tier: dict, pace: dict | None, today: date) -> list[dict]:
    out = []
    for name, times in (("At the current pace", 1), ("At twice the current pace", 2)):
        if not pace:
            break
        def weeks(x):
            if x["met"]:
                return 0
            rate = pace.get(x["key"], 0) * times
            return x["remaining"] / rate if rate > 0 and x["remaining"] is not None else None
        subs, routes = weeks(tier["all_of"][0]), [w for x in tier["one_of"] if (w := weeks(x)) is not None]
        reach = max(subs, min(routes)) if subs is not None and routes else None
        out.append({"name": name, "weeks": None if reach is None else round(reach, 1), "date": (today + timedelta(weeks=reach)).isoformat() if reach is not None and reach < 520 else None,
                    "note": "" if reach is not None else "The figures are not growing at this pace, so no date can be given."})
    for days in (90, 180, 365):
        w = days / 7
        need = {x["key"]: round((x["remaining"] or 0) / w, 1) for x in [tier["all_of"][0], *tier["one_of"]]}
        out.append({"name": f"To arrive in {days} days", "weeks": round(w, 1), "date": (today + timedelta(days=days)).isoformat(), "per_week": need, "note": "Needs the subscribers, and either the hours or the Shorts views."})
    return out


def tracker(db: Session, today: date | None = None) -> dict:
    from app.publishing.routes import EXPANDED_YPP_COUNTRIES
    today, own = today or date.today(), app_settings.read("compliance")
    s = _snapshot(db)
    details = dict(s.details_json or {}) if s else {}
    country = (s.channel_country if s and s.channel_country else own.country).upper()
    now = {"subscribers": s.subscribers if s else None, "hours": s.public_watch_hours_365d if s else None, "shorts": s.public_shorts_views_90d if s else None, "uploads": s.public_uploads_90d if s else None}
    expanded = own.expanded_tier_available if own.expanded_tier_available is not None else (country in EXPANDED_YPP_COUNTRIES if country else None)
    why = "Set by you under Compliance settings." if own.expanded_tier_available is not None else ("Nepal is not on the published list of countries for this tier. Plan for the full programme instead." if country == "NP" else f"{country or 'No country'}: from the list stored in this app. Confirm it on the official page.")
    tiers = [_tier("full", "Ad revenue (full Partner Program)", full_rule(today), now, True if country in ("", "NP") or country in EXPANDED_YPP_COUNTRIES else None, "Nepal is reported to be on the standard list. Confirm in YouTube Studio, Earn." if country == "NP" else "Confirm in YouTube Studio, Earn.")]
    if today < CHANGE:
        tiers.append(_tier("full_2027", "Ad revenue, for applications from 1 February 2027", full_rule(CHANGE), now, True, f"{(CHANGE - today).days} days until YouTube's published thresholds rise for new applicants."))
    tiers.append(_tier("expanded", "Fan funding and Shopping (expanded tier)", EXPANDED, now, expanded, why))
    account = [{"key": k, "name": n, "value": details.get(k), "ok": None if details.get(k) is None else (details[k] == 0 if k == "strikes" else bool(details[k])), "note": note} for k, n, note in (
        ("strikes", "Active Community Guidelines strikes", "Enter 0 when YouTube Studio shows none."), ("two_step", "2-Step Verification is on", "YouTube does not share this with apps."),
        ("advanced_features", "Access to advanced features", "YouTube Studio, Settings, Channel, Feature eligibility."), ("adsense_linked", "AdSense for YouTube is linked", "Linked during or after the application."), ("terms_accepted", "Latest monetization terms accepted", "Members must accept updated terms in Studio."))]
    accepted = bool(s and s.ypp_status == "accepted")
    target = tiers[0]
    blockers = [] if s else ["Enter your channel's figures first."]
    if s:
        blockers += [f"{x['name']}: {x['remaining']:,.0f} more needed" for x in target["all_of"] if not x["met"]]
        if not any(x["met"] for x in target["one_of"]):
            blockers.append(" or ".join(f"{x['remaining']:,.0f} more {'watch hours' if x['key'] == 'hours' else 'Shorts views'}" for x in target["one_of"]))
        blockers += [f"{a['name']}: {'not confirmed' if a['ok'] is None else 'no'}" for a in account if not a["ok"] and a["key"] in ("strikes", "two_step", "advanced_features")]
    features = [{"name": n, "tier": t, "numbers_met": next(x["numbers_met"] for x in tiers if x["id"] == t), "note": note} for n, t, note in (
        ("Watch-page ads", "full", ""), ("Shorts ad revenue", "full", "From 1 February 2027 members also need 10 million qualified Shorts views in the last 90 days for this income."), ("YouTube Premium revenue", "full", ""),
        ("Channel memberships", "expanded", "Also depends on country, age and policy."), ("Supers", "expanded", "Also depends on country and live or comment features."), ("Shopping", "expanded", "Your own shop. The affiliate programme has separate rules."))]
    return {"country": country, "has_data": bool(s), "ypp_status": s.ypp_status if s else "unknown", "accepted": accepted, "verified_in_studio": bool(s and s.verified_in_studio), "captured_at": s.captured_at.isoformat() if s else None,
            "figures_source": details.get("source", "Entered by you") if s else "", "source_notes": details.get("notes", []), "windows": {"hours": [(today - timedelta(days=365)).isoformat(), today.isoformat()], "shorts": [(today - timedelta(days=90)).isoformat(), today.isoformat()]},
            "tiers": tiers, "features": features, "account": account, "blockers": [] if accepted else blockers, "ready_to_apply": bool(s and not accepted and not blockers), "pace": (pace := _pace(db, s) if s else None), "scenarios": _scenarios(target, pace, today) if s and not accepted else [],
            "history": [{"at": x.captured_at.isoformat(), "subscribers": x.subscribers, "hours": x.public_watch_hours_365d, "shorts": x.public_shorts_views_90d} for x in db.query(MonetizationSnapshot).order_by(MonetizationSnapshot.id.desc()).limit(60)],
            "note": "These are signals from the figures above, not a decision. YouTube counts only qualified public views, leaves out paid advertising and Shorts-feed watch time, and reviews every application by hand. The Earn page in YouTube Studio is the authority."}


def fetch_figures(db: Session) -> dict:
    """Read what YouTube shares. Shorts, live and long videos are separated, and views from paid advertising are taken out where the API allows it."""
    from app.publishing import routes as pub
    channel = db.query(YouTubeChannel).filter_by(connected=True).first()
    if not channel:
        raise PermanentError("Connect your YouTube channel first, or enter the figures by hand.")
    creds, today, notes = pub._credentials(channel, db), date.today(), []
    _, _, build, _ = pub._load_google()
    try:
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        api = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        item = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()["items"][0]
    except Exception as exc:
        raise PermanentError(f"YouTube did not return the channel figures: {redact(str(exc))[:200]}") from exc

    def report(start: date, metrics: str, dimensions: str, filters: str = "") -> list[dict]:
        res = api.reports().query(ids="channel==MINE", startDate=start.isoformat(), endDate=today.isoformat(), metrics=metrics, dimensions=dimensions, **({"filters": filters} if filters else {})).execute()
        return [dict(zip([h["name"] for h in res.get("columnHeaders", [])], row)) for row in res.get("rows", [])]

    def by_type(start: date) -> dict[str, dict]:
        return {str(r["creatorContentType"]).upper().replace("_", ""): r for r in report(start, "views,estimatedMinutesWatched", "creatorContentType")}

    def paid(start: date, kinds: str, field: str) -> float:
        rows = report(start, "views,estimatedMinutesWatched", "insightTrafficSourceType", f"creatorContentType=={kinds}")
        return sum(float(r[field]) for r in rows if str(r["insightTrafficSourceType"]).upper() == "ADVERTISING")

    try:
        year, quarter = by_type(today - timedelta(days=365)), by_type(today - timedelta(days=90))
    except Exception as exc:
        raise PermanentError(f"YouTube Analytics did not return watch time by content type: {redact(str(exc))[:200]}") from exc
    minutes = sum(float(r["estimatedMinutesWatched"]) for k, r in year.items() if k in ("VIDEOONDEMAND", "LIVESTREAM"))
    shorts = int(float(quarter.get("SHORTS", {}).get("views", 0)))
    try:
        # The filter uses the spelling YouTube itself returned, which differs between API versions.
        minutes -= sum(paid(today - timedelta(days=365), r["creatorContentType"], "estimatedMinutesWatched") for k, r in year.items() if k in ("VIDEOONDEMAND", "LIVESTREAM"))
        if "SHORTS" in quarter:
            shorts -= int(paid(today - timedelta(days=90), quarter["SHORTS"]["creatorContentType"], "views"))
    except Exception:
        notes.append("YouTube did not separate paid advertising, so paid views may be included. Subtract them yourself if you ran ads.")
    notes.append("Private, deleted and unlisted videos may still be counted here. YouTube Studio's Earn page excludes them.")
    uploads = 0
    try:
        listed = yt.playlistItems().list(part="contentDetails", playlistId=item["contentDetails"]["relatedPlaylists"]["uploads"], maxResults=50).execute().get("items", [])
        ids = [x["contentDetails"]["videoId"] for x in listed if x["contentDetails"].get("videoPublishedAt", "")[:10] >= (today - timedelta(days=90)).isoformat()]
        if ids:
            uploads = sum(v["status"]["privacyStatus"] == "public" for v in yt.videos().list(part="status", id=",".join(ids)).execute().get("items", []))
    except Exception:
        notes.append("Public uploads could not be counted.")
    if item["statistics"].get("hiddenSubscriberCount"):
        notes.append("The subscriber count is hidden on this channel, so it may be out of date.")
    last = _snapshot(db)
    keep = {k: v for k, v in (last.details_json or {}).items() if k in ("strikes", "two_step", "advanced_features", "adsense_linked", "terms_accepted")} if last else {}
    row = MonetizationSnapshot(channel_id=channel.channel_id, channel_country=str(item["snippet"].get("country") or (last.channel_country if last else "") or app_settings.read("compliance").country).upper()[:2], subscribers=int(item["statistics"].get("subscriberCount", 0)),
                               public_watch_hours_365d=round(max(0, minutes) / 60, 1), public_shorts_views_90d=max(0, shorts), public_uploads_90d=uploads, ypp_status=last.ypp_status if last else "unknown", details_json={**keep, "source": "YouTube Data and Analytics APIs", "notes": notes}, captured_at=datetime.now(timezone.utc))
    db.add(row)
    db.commit()
    return tracker(db)
