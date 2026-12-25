# Śrī Nālāyira Divya Prabandham Seva Bot

A Discord application for numbered Pasuram lookup, search, author/work browsing, and scheduled posting. The project keeps **sequence metadata**, **text availability**, and **text verification** separate so the bot does not present uncertain material as a verified edition.

> **Important:** this is a functioning bot codebase and a 4,000-position index, but it is **not** a fully verified 4,000-Pasuram critical text. Read the data status below before deploying it publicly.

## What is included

- `data/pasurams.json` — 4,000 numbered records with work/author metadata, source fields, and explicit text-verification status.
- `data/verification_audit.csv` — one audit row per number, including text presence and verification status.
- `data/verification_summary.json` — reconciled counts and known alignment caveats.
- `data/composition_index.csv` / `data/composition_index.json` — all 25 works, source-book order/section/page, Tamil titles, authors, canonical sequence ranges, and source references.
- `data/composition_coverage.csv` and `COMPOSITION_CATALOGUE.md` — per-work text coverage and a readable catalogue of all 25 compositions. Each of the 4,000 numbered records carries matching Tamil work/author metadata.
- `data/missing_pasurams.csv` — every incomplete record, including English-only and empty positions.
- `main.py` — Discord bot, slash commands, scheduled posting, log/error handling, and atomic state persistence.
- `library.py`, `runtime_utils.py` — separated data and scheduling logic.
- `validate_data.py`, `tests/` — dataset invariants and automated tests.
- `sources/` — source notes and the original extracted dataset before the Part 4 Tamil alignment correction.

## Data status — 24 December 2026

The index contains every number from **1 through 4,000**. The text coverage currently reconciles as follows:

| Measure | Count |
|---|---:|
| Complete Tamil + English pairs | **3,678** |
| English-only entries | **9** (2971–2979) |
| Missing both Tamil and English | **313** |
| Incomplete records in total | **322** |
| Tamil text present | **3,678** |
| English text present | **3,687** |
| Transliteration | **0** (intentionally deferred) |
| Verse-by-verse Tamil proofread against the uploaded book | **0 verified** |
| Verse-by-verse English proofread against a published translation | **0 verified** |

The word “complete” above means that both language fields are present, **not** that the lines have been proofread. Existing extracted text remains marked as not individually compared with the printed primary edition. A full proofread of all present Tamil and English text is still required.

### Part 4 numbering correction

The Project Madurai Part 4 Tamil sequence has a displayed-number offset relative to its English/global sequence in the range used for Tiruvāymoḻi. The Tamil text labeled 2971 aligns with English/global number 2980; the Tamil label 3873 aligns with English/global 3882; and Tamil label 3883 aligns with English/global 3892. The package therefore moves the affected Tamil text by **+9** to the corresponding canonical English/global number, while retaining the original extracted text in `sources/pasurams_before_tamil_alignment_correction.json` and recording each original displayed label in the affected data records. This correction is supported by checked anchor passages and sequence comparison; **it is not a line-by-line proofread of all 913 shifted verses**.

As a result, positions **2971–2979** currently have English text but no corresponding Tamil text in the recovered Part 4 sequence. The audit keeps those nine entries visibly incomplete. The three recovered later Tamil/English passages were also recorded with their Project Madurai provenance. A source typo in the English file around the sequential position 3535 is called out in `sources/SOURCE_INDEX.json` and `DATA_AUDIT.txt`.

### Composition and author scope

The sequence metadata uses the contents/range structure checked against the uploaded Sri Rama Bharati book and Project Madurai contents pages. In particular, positions 1–12 are Tiruppallāṇḍu; Periyāḻvār Tirumoḻi starts at 13. The final section, **Rāmānuja Nūṟṟandhādi (3893–4000)**, is attributed to **Tiruvarangatāmudhanār** and labeled separately as an Āchārya Prabandham, not as an Alvar composition. A conflicting author heading in the Project Madurai Tamil file is documented in the source index.

These composition/author ranges are **metadata assignments**. They do not prove the accuracy of every verse text or translation.

### Complete work catalogue from the uploaded source book

The uploaded Sri Rama Bharati (2000) book Contents pages (PDF pp. 6–7) enumerate 25 compositions in four sections. The project now preserves that exact Contents order and printed page references in `data/composition_index.json` and `.csv`; all 4,000 numbered records carry the matching canonical work, Tamil title, author, author category, book section, Contents order, and printed page. The bot's `/prabandhams` command displays all of them, while `/prabandham` accepts canonical titles, the book's transliterations, and Tamil titles. `/azhwar` accepts English author names and Tamil author names.

**Book 1 — Mudalayiram / The First Thousand (10 works):** Tiruppallandu (1–12), Periyalvar Tirumozhi (13–473), Tiruppavai (474–503), Nachiyar Tirumozhi (504–646), Perumal Tirumozhi (647–751), Tirucchanda Viruttam (752–871), Tirumalai (872–916), Tiruppalliyezhuchi (917–926), Amalanadhipiran (927–936), Kanninun Siruthambu (937–947).

**Book 2 — Irandam Ayiram / The Second Thousand (3 works):** Periya Tirumozhi (948–2031), Tirukkuruntandakam (2032–2051), Tiruneduntandakam (2052–2081).

