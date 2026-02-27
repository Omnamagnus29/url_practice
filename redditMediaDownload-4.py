"""
Reddit Media Monitor & Auto-Downloader
========================================
Monitors one or more subreddits OR user profiles for new posts and automatically
downloads both images and videos.

Uses:
  - yt-dlp    -> videos (Reddit-hosted, YouTube, Streamable, RedGifs, etc.)
  - gallery-dl -> images (Reddit galleries, Imgur albums, etc.)

Requirements:
    pip install yt-dlp gallery-dl requests

Usage:
    1. Edit the CONFIG section below with your preferences.
    2. Run:  python reddit_media_monitor.py
    3. Press Ctrl+C to stop monitoring.

CLI Examples:
    python reddit_media_monitor.py
    python reddit_media_monitor.py --once
    python reddit_media_monitor.py --subreddits r/earthporn u/some_user --interval 120
    python reddit_media_monitor.py --debug --once

Output folder structure:
    reddit_downloads/
      TittyDrop/
        videos/
        images/
      u_someusername/
        videos/
        images/
"""

import os
import sys
import json
import time
import logging
import argparse
import subprocess
import requests
import yt_dlp
from pathlib import Path

# ─────────────────────────────────────────────
# CONFIG — Edit these to your liking
# ─────────────────────────────────────────────
CONFIG = {
    # Use "r/name" for subreddits, "u/name" for user profiles
    "subreddits": [
        "r/2busty2hide",
        "r/AlloftheOrgasms",
        "r/tscum",
        "r/TgirlsCum",
        "r/TittyDrop",
        "r/upherbutt",
        "r/LaBeauteFeminine",
        "r/JustWalkAway",
        "r/fitgirls",
        "r/DildoRide",
        "r/Pee",
        "r/WhyEvenWearAnything",
        "r/Phatasswhitegirls",
        "r/obsf",
        "r/HairyPussy",
        "r/Nofans",
        "r/grool",
        "u/No_Delivery8982",
        "u/LarnaNSFW",
        "u/diet_marshmallow",
        "u/PetiteBlondeMel",
        "u/bodyliketeen",
        "u/SensualEcho",
        "u/Wonderful_Place_9465",
        "u/thenataliamoon",
        "u/KatyCope19",
        "u/no_face_babyy",
        "u/H3lenBike",
        "u/Rinnkuun",
        "u/X29771628",
        "u/strohbeeren",
        "u/Lis-Kiss",
        "u/ihavetheanswerman",
        "u/softlanne",
        "u/Ymolillel",
        "u/GlamBabe69",
        "u/ScarlettOceeanOF",
    ],

    # Polling
    "poll_interval": 300,
    "posts_per_check": 25,
    "sort": "new",              # "new", "hot", "rising", "top"

    # What to download: "all", "videos", or "images"
    "media_type": "all",

    # Filtering
    "max_video_duration": 600,  # seconds (None = no limit)
    "min_score": 0,
    "skip_nsfw": False,

    # Output
    "output_dir": "/Users/OmnaMagnus/Desktop/reddit_downloads",
    "organize_by_subreddit": True,
    "organize_by_media_type": True,

    # Video settings (yt-dlp)
    "video_format": "bestvideo+bestaudio/best",
    "video_merge_format": "mp4",
    "video_retries": 5,
    "video_sleep_interval": 2,

    # Browser cookies — None to disable, or "chrome", "firefox", "safari"
    "cookies_browser": "chrome",

    # History tracking
    "history_file": "./reddit_download_history.json",
    "max_history_size": 20000,

    # Debug mode — logs every post's classification and skip reason
    "debug": False,
}

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "RedditMediaMonitor/2.0 (by /u/YourUsername)"
}

# ─────────────────────────────────────────────
# Known domains for classification
# ─────────────────────────────────────────────
VIDEO_DOMAINS = [
    "v.redd.it", "youtube.com", "youtu.be", "streamable.com",
    "redgifs.com", "gfycat.com", "twitch.tv", "vimeo.com",
    "dailymotion.com", "tiktok.com",
]

