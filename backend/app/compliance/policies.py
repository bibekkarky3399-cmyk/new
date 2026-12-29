"""A dated library of the official YouTube policies this app relies on.

Every rule names its official page, when it was last confirmed, and how. `watch` holds wording that the page is
expected to contain; when a check no longer finds it, or the page text changes, the owner is told to read it again.
Nothing here changes a rule by itself: a person confirms what a changed page means.
"""
from __future__ import annotations
import difflib
import hashlib
import html
import re
from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.job_queue import PermanentError, RetryableError, enqueue_job, job_log, register_handler
from app.core.net import fetch
from app.database.session import SessionLocal
from app.models.control import PolicyCheck

REVIEWED = "2026-12-29"
HOW = "Read through a web search of the official page on 29 December 2026. Open the page to confirm it."
HELP = "https://support.google.com/youtube/answer/"

POLICIES: list[dict] = [
    {"key": "ypp_overview", "name": "YouTube Partner Program: eligibility", "url": f"{HELP}72851?hl=en", "watch": ["1,000 subscribers", "4,000", "10 million"],
     "rules": ["Ad revenue needs 1,000 subscribers and either 4,000 valid public watch hours in 12 months or 10 million valid public Shorts views in 90 days.",
               "Watch time from the Shorts feed does not count towards the watch-hour threshold.",
               "The channel needs no active Community Guidelines strikes, 2-Step Verification, access to advanced features and one AdSense for YouTube account.",
               "Reaching the numbers starts a review. It does not guarantee acceptance."]},
    {"key": "ypp_changes", "name": "Partner Program changes from 1 February 2027", "url": f"{HELP}12843009?hl=en", "watch": ["February 1, 2027", "8,000", "20"],
     "rules": ["From 1 February 2027 new applicants need 1,000 subscribers and either 8,000 qualified watch hours in 365 days or 20 million qualified Shorts views in 90 days.",
               "Channels already in the programme keep their status.",
               "The entry point for fan funding and Shopping stays at 500 subscribers with 3,000 hours or 3 million Shorts views.",
               "Members must stay active: 1,000 qualified hours in 365 days, 1 million qualified Shorts views in 90 days, or 2 long videos or 5 Shorts every 90 days."]},
    {"key": "ypp_expanded", "name": "Expanded Partner Program and its countries", "url": f"{HELP}13429240?hl=en", "watch": ["500 subscribers", "3,000"],
     "rules": ["Fan funding and Shopping open at 500 subscribers with 3 public uploads in 90 days and either 3,000 watch hours in 12 months or 3 million Shorts views in 90 days.",
               "This tier exists only in listed countries. Nepal was not on the published list when it was last read."]},
    {"key": "ypp_countries", "name": "Partner Program: available countries", "url": f"{HELP}7101720?hl=en", "watch": ["Nepal"],
     "rules": ["Nepal is reported to be on the list of countries where creators can join the standard programme."]},
    {"key": "monetize_choices", "name": "Choosing how to monetize", "url": f"{HELP}94522?hl=en", "watch": ["monetiz"],
     "rules": ["Each earning feature has its own terms, eligibility and settings after a channel is accepted."]},
    {"key": "channel_monetization", "name": "Channel monetization policies: inauthentic and reused content", "url": f"{HELP}1311392?hl=en", "watch": ["inauthentic", "reused"],
     "rules": ["Mass-produced or repetitive content is not eligible, for example slideshows or templated stories with little narrative, commentary or educational value.",
               "Reused clips need significant original commentary, substantive modification, or educational or entertainment value.",
               "Using AI does not by itself make a video ineligible.",
               "Reviewers look at the channel as a whole, so many weak videos can affect all of them."]},
    {"key": "advertiser_friendly", "name": "Advertiser-friendly content guidelines", "url": f"{HELP}6162278?hl=en", "watch": ["language", "violence", "sensitive events"],
     "rules": ["Categories: inappropriate language, violence, adult content, shocking content, harmful acts and unreliable content, hateful content, drugs, firearms, controversial issues, sensitive events, dishonest behaviour, inappropriate content for families, incendiary content and tobacco.",
               "Each category has examples with full, limited or no ad revenue. The title and thumbnail are judged too."]},
    {"key": "synthetic_content", "name": "Disclosing altered or synthetic content", "url": f"{HELP}14328491?hl=en", "watch": ["realistic", "disclos"],
     "rules": ["Disclose realistic content that makes a real person appear to say or do something they did not, alters footage of a real event or place, or shows a realistic scene that did not happen.",
               "Clearly unrealistic animation, colour changes and help with scripts or ideas do not need the label.",
               "Disclosing does not reduce the audience or the ability to earn. Repeatedly not disclosing can."]},
]
BY_KEY = {p["key"]: p for p in POLICIES}


