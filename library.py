from __future__ import annotations
import csv, json, random, re
from pathlib import Path
from typing import Any

EXPECTED_TOTAL = 4000

class DataError(RuntimeError):
    pass

def load_database(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError(f"Could not load {p}: {exc}") from exc
    rows = raw.get("pasurams") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        raise DataError("Dataset must be an object with a 'pasurams' list")
    by_number: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise DataError("Every pasuram record must be an object")
        n = row.get("number")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= EXPECTED_TOTAL:
            raise DataError(f"Invalid pasuram number: {n!r}")
        if n in by_number:
            raise DataError(f"Duplicate pasuram number: {n}")
        by_number[n] = row
    # A complete numbered index is expected, even if some text rows are marked unresolved.
    missing_positions = sorted(set(range(1, EXPECTED_TOTAL + 1)) - set(by_number))
    if missing_positions:
        raise DataError(f"Dataset index is missing {len(missing_positions)} numbered positions")
    return [by_number[n] for n in range(1, EXPECTED_TOTAL + 1)]


def load_composition_catalog(path: str | Path) -> list[dict[str, Any]]:
    """Load and validate the source-book composition catalogue."""
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError(f"Could not load composition catalogue {p}: {exc}") from exc
    items = data.get("compositions") if isinstance(data, dict) else None
    if not isinstance(items, list) or len(items) != 25:
        raise DataError("Composition catalogue must contain exactly 25 works")
    ordered = sorted(items, key=lambda item: int(item["start_number"]))
    expected = 1
    for item in ordered:
        start, end = int(item["start_number"]), int(item["end_number"])
        if start != expected or end < start:
            raise DataError(f"Composition ranges are not contiguous at {item.get('canonical_name')}")
        if int(item.get("verse_count", -1)) != end - start + 1:
            raise DataError(f"Wrong count for composition {item.get('canonical_name')}")
        if not item.get("canonical_name") or not item.get("author") or not item.get("tamil_title"):
            raise DataError("Composition metadata is missing a canonical name, author, or Tamil title")
        expected = end + 1
    if expected != EXPECTED_TOTAL + 1:
        raise DataError("Composition ranges do not cover positions 1–4000")
    return sorted(items, key=lambda item: int(item["book_order"]))


def composition_coverage(rows: list[dict[str, Any]], catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return source-order works with text coverage calculated from the dataset."""
    out = []
    for item in catalog:
        members = [r for r in rows if item["start_number"] <= r["number"] <= item["end_number"]]
        out.append({
            **item,
            "tamil_present": sum(bool(str(r.get("tamil", "")).strip()) for r in members),
            "english_present": sum(bool(str(r.get("english", "")).strip()) for r in members),
            "complete_pairs": sum(is_available(r) for r in members),
            "missing_both": sum(not str(r.get("tamil", "")).strip() and not str(r.get("english", "")).strip() for r in members),
        })
    return out


def is_available(row: dict[str, Any]) -> bool:
    explicitly_disabled = row.get("available") is False
    return (not explicitly_disabled) and bool(
        str(row.get("tamil", "")).strip() and str(row.get("english", "")).strip()
    )

def find_by_number(rows: list[dict[str, Any]], number: int) -> dict[str, Any] | None:
    if not isinstance(number, int) or isinstance(number, bool):
        return None
    if 1 <= number <= len(rows):
        row = rows[number - 1]
        return row if row.get("number") == number else None
    return None

def search_rows(rows: list[dict[str, Any]], query: str, limit: int = 5) -> list[dict[str, Any]]:
    q = re.sub(r"\s+", " ", query).strip().casefold()
    if not q:
        return []
    results = []
    for row in rows:
        blob = " ".join(str(row.get(k, "")) for k in ("tamil", "english", "prabandham", "author", "prabandham_tamil", "author_tamil")).casefold()
        if q in blob and is_available(row):
            results.append(row)
            if len(results) >= max(1, min(limit, 20)):
                break
    return results

def available_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if is_available(r)]

def random_row(rows: list[dict[str, Any]], rng: random.Random | None = None) -> dict[str, Any] | None:
    items = available_rows(rows)
    return (rng or random).choice(items) if items else None

def next_available(rows: list[dict[str, Any]], last_number: int) -> dict[str, Any] | None:
    for row in rows:
        if row["number"] > last_number and is_available(row):
            return row
    return None

def by_author(rows: list[dict[str, Any]], author: str, catalog: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    q = re.sub(r"\s+", " ", author).strip().casefold()
    aliases = {q}
    if catalog:
        for item in catalog:
            names = [item.get("author", ""), item.get("author_tamil", ""), *item.get("author_aliases", [])]
            if q in {re.sub(r"\s+", " ", str(name)).strip().casefold() for name in names if name}:
                aliases.add(str(item.get("author", "")).casefold())
                break
    return [r for r in rows if str(r.get("author", "")).casefold() in aliases and is_available(r)]

def by_work(rows: list[dict[str, Any]], work: str, catalog: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    q = re.sub(r"\s+", " ", work).strip().casefold()
    aliases = {q}
    if catalog:
        for item in catalog:
            names = [item.get("canonical_name", ""), item.get("book_title", ""), item.get("tamil_title", ""), *item.get("aliases", [])]
            if q in {re.sub(r"\s+", " ", str(name)).strip().casefold() for name in names if name}:
                aliases.add(str(item.get("canonical_name", "")).casefold())
                break
    return [r for r in rows if str(r.get("prabandham", "")).casefold() in aliases and is_available(r)]
