from __future__ import annotations
import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

from library import (load_database, load_composition_catalog, composition_coverage, find_by_number, search_rows, random_row,
                     next_available, by_author, by_work, is_available)
from runtime_utils import next_slot, split_text, validate_config, migrate_state

BASE = Path(__file__).resolve().parent
DATA_FILE = BASE / "data" / "pasurams.json"
COMPOSITIONS_FILE = BASE / "data" / "composition_index.json"
CONFIG_FILE = BASE / "config.json"
STATE_FILE = BASE / "state.json"
LOG = logging.getLogger("divya_prabandham_bot")

def load_local_env() -> None:
    """Load a simple local .env file without overriding real environment values."""
    env_file = BASE / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"\'')
        if key and key not in os.environ:
            os.environ[key] = value


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json_atomic(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def load_runtime_config() -> dict:
    return validate_config(read_json(CONFIG_FILE))


def load_state() -> dict:
    try:
        state = read_json(STATE_FILE)
    except FileNotFoundError:
        state = None
    return migrate_state(state)


def row_embed(row: dict, *, preview: bool = False) -> discord.Embed:
    number = row.get("number", "?")
    work = row.get("prabandham") or "Divya Prabandham"
    author = row.get("author") or "Attribution not recorded"
    kind = row.get("composition_type") or ""
    comp_range = row.get("composition_range") or []
    range_text = f"\n**Composition range:** {comp_range[0]}–{comp_range[1]}" if len(comp_range) == 2 else ""
    work_tamil = row.get("prabandham_tamil", "")
    author_tamil = row.get("author_tamil", "")
    author_category = row.get("author_category", kind)
    description = (
        f"**Prabandham:** {work}" + (f" · {work_tamil}" if work_tamil else "") + "\n"
        f"**Author:** {author}" + (f" · {author_tamil}" if author_tamil else "") + "\n"
        f"**Category:** {author_category}{range_text}"
    )
    embed = discord.Embed(
        title=f"Pasuram {number} · {work}"[:256],
        description=description[:4096],
        colour=discord.Colour.from_rgb(190, 150, 70),
    )
    sources = row.get("source_urls", {})
    source_links = []
    if sources.get("tamil"):
        source_links.append(f"[Tamil source]({sources['tamil']})")
    if sources.get("english"):
        source_links.append(f"[English source]({sources['english']})")
    if source_links:
        embed.add_field(name="Source references", value=" · ".join(source_links), inline=False)
    if is_available(row):
        note = "Tamil source numbering has an alignment correction; verse-by-verse proofreading is still pending." if row.get("source_alignment_status") else "Source text pair present; not individually verified against the printed edition."
        embed.set_footer(text=note)
    else:
        embed.set_footer(text="This numbered entry does not yet have both Tamil and English text in the dataset.")
    return embed


class ResultView(discord.ui.View):
    def __init__(self, rows: list[dict], title: str, *, timeout: int = 180):
        super().__init__(timeout=timeout)
        self.rows = rows
        self.title = title[:200]
        self.page = 0
        self.per_page = 8
        self.message: discord.InteractionMessage | None = None
        self._refresh_buttons()

    def _refresh_buttons(self):
        for child in self.children:
            if isinstance(child, discord.ui.Button) and child.custom_id == "dp_prev":
                child.disabled = self.page <= 0
            elif isinstance(child, discord.ui.Button) and child.custom_id == "dp_next":
                child.disabled = (self.page + 1) * self.per_page >= len(self.rows)

    def make_embed(self):
        start = self.page * self.per_page
        embed = discord.Embed(title=self.title, colour=discord.Colour.blurple())
        for row in self.rows[start:start + self.per_page]:
            text = str(row.get("english", "")).strip().replace("\n", " ")
            if len(text) > 220:
                text = text[:217] + "..."
            embed.add_field(name=f"#{row['number']} · {row.get('prabandham','')}", value=text or "Text unavailable", inline=False)
        embed.set_footer(text=f"Page {self.page + 1}/{max(1, (len(self.rows)-1)//self.per_page + 1)} · {len(self.rows)} available verses")
        return embed

    async def show(self, interaction: discord.Interaction):
        self._refresh_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary, emoji="◀", custom_id="dp_prev")
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.show(interaction)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary, emoji="▶", custom_id="dp_next")
    async def next(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min((len(self.rows)-1)//self.per_page, self.page + 1)
        await self.show(interaction)


class DivyaPrabandhamBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.cfg = load_runtime_config()
        self.zone = ZoneInfo(self.cfg["timezone"])
        self.rows = load_database(DATA_FILE)
        self.compositions = load_composition_catalog(COMPOSITIONS_FILE)
        self.scheduler_task: asyncio.Task | None = None
        self.command_sync_task: asyncio.Task | None = None
        self._closing = False

    async def setup_hook(self):
        # Register slash commands globally and retry transient API/network failures.
        self.command_sync_task = asyncio.create_task(self.sync_commands_loop(), name="application-command-sync")
        self.scheduler_task = asyncio.create_task(self.scheduler_loop(), name="pasuram-scheduler")

    async def sync_commands_loop(self):
        delay = 5
        while not self.is_closed() and not self._closing:
            try:
                synced = await self.tree.sync()
                LOG.info("Synced %s application commands", len(synced))
                return
            except (discord.HTTPException, discord.ConnectionClosed, OSError):
                LOG.exception("Application-command sync failed; retrying in %s seconds", delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300)

    async def on_ready(self):
        LOG.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "unknown")

    async def close(self):
        self._closing = True
        for task in (self.scheduler_task, self.command_sync_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        await super().close()

    async def send_text_fields(self, destination, row: dict):
        # Keep long Tamil and English passages within Discord's 2,000-character limit.
        for label, field in (("தமிழ் பாசுரம்", "tamil"), ("English translation", "english")):
            content = str(row.get(field, "")).strip()
            if not content:
                continue
            chunks = split_text(content, 1850)
            total = len(chunks)
            for i, chunk in enumerate(chunks, 1):
                prefix = f"**{label}**" + (f" · {i}/{total}" if total > 1 else "")
                await destination.send(
                    f"{prefix}\n{chunk}",
                    allowed_mentions=discord.AllowedMentions.none(),
                )

    async def send_row(self, destination, row: dict, *, slot: str | None = None):
        await destination.send(embed=row_embed(row), allowed_mentions=discord.AllowedMentions.none())
        await self.send_text_fields(destination, row)
        if slot:
            LOG.info("Posted pasuram %s for slot %s", row['number'], slot)

    async def scheduler_loop(self):
        await self.wait_until_ready()
        while not self.is_closed() and not self._closing:
            try:
                now = datetime.now(self.zone)
                scheduled = next_slot(now, self.cfg["daily_post_times"])
                wait_seconds = max(0, (scheduled - now).total_seconds())
                LOG.info("Next daily Pasuram slot: %s", scheduled.isoformat())
                await asyncio.sleep(wait_seconds)
                if self.is_closed() or self._closing:
                    break
                slot_id = scheduled.isoformat(timespec="minutes")
                state = load_state()
                if state.get("last_posted_slot") == slot_id:
                    LOG.warning("Slot %s already posted; skipping duplicate", slot_id)
                    continue
                row = next_available(self.rows, int(state.get("last_posted_number", 0)))
                if row is None:
                    LOG.warning("No available Pasuram remains after %s", state.get("last_posted_number"))
                    await asyncio.sleep(3600)
                    continue
                channel = self.get_channel(self.cfg["channel_id"])
                if channel is None:
                    channel = await self.fetch_channel(self.cfg["channel_id"])
                await self.send_row(channel, row, slot=slot_id)
                state["last_posted_number"] = int(row["number"])
                state["last_posted_slot"] = slot_id
                state["last_posted_index"] = int(row["number"]) - 1
                state["schema_version"] = 2
                write_json_atomic(STATE_FILE, state)
            except asyncio.CancelledError:
                raise
            except discord.Forbidden:
                LOG.exception("Missing Discord permission for configured channel; retrying in 15 minutes")
                await asyncio.sleep(900)
            except discord.NotFound:
                LOG.exception("Configured channel was not found; retrying in 15 minutes")
                await asyncio.sleep(900)
            except Exception:
                LOG.exception("Scheduler failure; retrying in 60 seconds")
                await asyncio.sleep(60)


bot = DivyaPrabandhamBot()


@bot.tree.command(name="pasuram", description="Display a numbered Divya Prabandham Pasuram")
@app_commands.describe(number="Traditional sequence number (1–4000)")
async def pasuram_command(interaction: discord.Interaction, number: app_commands.Range[int, 1, 4000]):
    row = find_by_number(bot.rows, number)
    if row is None:
        await interaction.response.send_message(
            "Enter a Pasuram number from 1 to 4000.", ephemeral=True
        )
        return
    if not is_available(row):
        missing = []
        if not str(row.get("tamil", "")).strip():
            missing.append("Tamil")
        if not str(row.get("english", "")).strip():
            missing.append("English")
        missing_label = " and ".join(missing) if missing else "one or more language fields"
        await interaction.response.send_message(
            content=(f"Pasuram {number} is indexed, but its {missing_label} text "
                     "is unavailable in this dataset. Any available text and the "
                     "work/author/source metadata are shown below."),
            embed=row_embed(row),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        await bot.send_text_fields(interaction.followup, row)
        return
    await interaction.response.send_message(embed=row_embed(row), allowed_mentions=discord.AllowedMentions.none())
    await bot.send_text_fields(interaction.followup, row)


@bot.tree.command(name="random", description="Display a random available Pasuram")
async def random_command(interaction: discord.Interaction):
    row = random_row(bot.rows)
    if row is None:
        await interaction.response.send_message("No complete text entries are available.", ephemeral=True)
        return
    await interaction.response.send_message(embed=row_embed(row), allowed_mentions=discord.AllowedMentions.none())
    await bot.send_text_fields(interaction.followup, row)


@bot.tree.command(name="search", description="Search Tamil, English, author, or Prabandham text")
@app_commands.describe(query="Search phrase")
async def search_command(interaction: discord.Interaction, query: str):
    query = query.strip()
    if not 2 <= len(query) <= 100:
        await interaction.response.send_message("Search query must be 2–100 characters.", ephemeral=True)
        return
    results = search_rows(bot.rows, query, limit=8)
    if not results:
        await interaction.response.send_message("No matching available Pasurams were found.", ephemeral=True)
        return
    view = ResultView(results, f"Search results: {query}")
    await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)


@bot.tree.command(name="library", description="Show the collection's indexed and text-available coverage")
async def library_command(interaction: discord.Interaction):
    available = sum(1 for r in bot.rows if is_available(r))
    incomplete = len(bot.rows) - available
    tamil_count = sum(bool(str(r.get("tamil", "")).strip()) for r in bot.rows)
    english_count = sum(bool(str(r.get("english", "")).strip()) for r in bot.rows)
    english_only = sum(bool(str(r.get("english", "")).strip()) and not str(r.get("tamil", "")).strip() for r in bot.rows)
    missing_both = sum(not str(r.get("tamil", "")).strip() and not str(r.get("english", "")).strip() for r in bot.rows)
    embed = discord.Embed(title="Nalayira Divya Prabandham Library", colour=discord.Colour.gold())
    embed.add_field(name="Indexed sequence", value="1–4000", inline=True)
    embed.add_field(name="Source-book works", value=f"{len(bot.compositions)} (24 Alvar + 1 Acharya)", inline=True)
    embed.add_field(name="Complete text pairs", value=f"{available:,}", inline=True)
    embed.add_field(name="Incomplete entries", value=f"{incomplete:,}", inline=True)
    embed.add_field(name="Tamil text present", value=f"{tamil_count:,}", inline=True)
    embed.add_field(name="English text present", value=f"{english_count:,}", inline=True)
    embed.add_field(name="English-only entries", value=f"{english_only:,}", inline=True)
    embed.add_field(name="Missing both languages", value=f"{missing_both:,}", inline=True)
    embed.add_field(name="Coverage note", value="The Part 4 Tamil numbering offset is corrected in the dataset. None of the texts has been fully proofread verse-by-verse against the uploaded primary edition. Transliteration is deferred.", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="prabandhams", description="List all 25 works in the source book and their sequence ranges")
async def prabandhams_command(interaction: discord.Interaction):
    coverage = composition_coverage(bot.rows, bot.compositions)
    embeds = []
    for page_no, start in enumerate(range(0, len(coverage), 13), 1):
        page_items = coverage[start:start + 13]
        embed = discord.Embed(
            title=f"The 25 Prabandhams · Catalogue {page_no}/2",
            description="Titles and order follow the uploaded *The Sacred Book of Four Thousand* (Sri Rama Bharati, 2000). Sequence ranges are cross-checked with the Project Madurai contents pages.",
            colour=discord.Colour.gold(),
        )
        for item in page_items:
            title = f"{item['book_order']}. {item['canonical_name']} · {item['start_number']}–{item['end_number']}"
            value = (
                f"**Tamil:** {item['tamil_title']}\n"
                f"**Author:** {item['author']} ({item['author_category']})\n"
                f"**Printed book page:** {item['book_printed_page']}\n"
                f"**Text pairs present:** {item['complete_pairs']}/{item['verse_count']} · "
                f"**Missing both texts:** {item['missing_both']}"
            )
            embed.add_field(name=title[:256], value=value[:1024], inline=False)
        embed.set_footer(text="Ramanuja Nootrandhadhi is shown as an Acharya Prabandham, not an Alvar work.")
        embeds.append(embed)
    await interaction.response.send_message(embeds=embeds, ephemeral=True)


@bot.tree.command(name="azhwar", description="Browse available Pasurams by Alvar or Acharya")
@app_commands.describe(name="Author name; use the name as shown in the library")
async def azhwar_command(interaction: discord.Interaction, name: str):
    name = name.strip()
    if not 2 <= len(name) <= 80:
        await interaction.response.send_message("Author name must be 2–80 characters.", ephemeral=True)
        return
    results = by_author(bot.rows, name, bot.compositions)
    if not results:
        await interaction.response.send_message("No available entries found for that author name. Try `/library` for current coverage.", ephemeral=True)
        return
    view = ResultView(results, f"Author: {name}")
    await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)


@bot.tree.command(name="prabandham", description="Browse available Pasurams by Prabandham")
@app_commands.describe(name="Prabandham title as shown in the library")
async def prabandham_command(interaction: discord.Interaction, name: str):
    name = name.strip()
    if not 2 <= len(name) <= 80:
        await interaction.response.send_message("Prabandham name must be 2–80 characters.", ephemeral=True)
        return
    results = by_work(bot.rows, name, bot.compositions)
    if not results:
        await interaction.response.send_message("No available entries found for that Prabandham title.", ephemeral=True)
        return
    view = ResultView(results, f"Prabandham: {name}")
    await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)