def _text(raw: bytes) -> str:
    page = raw.decode("utf-8", "replace")
    page = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", page)
    if found := re.search(r"(?is)<article\b.*?</article>", page):
        page = found.group(0)
    page = re.sub(r"(?i)</(p|li|h\d|tr|div)>|<br\s*/?>", "\n", page)
    return "\n".join(line for x in html.unescape(re.sub(r"<[^>]+>", " ", page)).splitlines() if len(line := " ".join(x.split())) > 25)


def check(db: Session, key: str) -> PolicyCheck:
    """Read one official page and compare it with the last reading."""
    policy = BY_KEY[key]
    row = db.get(PolicyCheck, key) or PolicyCheck(key=key, content_hash="", excerpt="")
    now = datetime.now(timezone.utc)
    try:
        body, _ = fetch(policy["url"], 4_000_000)
        text = _text(body)
        if len(text) < 400:
            raise PermanentError("The page had no readable policy text.")
    except (PermanentError, RetryableError) as exc:
        row.ok, row.message = False, f"The page could not be read: {exc}"
        row.checked_at = now
        db.merge(row)
        db.commit()
        return db.get(PolicyCheck, key)
    digest = hashlib.sha256(text.encode()).hexdigest()
    missing = [w for w in policy["watch"] if w.lower() not in text.lower()]
    row.message = "The page still contains the wording these rules depend on."
    if row.content_hash and row.content_hash != digest:
        added = [x[2:] for x in difflib.ndiff(row.excerpt.splitlines(), text.splitlines()) if x.startswith("+ ")]
        row.changed_at, row.confirmed_at = now, None
        row.message = "The page changed since it was last read. New text: " + (" / ".join(added)[:900] or "only removals")
    if missing:
        row.changed_at, row.confirmed_at = row.changed_at or now, None
        row.message = f"Expected wording is missing: {', '.join(missing)}. The rule may have changed."
    row.ok, row.content_hash, row.excerpt, row.checked_at = not missing, digest, text[:60_000], now
    db.merge(row)
    db.commit()
    return db.get(PolicyCheck, key)


def view(db: Session) -> list[dict]:
    rows = {r.key: r for r in db.query(PolicyCheck)}
    iso = lambda d: d.isoformat() + ("" if d.tzinfo else "+00:00") if d else None
    out = []
    for p in POLICIES:
        r = rows.get(p["key"])
        changed = bool(r and r.changed_at and not r.confirmed_at)
        out.append({**{k: p[k] for k in ("key", "name", "url", "rules")}, "reviewed": REVIEWED, "source": HOW, "checked_at": iso(r.checked_at) if r else None, "confirmed_at": iso(r.confirmed_at) if r else None,
                    "state": "changed" if changed else "unread" if not r else "current" if r.ok else "unreachable", "message": r.message if r else "This page has not been checked from this computer yet."})
    return out


def confirm(db: Session, key: str) -> None:
    row = db.get(PolicyCheck, key)
    if key not in BY_KEY:
        raise PermanentError("Unknown policy.")
    if not row:
        row = PolicyCheck(key=key, message="Confirmed by the owner without an automatic reading.")
        db.add(row)
    row.confirmed_at, row.ok = datetime.now(timezone.utc), True
    db.commit()


def check_all(payload: dict | None = None) -> dict:
    from app.system.notify import notify
    changed, failed = [], []
    with SessionLocal() as db:
        for p in POLICIES:
            before = db.get(PolicyCheck, p["key"])
            was_open = bool(before and before.changed_at and not before.confirmed_at)
            row = check(db, p["key"])
            job_log(f"{p['name']}: {row.message}", "info" if row.ok else "warning")
            if row.changed_at and not row.confirmed_at and not was_open:
                changed.append(p["name"])
            if not row.ok and "could not be read" in row.message:
                failed.append(p["name"])
    if changed:
        notify("action", "YouTube policy pages changed", f"Read and confirm: {'; '.join(changed)}", "Compliance")
    return {"checked": len(POLICIES), "changed": changed, "unreadable": failed}


register_handler("policy_check", check_all, lane="general")


def due(db: Session) -> bool:
    days = app_settings.read("compliance").policy_check_days
    last = max((r.checked_at.replace(tzinfo=timezone.utc) for r in db.query(PolicyCheck) if r.checked_at), default=None)
    return bool(days) and (last is None or datetime.now(timezone.utc) - last > timedelta(days=days))


def auto_check() -> None:
    with SessionLocal() as db:
        if due(db):
            enqueue_job(db, "policy_check", {}, max_attempts=1, idempotency_key="policy_check")


def stale(db: Session, today: date | None = None) -> list[str]:
    """Rules nobody has confirmed for a long time, by reading or by hand."""
    today, rows = today or date.today(), {r.key: r for r in db.query(PolicyCheck)}
    out = []
    for p in POLICIES:
        r = rows.get(p["key"])
        dates = [date.fromisoformat(REVIEWED), *(d.date() for d in ((r.checked_at if r and r.ok else None), r and r.confirmed_at) if d)]
        if (today - max(dates)).days > 90:
            out.append(p["name"])
    return out
