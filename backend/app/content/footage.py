"""Footage discovery in open archives, conservative licence rules, and verified downloads."""
from __future__ import annotations
import html
import re
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit
from sqlalchemy.orm import Session
from app.config import settings
from app.core.job_queue import PermanentError, RetryableError, job_log
from app.core.net import env_key, fetch, fetch_json
from app.models.content import FootageCandidate
from app.models.production import MediaAsset

PROVIDERS = {
    "wikimedia": "Wikimedia Commons", "internet_archive": "Internet Archive",
    "nasa": "NASA Image and Video Library", "pexels": "Pexels",
}
EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov"}


def provider_status() -> list[dict]:
    return [{"id": k, "name": v, "available": k != "pexels" or bool(env_key("PEXELS_API_KEY")), "needs_key": k == "pexels"} for k, v in PROVIDERS.items()]


def classify(license_name: str, license_url: str = "") -> tuple[str, str, str]:
    """Return (decision, rights status, reason). Anything not clearly reusable goes to a person."""
    text = f"{license_name} {license_url}".lower()
    cc = re.search(r"\bcc[ -]by((?:[ -](?:nc|nd|sa))*)|licenses/by((?:-(?:nc|nd|sa))*)", text)
    if cc or "creativecommons.org/licenses" in text:
        terms = (cc.group(1) or cc.group(2) or "") if cc else text
        if "nc" in terms or "nd" in terms:
            return "blocked", "unverified", "The licence forbids commercial use or edits, which a monetised, edited video would break."
        if "sa" in terms:
            return "needs_review", "licensed", "Share-alike: your video may count as an adaptation that must use the same licence."
        return ("clear", "licensed", "Creative Commons Attribution. Credit is required.") if cc else ("needs_review", "unverified", "Check the licence terms.")
    if re.search(r"\bcc0\b|publicdomain/zero", text):
        return "clear", "public_domain", "Released under CC0."
    if re.search(r"public ?domain|\bpd\b|\bpd-", text):
        return "clear", "public_domain", "Marked as public domain by the archive."
    if "pexels" in text:
        return "clear", "licensed", "Pexels licence: free commercial use. Do not imply endorsement by people shown."
    if "nasa" in text:
        return "needs_review", "unverified", "NASA media is usually free to use, but some items contain third-party material, logos or people."
    return "needs_review", "unverified", "The archive gives no clear licence."


def _plain(value) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def _item(provider: str, external_id: str, title: str, page: str, download: str, thumb: str, kind: str, creator: str, license_name: str, license_url: str = "") -> dict:
    decision, status, note = classify(license_name, license_url)
    return {"provider": provider, "external_id": external_id[:300], "title": _plain(title)[:500], "page_url": page, "download_url": download, "thumbnail_url": thumb,
            "media_type": kind, "creator": _plain(creator)[:400], "license": _plain(license_name)[:300], "license_url": license_url, "rights_decision": decision, "rights_status": status, "rights_note": note}


def _wikimedia(query: str, count: int) -> list[dict]:
    data = fetch_json("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": count,
        "gsrsearch": f"{query} filetype:bitmap|video", "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata", "iiurlwidth": 1920})
    out = []
    for page in sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        info = (page.get("imageinfo") or [{}])[0]
        mime, meta = info.get("mime", ""), info.get("extmetadata") or {}
        kind = mime.split("/")[0]
        if kind not in ("image", "video") or (kind == "image" and mime not in EXTENSIONS):
            continue
        get = lambda name: (meta.get(name) or {}).get("value", "")
        out.append(_item("wikimedia", page.get("title", ""), page.get("title", "").removeprefix("File:"), info.get("descriptionurl", ""),
                         info.get("thumburl") if kind == "image" else info.get("url", ""), info.get("thumburl", ""), kind, get("Artist"), get("LicenseShortName") or get("UsageTerms"), get("LicenseUrl")))
    return out


def _internet_archive(query: str, count: int) -> list[dict]:
    words = re.sub(r"[^\w\s]", " ", query)
    data = fetch_json("https://archive.org/advancedsearch.php", {
        "q": f"({words}) AND mediatype:movies AND licenseurl:*", "fl[]": ["identifier", "title", "creator", "licenseurl"], "rows": count, "output": "json"})
    first = lambda v: v[0] if isinstance(v, list) and v else v or ""
    return [_item("internet_archive", d["identifier"], first(d.get("title")), f"https://archive.org/details/{quote(d['identifier'])}", "", f"https://archive.org/services/img/{quote(d['identifier'])}",
                  "video", first(d.get("creator")), first(d.get("licenseurl")), first(d.get("licenseurl"))) for d in (data.get("response") or {}).get("docs", []) if d.get("identifier")]


def _nasa(query: str, count: int) -> list[dict]:
    data = fetch_json("https://images-api.nasa.gov/search", {"q": query, "media_type": "image,video", "page_size": count})
    out = []
    for entry in (data.get("collection") or {}).get("items", [])[:count]:
        meta = (entry.get("data") or [{}])[0]
        nid = meta.get("nasa_id")
        if nid:
            out.append(_item("nasa", nid, meta.get("title", nid), f"https://images.nasa.gov/details/{quote(nid)}", "", (entry.get("links") or [{}])[0].get("href", ""),
                             meta.get("media_type", "image"), meta.get("secondary_creator") or meta.get("center", "NASA"), "NASA media guidelines", "https://www.nasa.gov/nasa-brand-center/images-and-media/"))
    return out