@bot.tree.command(name="daily", description="Preview the next available scheduled Pasuram")
async def daily_command(interaction: discord.Interaction):
    state = load_state()
    row = next_available(bot.rows, int(state.get("last_posted_number", 0)))
    if row is None:
        await interaction.response.send_message("No further text-available Pasuram remains after the saved cursor.", ephemeral=True)
        return
    await interaction.response.send_message(embed=row_embed(row), ephemeral=True)


@bot.tree.command(name="guide", description="Show the bot's command guide and data-status note")
async def guide_command(interaction: discord.Interaction):
    await interaction.response.send_message(
        "**Commands**\n`/pasuram number` — numbered lookup\n`/random` — random available verse\n`/search query` — search text\n`/azhwar name` — browse by author (English or Tamil name)\n`/prabandham name` — browse by work (English or Tamil title)\n`/prabandhams` — list all 25 source-book works, authors, ranges, and text coverage\n`/daily` — preview the next scheduled post\n`/library` — coverage report\n\nText pairs currently present in the uploaded extraction are not yet individually proofread against the printed edition. Missing source text is shown as unavailable, never fabricated.",
        ephemeral=True,
    )


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    LOG.error(
        "Application command error: %s", error,
        exc_info=(type(error), error, error.__traceback__),
    )
    message = "The command could not be completed. Please try again; the error has been logged."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        LOG.exception("Unable to send command error response")


def main():
    load_local_env()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Add it as a GitHub Actions secret or local environment variable.")
    try:
        bot.run(token, log_handler=None)
    except KeyboardInterrupt:
        LOG.info("Bot stopped by user")


if __name__ == "__main__":
    main()
