"""What each platform accepts, with where and when that was checked.

`official` is False when only secondary sources were found. The owner can correct every limit in the app.
`pays` describes the platform's own programme. It is information, not a statement that a channel qualifies.
"""
from app.core import app_settings

CHECKED = "2026-12-28"
PLATFORMS: dict[str, dict] = {
    "youtube": {"name": "YouTube video", "format": "landscape", "max_seconds": 43_200, "caption_chars": 5000, "hashtags": 3, "hosts": ["youtube.com", "youtu.be"], "posting": "app", "official": True,
                "note": "Videos over 15 minutes need a verified YouTube account.",
                "pays": "Ad revenue through the YouTube Partner Program. Mass-produced or repetitive videos are not eligible and can remove a channel from the programme.", "link": "https://support.google.com/youtube/answer/1311392"},
    "youtube_shorts": {"name": "YouTube Shorts", "format": "vertical", "max_seconds": 180, "caption_chars": 5000, "hashtags": 3, "hosts": ["youtube.com", "youtu.be"], "posting": "app", "official": True,
                       "note": "Vertical or square videos up to three minutes are treated as Shorts.",
                       "pays": "Shorts revenue sharing through the YouTube Partner Program. The same rules on repetitive content apply.", "link": "https://support.google.com/youtube/answer/15424877"},
    "tiktok": {"name": "TikTok", "format": "vertical", "max_seconds": 600, "caption_chars": 2200, "hashtags": 5, "hosts": ["tiktok.com"], "posting": "manual", "official": False,
               "note": "Longer uploads and captions may be possible in the TikTok app. Sources disagree, so the lower limits are used.",
               "pays": "Creator Rewards Program: reported to need 10,000 followers, 100,000 views in 30 days, original videos over one minute and an account in a supported country.", "link": "https://newsroom.tiktok.com/introducing-the-new-creator-rewards-program?lang=en"},
    "instagram": {"name": "Instagram Reels", "format": "vertical", "max_seconds": 180, "caption_chars": 2200, "hashtags": 5, "hosts": ["instagram.com"], "posting": "manual", "official": False,
                  "note": "Longer reels exist, but only reels up to three minutes are reported to reach people who do not follow you.",
                  "pays": "No open revenue-sharing programme was confirmed. Creators mostly earn through sponsorship here.", "link": "https://buffer.com/resources/instagram-reels-length"},
    "facebook": {"name": "Facebook Reels", "format": "vertical", "max_seconds": 180, "caption_chars": 2200, "hashtags": 5, "hosts": ["facebook.com", "fb.watch"], "posting": "manual", "official": False,
                 "note": "No official limits were confirmed, so the Instagram limits are used.",
                 "pays": "Facebook Content Monetization: reported to be by invitation.", "link": "https://about.fb.com/news/2026/03/creator-fast-track-grow-your-audience-earn-money-on-facebook/"},
    "x": {"name": "X", "format": "landscape", "max_seconds": 140, "caption_chars": 280, "hashtags": 2, "hosts": ["x.com", "twitter.com"], "posting": "manual", "official": False,
          "note": "These are the reported limits of a free account. Premium accounts have higher ones.",
          "pays": "Original Content Rewards replaced revenue sharing in September 2026. X decides who is admitted.", "link": "https://help.x.com/en/using-x/original-content-rewards"},
}


def spec(platform: str) -> dict:
    own = app_settings.read("platforms").limits.get(platform)
    return {"id": platform, **PLATFORMS[platform], **(own.model_dump() if own else {}), "edited": bool(own), "checked": CHECKED}