**Book 3 — Munram Ayiram / The Third Thousand (1 work):** Tiruvaymozhi (2791–3892).

**Book 4 — Iyarppa / The Prose Works (11 works):** Mudhal Tiruvandadi (2082–2181), Irandam Tiruvandadi (2182–2281), Moondram Tiruvandadi (2282–2381), Nanmugan Tiruvandadi (2382–2477), Tiruviruttam (2478–2577), Tiruvasiriyam (2578–2584), Periya Tiruvandadi (2585–2671), Tiruvezhukootrirukkai (2672), Siriya Tirumadal (2673–2712), Periya Tirumadal (2713–2790), Ramanuja Nootrandhadhi (3893–4000).

The Book 3 and Book 4 titles are printed in that book-section order even though the canonical number sequence interleaves the Iyarppa compositions before Tiruvaymozhi. The ranges still form one exact, non-overlapping partition of positions 1–4000. Ramanuja Nootrandhadhi is the 25th work in the source's contents, but it is by Thiruvarangathamudanar and is marked as an **Acharya Prabandham**, not one of the 12 Alvars' compositions.

## Slash commands

- `/pasuram number` — look up a sequence number; incomplete entries show their index metadata without inventing text.
- `/random` — select a complete Tamil/English pair.
- `/search query` — search available Tamil, English, work, and author text.
- `/azhwar name` — browse available entries by author (the command also includes the Acharya author).
- `/prabandham name` — browse by work (canonical, source-book, or Tamil title).
- `/prabandhams` — catalogue all 25 works in the same order as the uploaded book, with authors, Tamil titles, ranges, printed page references, and per-work text coverage.
- `/daily` — preview the next available scheduled entry after the saved cursor.
- `/library` — show index and language coverage counts.
- `/guide` — command guide and accuracy note.

Paged browse/search results show English previews; use `/pasuram` for the full text. Long text is split into Discord-safe messages.

## Preserved configuration

`config.json` preserves the configured channel ID `1574973096392396850`, timezone `Asia/Kolkata`, and six daily times: **06:00, 09:00, 12:00, 15:00, 18:00, 21:00**. `state.json` carries the existing initial cursor (`last_posted_number: 0`, corresponding to legacy index `-1`). Keep your production state file when replacing code; back it up and do not reset it if the bot has already posted in production.

## Setup

1. Use Python 3.11 or newer.
2. Create and activate a virtual environment.
3. Install: `python -m pip install -r requirements.txt`.
4. Set `DISCORD_TOKEN` as an environment variable, or copy `.env.example` to `.env` for local use and replace the placeholder. **Never commit `.env` or a token.**
5. Confirm the channel ID and times in `config.json`.
6. Give the bot View Channel, Send Messages, and Embed Links permissions in the target channel. Invite it with the `bot` and `applications.commands` scopes.
7. Run `python validate_data.py` and `pytest -q`.
8. Start with `python main.py`.

Application commands are synced globally on startup. Discord propagation may take time. This repository's CI workflow checks Python compilation, dataset invariants, automated tests, and slash-command import/registration. CI cannot validate your token, invite scopes, channel permissions, or live Discord delivery.

## GitHub upload and secret

Upload the **contents** of this folder to the repository root. In GitHub, add a repository Actions secret named `DISCORD_TOKEN` if you later run the bot in an automated workflow. The included workflow currently performs validation only; it does not launch a permanent bot process. For six scheduled posts at the configured local times, use a continuously running host or a scheduler with reliable timezone support. GitHub Actions cron is not guaranteed to execute at an exact minute.

## Known limitations and next work

1. Recover and source-check the 313 records with neither language field and the nine English-only records.
2. Proofread every existing Tamil stanza against the uploaded Sri Rama Bharati edition or another authoritative primary text. Current automated checks validate structure and sequence, not theological or textual correctness.
3. Proofread every English translation against its identifiable published edition and confirm redistribution rights before publishing the whole text corpus. Project Madurai's notice says its e-text can be freely distributed when the original header page is kept intact; see `sources/PROJECT_MADURAI_NOTICE.txt`. Keep that notice/header with any redistributed Project Madurai text and check any other source's terms separately.
4. Add transliteration in a later, separately audited phase.
5. After GitHub Actions passes, perform a live Discord test with your own token and target channel. No local live Discord API test is claimed in this package.

**No 100% accuracy claim is made.** The package is designed to expose its unresolved material rather than silently manufacture it.

## Source notes

The primary uploaded reference was *The Sacred Book of Four Thousand: Nalayira Divya Prabandham*, Sri Rama Bharati (2000). Project Madurai Tamil and English e-texts are recorded on each entry and in `sources/SOURCE_INDEX.json`. The Project Madurai English Part 4 contents list Tiruvāymoḻi at 2791–3892 and Rāmānuja Nūṟṟandhādi at 3893–4000; source content also identifies the Hart translation. Review the redistribution notice before public release.

### Posting delivery semantics

The scheduler persists the cursor after the embed and all text chunks have been sent. If the process stops after Discord accepts a message but before `state.json` is atomically replaced, that same Pasuram can be sent again after restart. Discord does not provide a transaction spanning message delivery and local-file persistence; the bot therefore provides practical at-least-once delivery, not a mathematical exactly-once guarantee.
