from __future__ import annotations

import csv
from pathlib import Path

from library import load_database, load_composition_catalog, is_available

ROOT = Path(__file__).resolve().parent
rows = load_database(ROOT / "data" / "pasurams.json")
nums = [r["number"] for r in rows]
assert nums == list(range(1, 4001)), "Sequence is not exactly 1..4000"
assert len({r["number"] for r in rows}) == 4000, "Duplicate numbers"
assert all(r.get("prabandham") and r.get("author") for r in rows), "Missing attribution"
assert all(
    isinstance(r.get("composition_range"), list)
    and len(r["composition_range"]) == 2
    and r["composition_range"][0] <= r["number"] <= r["composition_range"][1]
    for r in rows
), "Invalid composition-range metadata"
assert all(
    r.get("attribution_verification") == "composition_range_checked_against_uploaded_book_and_project_madurai_contents"
    for r in rows
), "Missing attribution provenance"
assert all(
    r.get("tamil_verification") in {
        "not_individually_compared_with_primary_text",
        "transcribed_from_project_madurai_part4_tamil_not_compared_with_uploaded_book",
    }
    for r in rows
), "Unexpected Tamil verification claim"
assert all(
    r.get("english_verification") in {
        "not_individually_compared_with_published_translation",
        "transcribed_from_project_madurai_part4_english_not_compared_with_uploaded_book",
    }
    for r in rows
), "Unexpected English verification claim"
assert all(r.get("source_urls", {}).get("tamil") and r.get("source_urls", {}).get("english") for r in rows), "Missing source URLs"
assert all((r.get("available") is False) or is_available(r) for r in rows), "Availability mismatch"
assert all(not r.get("transliteration", "").strip() for r in rows), "Transliteration unexpectedly populated; audit it before release"

# Validate all 25 works from the uploaded source book's Contents pages.
composition_catalog = load_composition_catalog(ROOT / "data" / "composition_index.json")
assert len(composition_catalog) == 25
assert [c["book_order"] for c in composition_catalog] == list(range(1, 26))
assert sum(c["author_category"] == "Alvar" for c in composition_catalog) == 24
assert sum(c["author_category"] == "Acharya" for c in composition_catalog) == 1
assert all(r.get("prabandham_tamil") and r.get("author_tamil") for r in rows), "Missing Tamil composition/author metadata"
assert all(r.get("book_section") and r.get("book_contents_order") and r.get("book_printed_page") for r in rows), "Missing book contents metadata"
assert all(r.get("composition_metadata_status") == "mapped_to_uploaded_book_contents_and_project_madurai_range" for r in rows), "Missing composition metadata provenance"

# CSV is kept in the uploaded book's Contents order; ranges are validated in sequence order.
with (ROOT / "data" / "composition_index.csv").open(encoding="utf-8-sig", newline="") as handle:
    compositions_csv = list(csv.DictReader(handle))
assert len(compositions_csv) == 25, f"Expected 25 composition entries; got {len(compositions_csv)}"
assert [int(c["book_order"]) for c in compositions_csv] == list(range(1, 26))
assert all(c["prabandham"] == c["canonical_name"] for c in compositions_csv)
next_expected = 1
for composition in sorted(compositions_csv, key=lambda c: int(c["start_number"])):
    start, end = int(composition["start_number"]), int(composition["end_number"])
    assert start == next_expected, f"Composition gap/overlap before {composition['prabandham']}"
    assert end >= start, f"Invalid range for {composition['prabandham']}"
    for number in range(start, end + 1):
        row = rows[number - 1]
        assert row["prabandham"] == composition["prabandham"], f"Work mismatch at {number}"
        assert row["author"] == composition["author"], f"Author mismatch at {number}"
        assert row["composition_type"] == composition["composition_type"], f"Type mismatch at {number}"
        assert row["composition_range"] == [start, end], f"Range mismatch at {number}"
        assert row["book_section"] == composition["book_section"], f"Book section mismatch at {number}"
        assert row["book_contents_order"] == int(composition["book_order"]), f"Book contents order mismatch at {number}"
        assert row["book_printed_page"] == int(composition["book_printed_page"]), f"Printed page mismatch at {number}"
    next_expected = end + 1
assert next_expected == 4001, "Composition index does not cover 1..4000"

# The audit is verse-indexed and must reconcile exactly with the dataset.
with (ROOT / "data" / "verification_audit.csv").open(encoding="utf-8-sig", newline="") as handle:
    audit = list(csv.DictReader(handle))
assert len(audit) == 4000, f"Expected 4,000 verification rows; got {len(audit)}"
assert [int(a["number"]) for a in audit] == nums, "Verification audit order/coverage mismatch"
for row, audit_row in zip(rows, audit):
    assert audit_row["prabandham"] == row["prabandham"]
    assert audit_row["author"] == row["author"]
    assert (audit_row["tamil_present"] == "True") == bool(row.get("tamil", "").strip())
    assert (audit_row["english_present"] == "True") == bool(row.get("english", "").strip())
    assert audit_row["tamil_verification"] == row["tamil_verification"]
    assert audit_row["english_verification"] == row["english_verification"]

incomplete_numbers = [r["number"] for r in rows if not is_available(r)]
with (ROOT / "data" / "missing_pasurams.csv").open(encoding="utf-8-sig", newline="") as handle:
    missing_rows = list(csv.DictReader(handle))
assert [int(r["number"]) for r in missing_rows] == incomplete_numbers, "Incomplete-Pasuram list does not match dataset"
for row in rows:
    assert bool(row.get("available")) == is_available(row), f"Availability flag mismatch at {row['number']}"
    if not is_available(row):
        assert bool(row.get("tamil", "").strip()) or bool(row.get("english", "").strip()) or row["number"] in incomplete_numbers

# Known source alignment correction: Project Madurai Part 4 Tamil labels 2971–3883
# correspond to canonical English/global labels 2980–3892. This mapping is
# a numbering correction, not proof-reading of all verses.
for number in range(2980, 3893):
    row = rows[number - 1]
    assert row.get("tamil_source_displayed_number") == number - 9, f"Tamil source alignment metadata missing at {number}"
    assert is_available(row), f"Expected aligned Tamil/English pair at {number}"
for number in range(2971, 2980):
    row = rows[number - 1]
    assert not row.get("tamil", "").strip() and row.get("english", "").strip(), f"Expected English-only gap at {number}"

available_count = sum(is_available(r) for r in rows)
partial_count = sum(bool(r.get("tamil", "").strip()) != bool(r.get("english", "").strip()) for r in rows)
empty_count = sum(not r.get("tamil", "").strip() and not r.get("english", "").strip() for r in rows)
print("DATA VALIDATION PASSED")
print(f"Numbered positions: {len(rows)}")
print(f"Composition index entries: {len(composition_catalog)} (25 works; exact 1..4000 coverage; source order retained)")
print(f"Complete Tamil/English pairs: {available_count}")
print(f"Partial language records: {partial_count}")
print(f"Positions missing both languages: {empty_count}")
print(f"Incomplete records total: {len(incomplete_numbers)}")
print("Verse-by-verse Tamil verification: 0")
print("Verse-by-verse English verification: 0")
print("Transliteration present: 0 (deferred)")
print("Verification audit: reconciled across all 4,000 positions")