def _pexels(query: str, count: int) -> list[dict]:
    key = env_key("PEXELS_API_KEY")
    if not key:
        raise PermanentError("Pexels needs PEXELS_API_KEY in .env.")
    data = fetch_json("https://api.pexels.com/videos/search", {"query": query, "per_page": count}, {"Authorization": key})
    out = []
    for v in data.get("videos", []):
        files = sorted((f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and max(f.get("width") or 0, f.get("height") or 0) <= 1920), key=lambda f: f.get("width") or 0)
        if files:
            out.append(_item("pexels", str(v["id"]), v.get("url", "").rstrip("/").split("/")[-1].replace("-", " "), v.get("url", ""), files[-1]["link"], v.get("image", ""), "video", (v.get("user") or {}).get("name", ""), "Pexels License", "https://www.pexels.com/license/"))
    return out


SEARCH = {"wikimedia": _wikimedia, "internet_archive": _internet_archive, "nasa": _nasa, "pexels": _pexels}


def search(query: str, providers: list[str], count: int = 8) -> tuple[list[dict], list[dict]]:
    """Return (results, errors). One failing archive never hides the others."""
    found, errors = [], []
    for name in providers:
        try:
            found += SEARCH[name](query, count)
        except (PermanentError, RetryableError, ValueError) as exc:
            errors.append({"provider": PROVIDERS[name], "error": str(exc)})
    return found, errors


def candidate_dict(c: FootageCandidate) -> dict:
    return {k: getattr(c, k) for k in ("id", "project_id", "scene_index", "query", "provider", "external_id", "title", "page_url", "thumbnail_url", "media_type", "creator", "license", "license_url", "rights_decision", "rights_status", "rights_note", "selected", "asset_id")} | {"provider_name": PROVIDERS.get(c.provider, c.provider)}


def store(db: Session, items: list[dict], project_id: int | None, scene_index: int | None, query: str) -> list[FootageCandidate]:
    """Save results, reusing the row when the same item was already found for this scene."""
    rows = []
    for item in items:
        row = db.query(FootageCandidate).filter_by(provider=item["provider"], external_id=item["external_id"], project_id=project_id, scene_index=scene_index).first()
        if not row:
            row = FootageCandidate(**item, project_id=project_id, scene_index=scene_index, query=query[:300])
            db.add(row)
        rows.append(row)
    db.commit()
    return rows


def _resolve(c: FootageCandidate) -> str:
    """Find the actual media file for archives whose search results only name an item."""
    if c.download_url:
        return c.download_url
    if c.provider == "internet_archive":
        files = fetch_json(f"https://archive.org/metadata/{quote(c.external_id)}").get("files", [])
        mp4 = sorted((f for f in files if str(f.get("name", "")).lower().endswith(".mp4") and str(f.get("size", "")).isdigit()), key=lambda f: int(f["size"]))
        limit = settings.max_upload_mb * 1_000_000
        usable = [f for f in mp4 if 200_000 < int(f["size"]) <= limit]
        if usable:
            return f"https://archive.org/download/{quote(c.external_id)}/{quote(usable[0]['name'])}"
    if c.provider == "nasa":
        links = [x.get("href", "") for x in (fetch_json(f"https://images-api.nasa.gov/asset/{quote(c.external_id)}").get("collection") or {}).get("items", [])]
        for suffix in ("~large.jpg", "~medium.mp4", "~orig.jpg", "~mobile.mp4", "~orig.mp4"):
            if hit := next((x for x in links if x.endswith(suffix)), ""):
                return hit.replace("http://", "https://", 1)
    raise PermanentError(f"No usable media file was found for “{c.title}”.")


def download(db: Session, c: FootageCandidate) -> MediaAsset:
    """Download one candidate into the library. It stays unapproved until a person clears its rights."""
    from app.production.engine import MEDIA
    from app.production.service import check_media, register_asset
    if c.asset_id and (asset := db.get(MediaAsset, c.asset_id)):
        return asset
    if c.rights_decision == "blocked":
        raise PermanentError(f"“{c.title}” cannot be used: {c.rights_note}")
    url = _resolve(c)
    suffix = Path(urlsplit(url).path).suffix.lower()
    tmp = MEDIA / f"footage_{uuid.uuid4().hex[:16]}{suffix if suffix in ('.jpg', '.jpeg', '.png', '.webp', '.mp4', '.webm', '.mov', '.ogv') else ''}"
    try:
        _, content_type = fetch(url, settings.max_upload_mb * 1_000_000, to=tmp, timeout=120)
        if not tmp.suffix:
            tmp = tmp.rename(tmp.with_suffix(EXTENSIONS.get(content_type.split(";")[0].strip(), ".bin")))
        check_media(tmp, c.media_type)
        credit = " — ".join(filter(None, [c.title, c.creator, c.license, c.page_url]))
        asset = register_asset(db, c.title, tmp, c.media_type, "unverified", f"{c.license or 'No licence stated'}. {c.rights_note}", c.page_url, credit)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    c.asset_id = asset.id
    db.commit()
    job_log(f"Downloaded “{c.title}” from {PROVIDERS[c.provider]}.")
    return asset


def clear_asset(db: Session, c: FootageCandidate, approved_by: str, basis: str = "") -> None:
    """Record a person's rights decision on the downloaded asset."""
    asset = db.get(MediaAsset, c.asset_id) if c.asset_id else None
    if not asset:
        raise PermanentError(f"“{c.title}” has not been downloaded.")
    status = c.rights_status if c.rights_status in ("public_domain", "licensed", "permission_granted") else "permission_granted"
    asset.rights_status, asset.approved = status, True
    asset.rights_basis = f"{basis or c.rights_note} Licence: {c.license or 'not stated'} {c.license_url}. Approved by {approved_by}.".replace("  ", " ")
    c.rights_decision = "clear"
    db.commit()