IMAGE_DOMAINS = [
    "i.redd.it", "i.imgur.com", "imgur.com", "flickr.com",
    "deviantart.com", "artstation.com", "pximg.net",
]

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg")


# ─────────────────────────────────────────────
# HISTORY
# ─────────────────────────────────────────────
def load_history(path: str) -> set:
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                return set(json.load(f))
        except (json.JSONDecodeError, IOError):
            log.warning("Could not read history file; starting fresh.")
    return set()


def save_history(path: str, history: set, max_size: int):
    history_list = list(history)
    if len(history_list) > max_size:
        history_list = history_list[-max_size:]
    with open(path, "w") as f:
        json.dump(history_list, f)


# ─────────────────────────────────────────────
# REDGIFS AUTH TOKEN
# ─────────────────────────────────────────────
_redgifs_token = None
_redgifs_token_expiry = 0.0


def get_redgifs_token():
    """
    Fetch a temporary anonymous Bearer token from the RedGifs API.
    Cached for 23h. No account needed.
    """
    global _redgifs_token, _redgifs_token_expiry

    if _redgifs_token and time.time() < _redgifs_token_expiry:
        return _redgifs_token

    try:
        resp = requests.get(
            "https://api.redgifs.com/v2/auth/temporary",
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.redgifs.com/",
                "Origin": "https://www.redgifs.com",
            },
            timeout=(10, 10),
        )
        resp.raise_for_status()
        token = resp.json().get("token")
        if token:
            _redgifs_token = token
            _redgifs_token_expiry = time.time() + (23 * 3600)
            log.info("    + RedGifs token acquired.")
            return token
        else:
            log.warning("    ! RedGifs token response had no token field.")
    except Exception as e:
        log.warning(f"    ! Could not get RedGifs token: {e}")

    return None


def resolve_redgifs_url(page_url: str, token: str):
    """
    Given a RedGifs watch page URL, hit the RedGifs API to get the direct
    .mp4 URL. Returns HD url, SD fallback, or None on failure.
    """
    try:
        gif_id = page_url.rstrip("/").split("/")[-1].split("?")[0].lower()
        log.info(f"    -> Resolving RedGifs ID: {gif_id}")

        api_resp = requests.get(
            f"https://api.redgifs.com/v2/gifs/{gif_id}",
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.redgifs.com/",
                "Origin": "https://www.redgifs.com",
            },
            timeout=(10, 10),
        )
        api_resp.raise_for_status()
        data = api_resp.json()
        urls = data.get("gif", {}).get("urls", {})

        direct = urls.get("hd") or urls.get("sd") or urls.get("gif")
        if direct:
            log.info(f"    -> Resolved direct URL: {direct[:80]}")
            return direct
        else:
            log.warning(f"    ! RedGifs API returned no URLs for {gif_id}: {data}")
            return None

    except Exception as e:
        log.warning(f"    ! RedGifs URL resolve failed: {e}")
        return None


