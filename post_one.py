import json
import os
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import discord

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DATA = ROOT / "data" / "pasurams_tamil.json"
STATE = ROOT / "state.json"
IST = ZoneInfo(CONFIG.get("timezone", "Asia/Kolkata"))

# GitHub cron runs at 00:30, 03:30, 06:30, 09:30, 12:30 and 15:30 UTC.
# These correspond to 06:00, 09:00, 12:00, 15:00, 18:00 and 21:00 IST.
CRON_TO_SLOT = {
    "30 0,3,6,9,12,15 * * *": {
        "0": "06:00", "3": "09:00", "6": "12:00",
        "9": "15:00", "12": "18:00", "15": "21:00",
    }
}


def get_slot(now):
    cron = os.environ.get("SCHEDULE_CRON", "").strip()
    if cron in CRON_TO_SLOT:
        # GitHub's scheduled event identifies the intended UTC hour.
        utc_hour = str(datetime.utcnow().hour)
        slot_time = CRON_TO_SLOT[cron].get(utc_hour)
        if slot_time:
            scheduled = datetime.strptime(
                now.strftime("%Y-%m-%d") + " " + slot_time, "%Y-%m-%d %H:%M"
            ).replace(tzinfo=IST)
            # Ignore extremely stale scheduled runs; normal GitHub delays are tolerated.
            if now - scheduled > timedelta(hours=2, minutes=45):
                print("This scheduled run is too late; skipping it.")
                return None
            return scheduled.strftime("%Y-%m-%d %H:%M")
    # A manual workflow run posts immediately and is independently idempotent.
    run_id = os.environ.get("GITHUB_RUN_ID", "manual")
    return f"manual-{run_id}"


async def send_message(channel_id, message):
    intents = discord.Intents.none()
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        try:
            channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)
            await channel.send(message)
            print("Discord message sent successfully.")
        finally:
            await client.close()

    await client.start(os.environ["DISCORD_TOKEN"])


def main():
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Missing DISCORD_TOKEN GitHub Actions secret.")
    if not DATA.exists():
        raise SystemExit("Missing data/pasurams_tamil.json.")

    payload = json.loads(DATA.read_text(encoding="utf-8"))
    rows = sorted(
        (p for p in payload.get("pasurams", [])
         if p.get("number") and p.get("tamil", "").strip()),
        key=lambda p: p["number"],
    )
    if not rows:
        raise SystemExit("No Tamil Pasurams found.")

    now = datetime.now(IST)
    slot = get_slot(now)
    if slot is None:
        return

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {
        "last_posted_index": -1, "last_posted_slot": ""
    }
    if state.get("last_posted_slot") == slot:
        print("This slot was already posted; skipping.")
        return

    start = int(state.get("last_posted_index", -1)) + 1
    if start >= len(rows):
        start = 0

    p = rows[start]
    message = f"**Nālāyira Divya Prabandham — Pasuram {p['number']}**\\n\\n{p['tamil']}"
    channel_id = int(CONFIG["channel_id"])

    import asyncio
    asyncio.run(send_message(channel_id, message))

    STATE.write_text(
        json.dumps(
            {"last_posted_index": start, "last_posted_slot": slot},
            ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    print(f"Posted Tamil Pasuram {p['number']}.")


if __name__ == "__main__":
    main()
