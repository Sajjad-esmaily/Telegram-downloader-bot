"""Telegram group bot that downloads public videos from YouTube, Instagram and X/Twitter.

Add the bot to a group, disable privacy mode in BotFather (/setprivacy -> Disable),
and post a supported video link. The bot replies with the video.

Only download content you own or have the right to share. Private, paid or
DRM-protected content is not supported.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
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
COOKIES_FILE = os.environ.get("COOKIES_FILE", "").strip()  # optional, your own account cookies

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


def download_video(url: str, output_dir: Path) -> tuple[Path, str]:
    """Download one public video with yt-dlp. Runs in a worker thread."""
    options = {
        "format": (
            f"bv*[height<={MAX_HEIGHT}][ext=mp4]+ba[ext=m4a]/"
            f"b[height<={MAX_HEIGHT}][ext=mp4]/"
            f"bv*[height<={MAX_HEIGHT}]+ba/b[height<={MAX_HEIGHT}]/best"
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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Hi! Add me to a group and send a YouTube, Instagram or X/Twitter video link. "
        "I will download it automatically and post the video right here.\n\n"
        "Note: disable Privacy Mode in BotFather so I can see links in groups."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Supported links:\n"
        "• youtube.com and youtu.be\n"
        "• instagram.com/reel or /p\n"
        "• x.com and twitter.com\n\n"
        "Only send public content that you have the right to share. "
        "Very large or private videos may not download."
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or user.is_bot:
        return

    urls = extract_supported_urls(message.text or message.caption or "")
    if not urls:
        return

    now = time.monotonic()
    previous = last_request_at.get(user.id, 0)
    if now - previous < COOLDOWN_SECONDS:
        return
    last_request_at[user.id] = now

    # One video per message keeps groups tidy and avoids abuse.
    url = urls[0]
    status = await message.reply_text("⏳ Downloading video…")

    async with download_semaphore:
        tmp_dir = Path(tempfile.mkdtemp(prefix="tg-video-"))
        try:
            await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.UPLOAD_VIDEO)
            video_path, title = await asyncio.to_thread(download_video, url, tmp_dir)
            caption = f"{title[:800]}\n\nSource: {url}"
            with video_path.open("rb") as video_file:
                await message.reply_video(
                    video=video_file,
                    caption=caption[:1024],
                    supports_streaming=True,
                    read_timeout=120,
                    write_timeout=120,
                )
            await status.delete()
        except DownloadError as exc:
            logger.warning("Download failed for %s: %s", url, exc)
            if "FILE_TOO_LARGE" in str(exc):
                text = "❌ This video is larger than Telegram's 50 MB bot upload limit."
            else:
                text = (
                    "❌ I couldn't download this video. It may be private, deleted, "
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

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
