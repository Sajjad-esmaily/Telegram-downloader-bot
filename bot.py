"""Telegram group bot that downloads public videos from YouTube, Instagram and X/Twitter.

Add the bot to a group, disable privacy mode in BotFather (/setprivacy -> Disable),
and post a supported video link. The bot replies with the video.

Only download content you own or have the right to share. Private, paid or
DRM-protected content is not supported.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.request
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from telegram import InputMediaPhoto, InputMediaVideo, Update
from telegram.constants import ChatAction
from telegram.ext import (Application, ChatMemberHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("video-bot")

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
MAX_VIDEO_BYTES = int(os.environ.get("MAX_VIDEO_BYTES", str(48 * 1024 * 1024)))  # Telegram bot limit is 50 MB
MAX_HEIGHT = int(os.environ.get("MAX_HEIGHT", "720"))
COOLDOWN_SECONDS = int(os.environ.get("COOLDOWN_SECONDS", "20"))
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))  # your numeric Telegram user ID
DATA_FILE = Path(os.environ.get("DATA_FILE", "bot-data.json"))
# Optional permanent storage in Cloudflare D1 (survives redeploys).
CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "").strip()
CF_D1_DATABASE_ID = os.environ.get("CF_D1_DATABASE_ID", "").strip()
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "").strip()
USE_D1 = bool(CF_ACCOUNT_ID and CF_D1_DATABASE_ID and CF_API_TOKEN)
COOKIES_FILE = os.environ.get("COOKIES_FILE", "").strip()  # optional, your own account cookies
if not COOKIES_FILE and os.environ.get("INSTAGRAM_COOKIES", "").strip():
    # Paste the contents of a Netscape cookies.txt export into this variable
    # (Railway Variables). Never commit it to GitHub.
    _cookie_path = Path(tempfile.gettempdir()) / "instagram-cookies.txt"
    _cookie_path.write_text(os.environ["INSTAGRAM_COOKIES"])
    COOKIES_FILE = str(_cookie_path)

SUPPORTED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "instagram.com",
    "www.instagram.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
    "x.com",
    "www.x.com",
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vt.tiktok.com",
    "vm.tiktok.com",
}

URL_RE = re.compile(r"https?://[^\s<>()\[\]{}|\"']+", re.IGNORECASE)

download_semaphore = asyncio.Semaphore(int(os.environ.get("MAX_CONCURRENT", "2")))
last_request_at: dict[int, float] = {}


def is_supported_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in SUPPORTED_HOSTS


def extract_supported_urls(text: str) -> list[str]:
    urls: list[str] = []
    for match in URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(".,!?;:'\"")
        if is_supported_url(url) and url not in urls:
            urls.append(url)
    return urls

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".gif"}


def media_kind(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in PHOTO_EXTS:
        return "photo"
    if suffix in VIDEO_EXTS:
        return "video"
    return None


def is_too_large_error(message: str) -> bool:
    text = message.lower()
    return any(
        marker in text
        for marker in (
            "file_too_large",
            "max_filesize",
            "larger than max",
            "file is larger",
            "exceeds the maximum",
            "too large",
        )
    )


def download_with_gallery_dl(url: str, output_dir: Path) -> list[tuple[Path, str]]:
    """Download photos/videos (posts, carousels, stories) with gallery-dl."""
    command = [sys.executable, "-m", "gallery_dl", "-d", str(output_dir), "--no-mtime"]
    if COOKIES_FILE and Path(COOKIES_FILE).exists():
        command += ["--cookies", COOKIES_FILE]
    command.append(url)
    result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    files = [
        f for f in sorted(output_dir.rglob("*"))
        if f.is_file() and media_kind(f) and f.stat().st_size > 0
    ]
    if not files:
        raise DownloadError(result.stderr.strip()[-500:] or "No media found")
    media: list[tuple[Path, str]] = []
    for f in files[:10]:
        if f.stat().st_size > MAX_VIDEO_BYTES:
            raise DownloadError("FILE_TOO_LARGE")
        media.append((f, ""))
    return media



def download_instagram_embed(url: str, output_dir: Path) -> list[tuple[Path, str]]:
    """Fallback for public Instagram posts: read og:image / og:video from the embed page."""
    match = re.search(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)", url)
    if not match:
        raise DownloadError("Not an Instagram post URL")
    embed_url = f"https://www.instagram.com/p/{match.group(1)}/embed/captioned/"
    request = urllib.request.Request(
        embed_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8", "ignore")
    media_url = None
    for prop in ("og:video", "og:image"):
        found = re.search(
            rf'<meta[^>]+property="{prop}"[^>]+content="([^"]+)"', html
        ) or re.search(rf'<meta[^>]+content="([^"]+)"[^>]+property="{prop}"', html)
        if found:
            media_url = found.group(1).replace("&amp;", "&")
            break
    if not media_url:
        raise DownloadError("No media found on Instagram embed page")
    output_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".mp4" if ".mp4" in media_url else ".jpg"
    target = output_dir / f"instagram{suffix}"
    media_request = urllib.request.Request(media_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(media_request, timeout=60) as response, target.open("wb") as fh:
        shutil.copyfileobj(response, fh)
    if target.stat().st_size == 0:
        raise DownloadError("Downloaded Instagram media was empty")
    if target.stat().st_size > MAX_VIDEO_BYTES:
        raise DownloadError("FILE_TOO_LARGE")
    return [(target, "")]


def _og_media(html: str) -> str | None:
    for prop in ("og:video", "og:image"):
        found = re.search(rf'<meta[^>]+property="{prop}"[^>]+content="([^"]+)"', html) or \
            re.search(rf'<meta[^>]+content="([^"]+)"[^>]+property="{prop}"', html)
        if found:
            return found.group(1).replace("&amp;", "&")
    return None


def _fetch_og_page(page_url: str) -> str | None:
    """Fetch an embed-fixer page as a chat crawler; browsers get redirected."""
    request = urllib.request.Request(page_url, headers={
        "User-Agent": "TelegramBot (like TwitterBot)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        if "instagram.com" in response.geturl() and "instagramfix" not in response.geturl():
            return None  # redirected to Instagram itself: no OG page served
        return response.read().decode("utf-8", "ignore")


def download_instagram_fix(url: str, output_dir: Path) -> list[tuple[Path, str]]:
    """Cookie-free fallback for public posts/reels via embed-fixer services.

    instagramfix/ddinstagram fetch the public post themselves and serve
    og:image/og:video to chat crawlers, so no Instagram login is needed.
    Carousels come back as a grid image; ?img_index=N gives each slide.
    """
    match = re.search(r"instagram\.com/(p|reel|reels|tv)/([A-Za-z0-9_-]+)", url)
    if not match:
        raise DownloadError("Not an Instagram post URL")
    kind, code = match.group(1), match.group(2)
    if kind == "reels":
        kind = "reel"
    media_urls: list[str] = []
    last_error: Exception | None = None
    for host in ("instagramfix.com", "ddinstagram.com", "vxinstagram.com"):
        base = f"https://{host}/{kind}/{code}/"
        try:
            html = _fetch_og_page(base)
            if not html:
                continue
            first = _og_media(html)
            if not first:
                continue
            if "grid" in first or "/images/" in first:
                # Carousel grid: collect individual slides instead.
                for index in range(1, 11):
                    slide_html = _fetch_og_page(f"{base}?img_index={index}")
                    slide = _og_media(slide_html) if slide_html else None
                    if not slide or slide in media_urls or "grid" in slide:
                        break
                    media_urls.append(slide)
                if not media_urls:
                    media_urls = [first]
            else:
                media_urls = [first]
            break
        except Exception as exc:  # fixer down or blocked: try the next host
            last_error = exc
            logger.warning("embed-fixer %s failed: %s", host, exc)
            continue
    if not media_urls:
        raise DownloadError(f"No media from embed-fixer services: {last_error}")
    output_dir.mkdir(parents=True, exist_ok=True)
    media: list[tuple[Path, str]] = []
    for i, media_url in enumerate(media_urls[:10], 1):
        suffix = ".mp4" if ".mp4" in media_url else ".jpg"
        target = output_dir / f"instagram-{i}{suffix}"
        request = urllib.request.Request(media_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as fh:
            shutil.copyfileobj(response, fh)
        if target.stat().st_size == 0:
            continue
        if target.stat().st_size > MAX_VIDEO_BYTES:
            raise DownloadError("FILE_TOO_LARGE")
        media.append((target, ""))
    if not media:
        raise DownloadError("Downloaded Instagram media was empty")
    return media


def download_media(url: str, output_dir: Path) -> list[tuple[Path, str]]:
    """Try video download first (lowering quality if too large), then photos/stories."""
    last_error: Exception | None = None
    heights = sorted({MAX_HEIGHT, 360, 240}, reverse=True)
    heights = [h for h in heights if h <= MAX_HEIGHT] or [MAX_HEIGHT]
    for height in heights:
        attempt_dir = output_dir / f"try-{height}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        try:
            path, title = download_video(url, attempt_dir, height)
            return [(path, title)]
        except DownloadError as exc:
            last_error = exc
            if is_too_large_error(str(exc)):
                continue  # retry at a lower quality
            break
    # Public Instagram post/reel: cookie-free embed-fixer first, so the
    # logged-in cookie (and its account) is touched as rarely as possible.
    # Stories/highlights have no fixer route and still use gallery-dl+cookie.
    if re.search(r"instagram\.com/(p|reel|reels|tv)/", url):
        try:
            return download_instagram_fix(url, output_dir / "fix")
        except Exception as fix_error:
            logger.warning("Instagram embed-fixer failed for %s: %s", url, fix_error)
    # Photo post, carousel or story: gallery-dl handles these.
    try:
        return download_with_gallery_dl(url, output_dir / "gallery")
    except Exception as gallery_error:
        logger.warning("gallery-dl failed for %s: %s", url, gallery_error)
    # Last resort for public Instagram posts without login cookies.
    try:
        return download_instagram_embed(url, output_dir / "embed")
    except Exception as embed_error:
        logger.warning("Instagram embed fallback failed for %s: %s", url, embed_error)
        if last_error is not None and is_too_large_error(str(last_error)):
            raise DownloadError("FILE_TOO_LARGE") from last_error
        raise DownloadError(str(embed_error)) from embed_error


def download_video(url: str, output_dir: Path, max_height: int | None = None) -> tuple[Path, str]:
    """Download one public video with yt-dlp. Runs in a worker thread."""
    height = max_height or MAX_HEIGHT
    options = {
        "format": (
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
            f"b[height<={height}][ext=mp4]/"
            f"bv*[height<={height}]+ba/b[height<={height}]/best"
        ),
        "merge_output_format": "mp4",
        "outtmpl": str(output_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "restrictfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 3,
        "max_filesize": MAX_VIDEO_BYTES,
    }
    if COOKIES_FILE and Path(COOKIES_FILE).exists():
        options["cookiefile"] = COOKIES_FILE

    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
        if info is None:
            raise DownloadError("No video information returned")
        if info.get("_type") == "playlist":
            entries = [e for e in info.get("entries") or [] if e]
            if not entries:
                raise DownloadError("Playlist has no downloadable entry")
            info = entries[0]

        title = str(info.get("title") or "Video").strip()
        requested = info.get("requested_downloads") or []
        filepath = None
        if requested:
            filepath = requested[0].get("filepath")
        if not filepath:
            filepath = ydl.prepare_filename(info)
        path = Path(filepath)

    if not path.exists():
        candidates = sorted(output_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
        candidates = [p for p in candidates if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
        if not candidates:
            raise DownloadError("Downloaded file was not found")
        path = candidates[0]

    if path.stat().st_size > MAX_VIDEO_BYTES:
        raise DownloadError("FILE_TOO_LARGE")
    return path, title




def d1_query(sql: str, params: list | None = None) -> list[dict]:
    """Run one SQL statement against Cloudflare D1 via its HTTP API."""
    url = (f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
           f"/d1/database/{CF_D1_DATABASE_ID}/query")
    body = json.dumps({"sql": sql, "params": params or []}).encode()
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": f"Bearer {CF_API_TOKEN}",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode())
    if not payload.get("success"):
        raise RuntimeError(str(payload.get("errors")))
    return payload["result"][0].get("results", [])


def init_storage() -> None:
    if not USE_D1:
        return
    d1_query("CREATE TABLE IF NOT EXISTS bot_groups (chat_id TEXT PRIMARY KEY, "
             "title TEXT, username TEXT, type TEXT, last_seen TEXT)")
    d1_query("CREATE TABLE IF NOT EXISTS bot_users (user_id TEXT PRIMARY KEY, "
             "name TEXT, username TEXT, started INTEGER, last_seen TEXT)")
    logger.info("Permanent storage: Cloudflare D1")

def load_data() -> dict:
    if USE_D1:
        groups = {r["chat_id"]: r for r in d1_query("SELECT * FROM bot_groups")}
        users = {r["user_id"]: {**r, "started": bool(r["started"])}
                 for r in d1_query("SELECT * FROM bot_users")}
        return {"groups": groups, "users": users}
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"groups": {}, "users": {}}


def save_data(data: dict) -> None:
    try:
        DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        logger.exception("Could not save bot data")


def track_chat(chat) -> None:
    if chat is None or chat.type not in ("group", "supergroup", "channel"):
        return
    if USE_D1:
        d1_query("INSERT INTO bot_groups VALUES (?,?,?,?,?) "
                 "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, "
                 "username=excluded.username, type=excluded.type, last_seen=excluded.last_seen",
                 [str(chat.id), chat.title or "", chat.username or "", chat.type,
                  time.strftime("%Y-%m-%d %H:%M")])
        return
    data = load_data()
    data["groups"][str(chat.id)] = {
        "title": chat.title or "",
        "username": chat.username or "",
        "type": chat.type,
        "last_seen": time.strftime("%Y-%m-%d %H:%M"),
    }
    save_data(data)


def track_user(user, started: bool = False) -> None:
    if user is None or user.is_bot:
        return
    if USE_D1:
        d1_query("INSERT INTO bot_users VALUES (?,?,?,?,?) "
                 "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, "
                 "username=excluded.username, "
                 "started=MAX(bot_users.started, excluded.started), "
                 "last_seen=excluded.last_seen",
                 [str(user.id), user.full_name or "", user.username or "",
                  1 if started else 0, time.strftime("%Y-%m-%d %H:%M")])
        return
    data = load_data()
    entry = data["users"].get(str(user.id), {})
    entry.update({
        "name": user.full_name or "",
        "username": user.username or "",
        "started": bool(entry.get("started") or started),
        "last_seen": time.strftime("%Y-%m-%d %H:%M"),
    })
    data["users"][str(user.id)] = entry
    save_data(data)


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Record groups the bot is added to / removed from."""
    change = update.my_chat_member
    if change is None:
        return
    status = change.new_chat_member.status
    if status in ("member", "administrator"):
        track_chat(change.chat)
        logger.info("Bot added to %s (%s)", change.chat.title, change.chat.id)
        was = change.old_chat_member.status
        if was in ("left", "kicked", "restricted"):
            try:
                await context.bot.send_message(
                    chat_id=change.chat.id,
                    text=("👋 Hi! I'm a video downloader bot. Send a YouTube, Instagram, "
                          "TikTok or X link and I'll post the video or photo here.\n\n"
                          "No admin rights needed — just share a link."),
                )
            except Exception:
                logger.exception("Could not send welcome message to %s", change.chat.id)
    elif status in ("left", "kicked"):
        if USE_D1:
            d1_query("DELETE FROM bot_groups WHERE chat_id=?", [str(change.chat.id)])
        else:
            data = load_data()
            data["groups"].pop(str(change.chat.id), None)
            save_data(data)
        logger.info("Bot removed from %s (%s)", change.chat.title, change.chat.id)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not ADMIN_ID or user is None or user.id != ADMIN_ID:
        return  # admin only; stay silent for everyone else
    data = load_data()
    groups = data.get("groups", {})
    users = data.get("users", {})
    started = {uid: u for uid, u in users.items() if u.get("started")}
    lines = [f"📊 Bot stats", f"Groups: {len(groups)}", f"Users who started: {len(started)}",
             f"Users seen: {len(users)}", "", "Groups:"]
    for chat_id, g in list(groups.items())[:30]:
        title = g.get("title") or chat_id
        username = f" @{g['username']}" if g.get("username") else ""
        lines.append(f"• {title}{username} ({chat_id})")
    lines += ["", "Started by:"]
    for uid, u in list(started.items())[:30]:
        username = f" @{u['username']}" if u.get("username") else ""
        lines.append(f"• {u.get('name','')}{username} ({uid})")
    await update.effective_message.reply_text("\n".join(lines)[:4000])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    track_user(update.effective_user, started=True)
    track_chat(update.effective_chat)
    await update.effective_message.reply_text(
        "Hi! Add me to a group and send a YouTube, Instagram, TikTok or X/Twitter link (video, photo, reel or story). "
        "I will download it automatically and post the video right here.\n\n"
        "Note: disable Privacy Mode in BotFather so I can see links in groups."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Supported links:\n"
        "• youtube.com and youtu.be\n"
        "• instagram.com/reel, /p or /stories\n"
        "• x.com and twitter.com\n"
        "• tiktok.com\n\n"
        "Only send public content that you have the right to share. "
        "Very large or private videos may not download."
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or user.is_bot:
        return

    track_user(user)
    track_chat(message.chat)
    urls = extract_supported_urls(message.text or message.caption or "")
    # Links are queued (see download_semaphore) instead of dropped, so
    # sending several links in a row works. At most 3 links per message.
    for url in urls[:3]:
        await process_url(message, context, url)


async def process_url(message, context: ContextTypes.DEFAULT_TYPE, url: str) -> None:
    status = await message.reply_text("⏳ Downloading media…")

    async with download_semaphore:
        tmp_dir = Path(tempfile.mkdtemp(prefix="tg-video-"))
        try:
            await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.UPLOAD_VIDEO)
            media = await asyncio.to_thread(download_media, url, tmp_dir)
            title = next((t for _, t in media if t), "")
            caption = (f"{title[:800]}\n\nSource: {url}" if title else f"Source: {url}")[:1024]
            if len(media) == 1:
                path, _ = media[0]
                with path.open("rb") as media_file:
                    if media_kind(path) == "photo":
                        await message.reply_photo(photo=media_file, caption=caption,
                                                  read_timeout=120, write_timeout=120)
                    else:
                        await message.reply_video(video=media_file, caption=caption,
                                                  supports_streaming=True,
                                                  read_timeout=120, write_timeout=120)
            else:
                handles = [path.open("rb") for path, _ in media]
                try:
                    group = [
                        (InputMediaPhoto(h, caption=caption if i == 0 else None)
                         if media_kind(path) == "photo"
                         else InputMediaVideo(h, caption=caption if i == 0 else None,
                                              supports_streaming=True))
                        for i, ((path, _), h) in enumerate(zip(media, handles))
                    ]
                    await message.reply_media_group(media=group,
                                                    read_timeout=120, write_timeout=120)
                finally:
                    for h in handles:
                        h.close()
            await status.delete()
        except DownloadError as exc:
            logger.warning("Download failed for %s: %s", url, exc)
            if is_too_large_error(str(exc)):
                text = "❌ This file is too large to send on Telegram (50 MB limit), even at the lowest quality."
            else:
                text = (
                    "❌ I couldn't download this media. It may be private, deleted, "
                    "or the platform may be temporarily blocking downloads."
                )
            await status.edit_text(text)
        except Exception:
            logger.exception("Unexpected error while handling %s", url)
            await status.edit_text("❌ Something unexpected went wrong. Please try again in a few minutes.")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN environment variable is required")

    app = Application.builder().token(BOT_TOKEN).concurrent_updates(True).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, handle_message))

    init_storage()
    logger.info("Bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
