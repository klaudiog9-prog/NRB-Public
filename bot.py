import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path

import aiohttp
import feedparser

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
DISCORD_CHANNEL_ID = os.environ["DISCORD_CHANNEL_ID"]
YOUTUBE_CHANNEL_URL = os.getenv(
    "YOUTUBE_CHANNEL_URL",
    "https://www.youtube.com/@nunoridesbikes/videos",
)
YOUTUBE_CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID")
STATE_FILE = Path(os.getenv("STATE_FILE", "bot_state.json"))
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
IS_MANUAL_RUN = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("nuno-rides-bikes-bot")


def load_state():
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            return {"seen_video_ids": []}
        seen = state.get("seen_video_ids", [])
        return {"seen_video_ids": seen if isinstance(seen, list) else []}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"seen_video_ids": []}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temporary.replace(STATE_FILE)


async def resolve_youtube_channel_id(session):
    channel_url = YOUTUBE_CHANNEL_URL.split("/videos")[0].rstrip("/")
    headers = {"User-Agent": "Mozilla/5.0"}
    async with session.get(channel_url, headers=headers) as response:
        response.raise_for_status()
        html = await response.text()

    for pattern in (
        r'"externalId"\s*:\s*"(UC[^"]+)"',
        r'"channelId"\s*:\s*"(UC[^"]+)"',
    ):
        match = re.search(pattern, html)
        if match:
            return match.group(1)

    raise RuntimeError(
        "Could not resolve the YouTube channel ID. Set YOUTUBE_CHANNEL_ID "
        "to the channel's UC... ID as a repository secret."
    )


async def fetch_recent_videos(session, channel_id):
    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    async with session.get(feed_url) as response:
        response.raise_for_status()
        xml = await response.text()

    feed = feedparser.parse(xml)
    videos = []

    # YouTube's public channel feed returns a short window of recent uploads.
    for entry in feed.entries:
        video_id = getattr(entry, "yt_videoid", None)
        link = getattr(entry, "link", "")
        if not video_id:
            match = re.search(r"[?&]v=([^&]+)", link)
            video_id = match.group(1) if match else None

        if not video_id:
            continue

        videos.append({
            "id": video_id,
            "title": getattr(entry, "title", "New Nuno Rides Bikes video"),
            "url": link or f"https://www.youtube.com/watch?v={video_id}",
            "published": getattr(entry, "published", "Recently uploaded"),
            "author": getattr(entry, "author", "Nuno Rides Bikes"),
        })

    # Atom feed is newest first. Process scheduled uploads oldest first.
    return list(reversed(videos))


async def post_to_discord(session, video):
    api_url = f"https://discord.com/api/v10/channels/{DISCORD_CHANNEL_ID}/messages"
    headers = {
        "Authorization": f"Bot {DISCORD_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "content": "🏍️ **NEW VIDEO — NUNO RIDES BIKES**",
        "embeds": [{
            "title": video["title"][:256],
            "url": video["url"],
            "description": "A new video from Nuno Rides Bikes is out. Go check it out!",
            "color": 0xD94B35,
            "author": {"name": video["author"][:256]},
            "image": {
                "url": f"https://i.ytimg.com/vi/{video['id']}/hqdefault.jpg"
            },
            "fields": [{
                "name": "Published",
                "value": str(video["published"])[:1024],
                "inline": False,
            }],
            "footer": {"text": "Nuno Rides Bikes • YouTube upload notification"},
        }],
    }

    async with session.post(api_url, headers=headers, json=payload) as response:
        if response.status >= 400:
            body = await response.text()
            raise RuntimeError(
                f"Discord API returned HTTP {response.status}: {body[:1000]}"
            )
        log.info("Posted video: %s", video["title"])


async def main():
    state = load_state()
    seen_ids = set(state["seen_video_ids"])

    timeout = aiohttp.ClientTimeout(total=40)
    headers = {"User-Agent": "NunoRidesBikesDiscordBot/1.0"}
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        channel_id = YOUTUBE_CHANNEL_ID or await resolve_youtube_channel_id(session)
        videos = await fetch_recent_videos(session, channel_id)

        if not videos:
            log.info("No videos were returned by the YouTube feed.")
            return

        # A manually started run is deliberately limited to one video.
        if IS_MANUAL_RUN:
            if not state["seen_video_ids"]:
                # On the first live manual run, send the latest current upload.
                candidate = videos[-1]
            else:
                unseen = [video for video in videos if video["id"] not in seen_ids]
                candidate = unseen[-1] if unseen else None

            if candidate is None:
                log.info("Manual run: no new video to announce.")
                return

            if DRY_RUN:
                log.info(
                    "DRY RUN: would announce only one video: %s (%s). "
                    "No Discord message sent.",
                    candidate["title"],
                    candidate["url"],
                )
                return

            await post_to_discord(session, candidate)

            # Treat the current feed as handled, so a manual test never queues
            # the other currently visible uploads for later announcements.
            current_ids = [video["id"] for video in videos]
            state["seen_video_ids"] = list(
                dict.fromkeys(state["seen_video_ids"] + current_ids)
            )[-500:]
            save_state(state)
            log.info("Manual run complete: exactly one video was announced.")
            return

        # First scheduled run establishes a baseline without posting old uploads.
        if not state["seen_video_ids"]:
            log.info(
                "Initial scheduled setup: recording %d existing recent upload(s) "
                "as baseline. No Discord announcement will be sent.",
                len(videos),
            )
            if not DRY_RUN:
                state["seen_video_ids"] = [video["id"] for video in videos][-500:]
                save_state(state)
            return

        new_videos = [video for video in videos if video["id"] not in seen_ids]
        if not new_videos:
            log.info("No new Nuno Rides Bikes uploads found.")
            return

        if DRY_RUN:
            for video in new_videos:
                log.info(
                    "DRY RUN: scheduled check would announce %s (%s). "
                    "No Discord message sent.",
                    video["title"],
                    video["url"],
                )
            return

        # Scheduled checks announce every unseen upload, oldest first.
        for video in new_videos:
            await post_to_discord(session, video)
            state["seen_video_ids"].append(video["id"])
            state["seen_video_ids"] = state["seen_video_ids"][-500:]
            save_state(state)

        log.info("Finished: announced %d new video(s).", len(new_videos))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:
        log.exception("Nuno Rides Bikes announcement job failed.")
        sys.exit(1)
