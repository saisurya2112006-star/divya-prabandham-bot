import json
from pathlib import Path
from collections import Counter

DATA = Path("data/pasurams.json")
EXPECTED = 4000

def main():
    if not DATA.exists():
        raise SystemExit("STOP: data/pasurams.json is missing.")
    records = json.loads(DATA.read_text(encoding="utf-8")).get("pasurams", [])
    numbers = [p.get("number") for p in records]
    valid = [n for n in numbers if isinstance(n, int) and 1 <= n <= EXPECTED]
    counts = Counter(valid)
    missing = sorted(set(range(1, EXPECTED + 1)) - set(valid))
    duplicates = sorted(n for n, count in counts.items() if count > 1)
    bad_text = [p.get("number") for p in records
                if not isinstance(p.get("tamil"), str) or not p["tamil"].strip()
                or not isinstance(p.get("english"), str) or not p["english"].strip()]
    print(f"Records: {len(records)} / {EXPECTED}")
    print(f"Missing numbers: {len(missing)}")
    print(f"Duplicate numbers: {duplicates[:30]}")
    print(f"Entries missing Tamil/English: {bad_text[:30]}")
    if len(records) != EXPECTED or missing or duplicates or bad_text:
        print("VALIDATION FAILED — posting must remain disabled.")
        raise SystemExit(1)
    print("Structural validation passed. This does NOT verify textual accuracy or attribution.")

if __name__ == "__main__":
    main()
