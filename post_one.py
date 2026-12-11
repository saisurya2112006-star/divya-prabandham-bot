import json, os
from pathlib import Path
from datetime import datetime, timezone, timedelta
import discord

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DATA = ROOT / "data" / "pasurams_tamil.json"
STATE = ROOT / "state.json"

def main():
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Missing DISCORD_TOKEN GitHub Actions secret.")
    if not DATA.exists():
        raise SystemExit("Missing data/pasurams_tamil.json; upload the Tamil-only database first.")
    rows = json.loads(DATA.read_text(encoding="utf-8"))["pasurams"]
    rows = sorted((p for p in rows if p.get("number") and p.get("tamil","").strip()), key=lambda p:p["number"])
    if not rows:
        raise SystemExit("No Tamil Pasurams found.")
    now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    slot = now.strftime("%Y-%m-%d %H:%M")
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"last_posted_index": -1, "last_posted_slot": ""}
    if state.get("last_posted_slot") == slot:
        print("This slot was already posted; skipping.")
        return
    times = CONFIG["daily_post_times"]
    current = now.strftime("%H:%M")
    if current not in times:
        print(f"Not a configured posting slot ({current}); skipping.")
        return
    start = int(state.get("last_posted_index", -1)) + 1
    if start >= len(rows):
        start = 0
    p = rows[start]
    channel_id = int(CONFIG["channel_id"])
    message = f"**Nāl āyira Divya Prabandham — Pasuram {p['number']}**\n\n{p['tamil']}"
    intents = discord.Intents.none()
    client = discord.Client(intents=intents)
    @client.event
    async def on_ready():
        try:
            channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)
            await channel.send(message)
            STATE.write_text(json.dumps({"last_posted_index": start, "last_posted_slot": slot}, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Posted Tamil Pasuram {p['number']}")
        finally:
            await client.close()
    client.run(token)

if __name__ == "__main__":
    main()
