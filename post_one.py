from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import discord

from library import DataError, load_database, is_available, next_available
from runtime_utils import migrate_state

ROOT = Path(__file__).parent
CONFIG_FILE = ROOT / "config.json"
DATA_FILE = ROOT / "data" / "pasurams.json"
STATE_FILE = ROOT / "state.json"

CRON_TO_SLOT = {
    "30 0 * * *": "06:00",
    "30 3 * * *": "09:00",
    "30 6 * * *": "12:00",
    "30 9 * * *": "15:00",
    "30 12 * * *": "18:00",
    "30 15 * * *": "21:00",
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def get_slot(now: datetime) -> str | None:
    cron = os.environ.get("SCHEDULE_CRON", "").strip()
    if cron in CRON_TO_SLOT:
        slot_time = CRON_TO_SLOT[cron]
        scheduled = datetime.strptime(
            now.strftime("%Y-%m-%d") + " " + slot_time, "%Y-%m-%d %H:%M"
        ).replace(tzinfo=now.tzinfo)
        if now - scheduled > timedelta(hours=2, minutes=45):
            print("Scheduled run is too late; skipping stale post.")
            return None
        return scheduled.strftime("%Y-%m-%d %H:%M")
    return f"manual-{os.environ.get('GITHUB_RUN_ID', 'manual')}"


def make_embed(row: dict) -> discord.Embed:
    number = row["number"]
    work = row.get("prabandham") or "Divya Prabandham"
    author = row.get("author") or "Attribution not recorded"
    work_tamil = row.get("prabandham_tamil", "")
    author_tamil = row.get("author_tamil", "")
    category = row.get("author_category") or row.get("composition_type") or ""
    description = (
        f"**Prabandham:** {work}" + (f" · {work_tamil}" if work_tamil else "") + "\n"
        f"**Author:** {author}" + (f" · {author_tamil}" if author_tamil else "") + "\n"
        f"**Category:** {category}"
    )
    embed = discord.Embed(
        title=f"Pasuram {number} · {work}"[:256],
        description=description[:4096],
        colour=discord.Colour.from_rgb(190, 150, 70),
    )
    sources = row.get("source_urls", {})
    links = []
    if sources.get("tamil"):
        links.append(f"[Tamil source]({sources['tamil']})")
    if sources.get("english"):
        links.append(f"[English source]({sources['english']})")
    if links:
        embed.add_field(name="Source references", value=" · ".join(links), inline=False)
    embed.set_footer(text="Text pair present; not individually proofread verse-by-verse against the printed edition.")
    return embed


async def send_chunks(channel, label: str, text: str):
    text = str(text).strip()
    if not text:
        return
    limit = 1850
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < int(limit * 0.55):
            cut = text.rfind(" ", 0, limit)
        if cut < int(limit * 0.55):
            cut = limit
        else:
            cut += 1
        chunks.append(text[:cut])
        text = text[cut:]
    if text:
        chunks.append(text)
    for index, chunk in enumerate(chunks, 1):
        suffix = f" · {index}/{len(chunks)}" if len(chunks) > 1 else ""
        await channel.send(
            f"**{label}{suffix}**\n{chunk}",
            allowed_mentions=discord.AllowedMentions.none(),
        )


async def send_pasuram(token: str, channel_id: int, row: dict):
    intents = discord.Intents.none()
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        try:
            channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)
            await channel.send(
                embed=make_embed(row),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            await send_chunks(channel, "தமிழ் பாசுரம்", row.get("tamil", ""))
            await send_chunks(channel, "English translation", row.get("english", ""))
            print(f"Successfully posted bilingual Pasuram {row['number']}.")
        finally:
            await client.close()

    await client.start(token)


def main():
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("Missing DISCORD_TOKEN GitHub Actions secret.")

    config = read_json(CONFIG_FILE)
    zone = ZoneInfo(config.get("timezone", "Asia/Kolkata"))
    channel_id = int(config["channel_id"])
    rows = load_database(DATA_FILE)
    eligible = [row for row in rows if is_available(row)]
    if not eligible:
        raise DataError("No Pasurams have both Tamil and English text.")

    now = datetime.now(zone)
    slot = get_slot(now)
    if slot is None:
        return

    raw_state = read_json(STATE_FILE) if STATE_FILE.exists() else None
    state = migrate_state(raw_state)
    if state.get("last_posted_slot") == slot:
        print(f"Slot {slot} was already posted; skipping duplicate.")
        return

    row = next_available(rows, int(state["last_posted_number"]))
    if row is None:
        raise SystemExit("No further complete Tamil-English Pasuram remains after the saved cursor.")

    asyncio.run(send_pasuram(token, channel_id, row))

    state["last_posted_number"] = int(row["number"])
    state["last_posted_index"] = int(row["number"]) - 1
    state["last_posted_slot"] = slot
    state["schema_version"] = 2
    temp = STATE_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, STATE_FILE)
    print(f"Saved posting cursor at Pasuram {row['number']}.")


if __name__ == "__main__":
    main()
