# Nuno Rides Bikes — Discord YouTube Notifier

A Python Discord notifier for new uploads from [@nunoridesbikes](https://www.youtube.com/@nunoridesbikes).

This repository is a **public source-code showcase**. It does not contain the private deployment workflow, Discord credentials, or the live bot's upload history. The live notifier continues to run from a separate private repository.

## Features

- Reads the public YouTube channel feed.
- Posts a Discord embed containing the video title, thumbnail, upload date and direct link.
- Prevents repeat announcements by remembering video IDs.
- Can announce every unseen upload during a scheduled check.
- Limits a manually triggered GitHub Actions run to one video (the newest unseen upload).

## Files

| File | Purpose |
|---|---|
| `bot.py` | Main notifier implementation |
| `requirements.txt` | Python dependencies |
| `.env.example` | Placeholder environment-variable template |
| `BOT_DESCRIPTION.txt` | Short Discord bot description |
| `.gitignore` | Excludes local environment files and Python cache |

The live deployment workflow and its secret configuration are intentionally not included here, so this public copy will not start a second bot or send duplicate notifications.

## Run locally

Requires Python 3.10 or newer.

1. Clone this repository.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Set the environment variables shown in `.env.example`:
   - `DISCORD_TOKEN`: your Discord bot token.
   - `DISCORD_CHANNEL_ID`: destination text-channel ID.
   - `YOUTUBE_CHANNEL_URL`: optional; defaults to the Nuno Rides Bikes channel.
   - `YOUTUBE_CHANNEL_ID`: optional fallback if automatic channel lookup fails.
4. Run one check:

   ```bash
   python bot.py
   ```

The first normal run records currently visible videos as a baseline. Later runs announce unseen uploads. The script writes its local history to `bot_state.json`.

## Security

- Never commit a real `.env` file, Discord token, or other credentials.
- Use environment variables or your hosting provider's secret manager for credentials.
- The `.env.example` file contains placeholders only.
- The live deployment configuration and upload history are kept in the private repository.

## Schedule

The live deployment is configured separately to check every five minutes. GitHub Actions can delay scheduled jobs during busy periods, so this is a configured interval rather than a guaranteed exact delivery time.