def download_redgifs_direct(direct_url: str, title: str, out_dir: str, token: str) -> bool:
    """
    Download a RedGifs .mp4 directly using requests with the Bearer token.
    More reliable than going through yt-dlp for RedGifs.
    """
    try:
        headers = {
            "Authorization": f"Bearer {token}",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.redgifs.com/",
        }

        resp = requests.get(direct_url, headers=headers, stream=True, timeout=(10, 60))
        resp.raise_for_status()

        safe_title = "".join(
            c if c.isalnum() or c in " ._-()" else "_"
            for c in title
        )[:80].strip()

        filename = f"{safe_title}.mp4"
        filepath = os.path.join(out_dir, filename)

        if os.path.exists(filepath):
            log.info(f"    -> Already exists, skipping: {filename}")
            return True

        with open(filepath, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                f.write(chunk)

        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        log.info(f"    + RedGifs saved: {filename} ({size_mb:.1f} MB)")
        return True

    except Exception as e:
        log.error(f"    ! RedGifs direct download failed: {e}")
        return False


# ─────────────────────────────────────────────
# REDDIT API
# ─────────────────────────────────────────────

# Status codes that mean the user/sub genuinely doesn't exist —
# don't bother falling back to gallery-dl for these.
_DEAD_STATUS_CODES = {404, 403, 410}


def fetch_posts(source: str, sort: str, limit: int):
    """
    Fetch posts from a subreddit (r/name) or user profile (u/name).
    Returns (posts_list, status_code).
    status_code is None on success, or the HTTP status int on failure.

    NOTE: Reddit's public API silently hides NSFW posts on user profiles
    when not authenticated. If a u/ source returns 0 posts with status 200,
    the script automatically falls back to a gallery-dl bulk scrape.
    """
    if source.startswith("u/"):
        username = source[2:]
        url = f"https://www.reddit.com/user/{username}/submitted.json"
    else:
        subreddit = source.lstrip("r/")
        url = f"https://www.reddit.com/r/{subreddit}/{sort}.json"

    params = {"limit": limit, "raw_json": 1}
    try:
        # Use a tuple for timeout: (connect_timeout, read_timeout)
        # This prevents hung connections from blocking for hours.
        resp = requests.get(url, headers=HEADERS, params=params, timeout=(10, 20))
        resp.raise_for_status()
        data = resp.json()
        posts = data.get("data", {}).get("children", [])
        log.info(f"  -> API returned {len(posts)} post(s) from {source}")
        return posts, None
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        log.error(f"Failed to fetch {source}: HTTP {status}")
        return [], status
    except requests.RequestException as e:
        log.error(f"Failed to fetch {source}: {e}")
        return [], None


# ─────────────────────────────────────────────
# USER PROFILE FALLBACK (gallery-dl bulk scrape)
# ─────────────────────────────────────────────
def download_user_profile_bulk(username: str, config: dict) -> bool:
    """
    Bulk-scrape a Reddit user profile with gallery-dl directly.
    Bypasses Reddit API's NSFW restriction by using browser cookies.
    Saves to reddit_downloads/u_username/
    """
    profile_url = f"https://www.reddit.com/user/{username}/submitted/"
    out_dir = os.path.join(config["output_dir"], f"u_{username}")
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    log.info(f"  -> Falling back to gallery-dl bulk scrape of u/{username}...")
    log.info(f"     Output dir: {out_dir}")

    cmd = [
        sys.executable, "-m", "gallery_dl",
        "--dest", out_dir,
        "--no-mtime",
        # Note: --skip is not supported in all gallery-dl versions, omitted intentionally
    ]

    if config.get("cookies_browser"):
        cmd.extend(["--cookies-from-browser", config["cookies_browser"]])

    if config.get("debug"):
        cmd.append("--verbose")

    cmd.append(profile_url)

    log.info(f"     Running: {' '.join(cmd)}")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            log.info(f"  + gallery-dl bulk scrape of u/{username} complete.")
            return True
        else:
            stderr = result.stderr.strip()
            if stderr:
                log.warning(f"  ! gallery-dl stderr: {stderr[:400]}")
            return False
    except subprocess.TimeoutExpired:
        log.error(f"  ! gallery-dl timed out scraping u/{username}.")
        return False
    except Exception as e:
        log.error(f"  ! gallery-dl bulk scrape error: {e}")
        return False


# ─────────────────────────────────────────────
# POST CLASSIFICATION
# ─────────────────────────────────────────────
class MediaType:
    VIDEO = "video"
    IMAGE = "image"
    GALLERY = "gallery"
    UNKNOWN = "unknown"


def classify_post(post_data: dict) -> str:
    url = post_data.get("url", "")
    hint = post_data.get("post_hint", "")

    if post_data.get("is_gallery"):
        return MediaType.GALLERY
    if post_data.get("is_video"):
        return MediaType.VIDEO
    if hint == "hosted:video":
        return MediaType.VIDEO
    if any(domain in url for domain in VIDEO_DOMAINS):
        return MediaType.VIDEO
    if hint in ("image", "link"):
        if any(url.lower().endswith(ext) for ext in IMAGE_EXTENSIONS):
            return MediaType.IMAGE
    if any(domain in url for domain in IMAGE_DOMAINS):
        return MediaType.IMAGE
    if any(url.lower().endswith(ext) for ext in IMAGE_EXTENSIONS):
        return MediaType.IMAGE
    if "imgur.com" in url:
        return MediaType.IMAGE

    return MediaType.UNKNOWN


def should_download(post_data: dict, config: dict):
    """Returns (True, '') or (False, reason_string)."""
    if config["skip_nsfw"] and post_data.get("over_18", False):
        return False, "NSFW skipped (skip_nsfw=True)"
    if post_data.get("score", 0) < config["min_score"]:
        return False, f"score {post_data.get('score', 0)} below min_score {config['min_score']}"
    return True, ""


# ─────────────────────────────────────────────
# OUTPUT PATH HELPERS
# ─────────────────────────────────────────────
def get_output_dir(label: str, media_type: str, config: dict) -> str:
    # Sanitize label for use as folder name (e.g. "u/name" -> "u_name")
    safe_label = label.replace("/", "_")
    parts = [config["output_dir"]]
    if config["organize_by_subreddit"]:
        parts.append(safe_label)
    if config["organize_by_media_type"]:
        parts.append("videos" if media_type == MediaType.VIDEO else "images")
    path = os.path.join(*parts)
    Path(path).mkdir(parents=True, exist_ok=True)
    return path


# ─────────────────────────────────────────────
# VIDEO DOWNLOADER (yt-dlp)
# ─────────────────────────────────────────────
def download_video(url: str, title: str, label: str, config: dict) -> bool:
    out_dir = get_output_dir(label, MediaType.VIDEO, config)
    is_redgifs = "redgifs.com" in url

    # RedGifs: resolve direct .mp4 and download without yt-dlp to avoid 403s
    if is_redgifs:
        token = get_redgifs_token()
        if token:
            direct_url = resolve_redgifs_url(url, token)
            if direct_url:
                success = download_redgifs_direct(direct_url, title, out_dir, token)
                time.sleep(3)
                return success
            else:
                log.warning("    ! Could not resolve RedGifs URL, falling back to yt-dlp.")
        else:
            log.warning("    ! No RedGifs token, falling back to yt-dlp.")

    # All other video sites: use yt-dlp
    http_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.reddit.com/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    ydl_opts = {
        "outtmpl": os.path.join(out_dir, "%(title).100s [%(id)s].%(ext)s"),
        "format": config["video_format"],
        "merge_output_format": config["video_merge_format"],
        "retries": config["video_retries"],
        "fragment_retries": 10,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
        "noplaylist": True,
        "http_headers": http_headers,
        "sleep_interval": config["video_sleep_interval"],
        "max_sleep_interval": config["video_sleep_interval"],
        "sleep_interval_requests": 1,
    }

    if config.get("cookies_browser"):
        ydl_opts["cookiesfrombrowser"] = (config["cookies_browser"],)

    if config["max_video_duration"]:
        ydl_opts["match_filter"] = yt_dlp.utils.match_filter_func(
            f"duration < {config['max_video_duration']}"
        )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                dl_title = info.get("title", "Unknown")
                duration = info.get("duration", 0)
                log.info(f"    + Video: \"{dl_title}\" ({duration}s)")
                return True
            return False
    except Exception as e:
        log.error(f"    ! Video download failed: {e}")
        return False


# ─────────────────────────────────────────────
# IMAGE DOWNLOADER (gallery-dl)
# ─────────────────────────────────────────────
def download_image(url: str, label: str, config: dict) -> bool:
    out_dir = get_output_dir(label, MediaType.IMAGE, config)

    cmd = [
        sys.executable, "-m", "gallery_dl",
        "--dest", out_dir,
        "--no-mtime",
        "--quiet",
    ]

    if config.get("cookies_browser"):
        cmd.extend(["--cookies-from-browser", config["cookies_browser"]])

    cmd.append(url)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode == 0:
            log.info(f"    + Image(s) downloaded from: {url}")
            return True
        else:
            stderr = result.stderr.strip()
            if stderr:
                log.warning(f"    ! gallery-dl: {stderr[:200]}")
            else:
                log.warning(f"    ! No images found at: {url}")
            return False
    except subprocess.TimeoutExpired:
        log.error(f"    ! Image download timed out: {url}")
        return False
    except FileNotFoundError:
        log.error("    ! gallery-dl not found. Install with: pip install gallery-dl")
        return False
    except Exception as e:
        log.error(f"    ! Image download failed: {e}")
        return False


# ─────────────────────────────────────────────
# DIRECT IMAGE DOWNLOAD (fallback for simple i.redd.it URLs)
# ─────────────────────────────────────────────
def download_direct_image(url: str, label: str, config: dict) -> bool:
    out_dir = get_output_dir(label, MediaType.IMAGE, config)

    try:
        resp = requests.get(url, headers=HEADERS, timeout=(10, 30), stream=True)
        resp.raise_for_status()

        filename = url.split("/")[-1].split("?")[0]
        if not any(filename.lower().endswith(ext) for ext in IMAGE_EXTENSIONS):
            filename += ".jpg"

        filepath = os.path.join(out_dir, filename)
        if os.path.exists(filepath):
            return True

        with open(filepath, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        log.info(f"    + Image saved: {filename}")
        return True
    except Exception as e:
        log.error(f"    ! Direct download failed: {e}")
        return False


# ─────────────────────────────────────────────
# GALLERY DOWNLOADER (multi-image Reddit posts)
# ─────────────────────────────────────────────
def download_gallery(post_data: dict, label: str, config: dict) -> bool:
    """
    Download all images from a Reddit gallery post directly using the
    media_metadata field in the post data, which contains direct URLs
    for every image in the gallery.
    Falls back to gallery-dl if metadata isn't available.
    """
    out_dir = get_output_dir(label, MediaType.IMAGE, config)
    post_id = post_data.get("id", "unknown")
    media_metadata = post_data.get("media_metadata", {})

    if not media_metadata:
        # No metadata — fall back to gallery-dl
        permalink = post_data.get("permalink", "")
        post_url = f"https://www.reddit.com{permalink}"
        log.info(f"    -> No media_metadata, trying gallery-dl for gallery {post_id}")
        return download_image(post_url, label, config)

    saved = 0
    failed = 0

    # gallery_data contains the ordered list of image IDs
    gallery_data = post_data.get("gallery_data", {}).get("items", [])
    # Fall back to unordered keys if gallery_data missing
    ordered_ids = [item["media_id"] for item in gallery_data] if gallery_data else list(media_metadata.keys())

    for media_id in ordered_ids:
        item = media_metadata.get(media_id, {})
        status = item.get("status", "")
        if status != "valid":
            continue

        # Prefer the original image (p field last = highest res), fall back to source (s)
        source = item.get("s", {})
        mime = item.get("m", "image/jpeg")
        ext = mime.split("/")[-1] if "/" in mime else "jpg"
        if ext == "jpeg":
            ext = "jpg"

        img_url = source.get("u") or source.get("gif")
        if not img_url:
            continue

        # Reddit encodes & as &amp; in the JSON
        img_url = img_url.replace("&amp;", "&")

        filename = f"{post_id}_{media_id}.{ext}"
        filepath = os.path.join(out_dir, filename)

        if os.path.exists(filepath):
            saved += 1
            continue

        try:
            resp = requests.get(img_url, headers=HEADERS, timeout=(10, 30), stream=True)
            resp.raise_for_status()
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
            saved += 1
        except Exception as e:
            log.warning(f"    ! Gallery image {media_id} failed: {e}")
            failed += 1

    if saved > 0:
        log.info(f"    + Gallery: saved {saved} image(s) from {post_id}" +
                 (f" ({failed} failed)" if failed else ""))
        return True
    else:
        log.warning(f"    ! Gallery: no images saved from {post_id}")
        return False


# ─────────────────────────────────────────────
# MAIN DOWNLOAD DISPATCHER
# ─────────────────────────────────────────────
def download_post(post_data: dict, label: str, config: dict) -> bool:
    media_type = classify_post(post_data)
    permalink = post_data.get("permalink", "")
    post_url = f"https://www.reddit.com{permalink}"
    direct_url = post_data.get("url", "")
    title = post_data.get("title", "Untitled")
    wanted = config["media_type"]

    if media_type == MediaType.VIDEO:
        if wanted in ("all", "videos"):
            log.info(f"  [VIDEO] \"{title}\"")
            success = download_video(direct_url or post_url, title, label, config)
            time.sleep(config["video_sleep_interval"])
            return success
        return False

    if media_type == MediaType.GALLERY:
        if wanted in ("all", "images"):
            log.info(f"  [GALLERY] \"{title}\"")
            return download_gallery(post_data, label, config)
        return False

    if media_type == MediaType.IMAGE:
        if wanted in ("all", "images"):
            log.info(f"  [IMAGE] \"{title}\"")
            # For direct i.redd.it URLs, skip gallery-dl (it fails with CSS errors)
            # and go straight to direct download
            if "i.redd.it" in direct_url:
                success = download_direct_image(direct_url, label, config)
            else:
                success = download_image(post_url, label, config)
                if not success and direct_url:
                    success = download_direct_image(direct_url, label, config)
            time.sleep(1)
            return success
        return False

    if wanted == "all" and direct_url:
        log.info(f"  [UNKNOWN] Trying both methods: \"{title}\"")
        success = download_image(direct_url, label, config)
        if not success:
            success = download_video(direct_url, title, label, config)
        return success

    return False


# ─────────────────────────────────────────────
# SOURCE CHECKER
# ─────────────────────────────────────────────
def check_source(source: str, config: dict, history: set) -> list:
    log.info(f"Checking {source}...")
    posts, status_code = fetch_posts(source, config["sort"], config["posts_per_check"])

    # Hard failures (404, 403, 410) — user doesn't exist or is banned/deleted.
    # Don't waste time running gallery-dl on a dead account.
    if status_code in _DEAD_STATUS_CODES:
        log.warning(
            f"  ! {source} returned HTTP {status_code} — "
            f"account may be deleted, banned, or suspended. Skipping."
        )
        return []

    # User profile fallback — Reddit API hides NSFW posts without auth.
    # Only trigger this if we got a successful response but 0 posts.
    if len(posts) == 0 and source.startswith("u/"):
        username = source[2:]
        log.warning(
            f"  ! API returned 0 posts for u/{username}. "
            f"This usually means the user posts NSFW content which Reddit "
            f"hides from unauthenticated API calls."
        )
        download_user_profile_bulk(username, config)
        return []

    new_downloads = []
    seen_count = 0
    skipped_count = 0
    unknown_count = 0

    for post in posts:
        post_data = post.get("data", {})
        post_id = post_data.get("id", "")
        title = post_data.get("title", "Untitled")[:60]
        url = post_data.get("url", "")
        hint = post_data.get("post_hint", "none")
        is_nsfw = post_data.get("over_18", False)
        score = post_data.get("score", 0)

        if post_id in history:
            seen_count += 1
            continue

        ok, reason = should_download(post_data, config)
        if not ok:
            skipped_count += 1
            if config.get("debug"):
                log.info(f"  [SKIP] {title!r} — {reason}")
            history.add(post_id)
            continue

        media_type = classify_post(post_data)

        if config.get("debug"):
            log.info(
                f"  [POST] id={post_id} type={media_type} nsfw={is_nsfw} "
                f"score={score} hint={hint!r} url={url[:80]}"
            )

        if media_type == MediaType.UNKNOWN and config["media_type"] != "all":
            unknown_count += 1
            if config.get("debug"):
                log.info(f"  [SKIP] Unknown media type, media_type != 'all': {title!r}")
            history.add(post_id)
            continue

        # u/ sources use "u/username" as folder label -> becomes "u_username" on disk
        # r/ sources use the post's subreddit name as folder label
        if source.startswith("u/"):
            folder_label = source
        else:
            folder_label = post_data.get("subreddit", source.lstrip("r/"))

        success = download_post(post_data, folder_label, config)
        if success:
            new_downloads.append(post_id)

        history.add(post_id)

    if config.get("debug"):
        log.info(
            f"  [SUMMARY] fetched={len(posts)} already_seen={seen_count} "
            f"skipped={skipped_count} unknown_type={unknown_count} "
            f"downloaded={len(new_downloads)}"
        )

    if not new_downloads:
        log.info(f"  No new media in {source}.")

    return new_downloads


# ─────────────────────────────────────────────
# MONITOR LOOP
# ─────────────────────────────────────────────
def run_monitor(config: dict):
    history = load_history(config["history_file"])
    sources = config["subreddits"]
    media_label = config["media_type"].upper()

    log.info("=" * 55)
    log.info("Reddit Media Monitor Started")
    log.info(f"  Watching:    {', '.join(sources)}")
    log.info(f"  Downloading: {media_label}")
    log.info(f"  Interval:    {config['poll_interval']}s")
    log.info(f"  Output:      {os.path.abspath(config['output_dir'])}")
    log.info(f"  Min score:   {config['min_score']}")
    log.info(f"  Skip NSFW:   {config['skip_nsfw']}")
    log.info(f"  Debug mode:  {config['debug']}")
    log.info("=" * 55)

    try:
        while True:
            total_new = 0
            for source in sources:
                new_ids = check_source(source, config, history)
                total_new += len(new_ids)

            save_history(config["history_file"], history, config["max_history_size"])

            if total_new > 0:
                log.info(f"Downloaded {total_new} new item(s) this cycle.")

            log.info(f"Sleeping {config['poll_interval']}s until next check...")
            time.sleep(config["poll_interval"])

    except KeyboardInterrupt:
        log.info("\nMonitor stopped. Saving history...")
        save_history(config["history_file"], history, config["max_history_size"])
        log.info("Goodbye!")


def run_once(config: dict):
    history = load_history(config["history_file"])
    total_new = 0

    for source in config["subreddits"]:
        new_ids = check_source(source, config, history)
        total_new += len(new_ids)

    save_history(config["history_file"], history, config["max_history_size"])
    log.info(f"Done. Downloaded {total_new} new item(s).")


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Reddit Media Monitor — Downloads images & videos from subreddits and user profiles"
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Single check and exit (no continuous monitoring).",
    )
    parser.add_argument(
        "--subreddits", nargs="+",
        help="Override sources (e.g., --subreddits r/earthporn u/some_user).",
    )
    parser.add_argument(
        "--interval", type=int,
        help="Override poll interval in seconds.",
    )
    parser.add_argument(
        "--output", type=str,
        help="Override download directory.",
    )
    parser.add_argument(
        "--media-type", choices=["all", "videos", "images"],
        help="What to download: all, videos, or images.",
    )
    parser.add_argument(
        "--min-score", type=int,
        help="Minimum upvote score to download.",
    )
    parser.add_argument(
        "--sort", choices=["new", "hot", "rising", "top"],
        help="Reddit sort method.",
    )
    parser.add_argument(
        "--skip-nsfw", action="store_true",
        help="Skip NSFW posts.",
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable debug logging — shows per-post classification and skip reasons.",
    )
    args = parser.parse_args()

    # Apply CLI overrides
    if args.subreddits:
        CONFIG["subreddits"] = args.subreddits
    if args.interval:
        CONFIG["poll_interval"] = args.interval
    if args.output:
        CONFIG["output_dir"] = args.output
    if args.media_type:
        CONFIG["media_type"] = args.media_type
    if args.min_score is not None:
        CONFIG["min_score"] = args.min_score
    if args.sort:
        CONFIG["sort"] = args.sort
    if args.skip_nsfw:
        CONFIG["skip_nsfw"] = True
    if args.debug:
        CONFIG["debug"] = True
        logging.getLogger().setLevel(logging.DEBUG)

    if args.once:
        run_once(CONFIG)
    else:
        run_monitor(CONFIG)