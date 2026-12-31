#!/usr/bin/env python3
"""Add new Google Play records without replacing the independent catalog."""
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

SOURCE = "https://storage.googleapis.com/play_public/supported_devices.csv"
OUTPUT = Path(__file__).resolve().parent / "devices"


def slug(brand):
    name = unicodedata.normalize("NFKC", brand).casefold()
    return re.sub(r"[^\w]+", "-", name).strip("-_") or "unknown"


def read_csv(raw):
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    reader = csv.reader(io.StringIO(raw.decode(encoding), newline=""))
    if next(reader, None) != ["Retail Branding", "Marketing Name", "Device", "Model"]:
        raise ValueError("Unexpected Google Play CSV header")
    rows = {(brand, model, device, name) for brand, name, device, model in reader}
    if len(rows) < 1000:
        raise ValueError("Incomplete Google Play catalog")
    return sorted(rows)


def natural_key(value):
    return tuple(int(part) if i % 2 else part.casefold()
                 for i, part in enumerate(re.split(r"([0-9]+)", value)))


def render(brand, rows):
    lines = [json.dumps(dict(model=model, codename=code, name=name, source=source), ensure_ascii=False)
             for model, code, name, source in sorted(rows, key=lambda row: (natural_key(row[2]), natural_key(row[0]), natural_key(row[1]), row))]
    return ('{\n  "brand": ' + json.dumps(brand, ensure_ascii=False)
            + ',\n  "devices": [\n    ' + ',\n    '.join(lines) + '\n  ]\n}\n')


def identity(model, code, name):
    return (model.casefold(), code.casefold(), "" if model or code else name.casefold())


def merge(rows, output=OUTPUT):
    files, paths, used = {}, {}, {}
    identities, by_model = defaultdict(set), defaultdict(set)
    for path in sorted(output.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        brand = data["brand"]
        values = {(r["model"], r["codename"], r["name"], r["source"]) for r in data["devices"]}
        files[path] = (brand, values)
        paths[brand] = path.stem
        used[unicodedata.normalize("NFKC", path.stem).casefold()] = brand
        for model, code, name, source in values:
            identities[(brand, identity(model, code, name))].add(name)
            if model:
                by_model[(brand, model.casefold())].add((code, name, path, model, source))

    added = enriched = conflicts = 0
    for brand, model, code, name in rows:
        key = brand, identity(model, code, name)
        if key in identities:
            if name.casefold() not in {n.casefold() for n in identities[key]}:
                conflicts += 1
                print(f"Conflict: {brand} / {model} / {code}: {name!r} vs {sorted(identities[key])!r}")
            continue
        # A manually verified model may not have a codename: enrich it only if
        # the name agrees, and never discard its verified name.
        manual = [r for r in by_model.get((brand, model.casefold()), ()) if not r[0] and r[4]=="manual"]
        if code and manual:
            matching = [r for r in manual if r[1].casefold() == name.casefold()]
            if len(matching) != 1:
                conflicts += 1
                print(f"Conflict: {brand} / {model}: {name!r} vs {sorted(r[1] for r in manual)!r}")
                continue
            _, existing_name, path, existing_model, source = matching[0]
            files[path][1].remove((existing_model, "", existing_name, source))
            files[path][1].add((existing_model, code, existing_name, source))
            by_model[(brand, model.casefold())].remove(matching[0])
            by_model[(brand, model.casefold())].add((code, existing_name, path, existing_model, source))
            identities[(brand, identity(existing_model, "", existing_name))].discard(existing_name)
            if not identities[(brand, identity(existing_model, "", existing_name))]:
                del identities[(brand, identity(existing_model, "", existing_name))]
            identities[key].add(existing_name)
            enriched += 1
            continue
        if brand not in paths:
            folder = slug(brand)
            if folder in used:
                folder += "-" + hashlib.sha256(brand.encode()).hexdigest()[:10]
            if folder in used:
                raise ValueError(f"Duplicate brand filename: {folder}")
            paths[brand] = folder
            used[folder] = brand
        path = output / (paths[brand] + ".json")
        file_brand, values = files.setdefault(path, (brand, set()))
        if file_brand != brand:
            raise ValueError(f"Brand collision: {path}")
        values.add((model, code, name, "google-play"))
        identities[key].add(name)
        if model:
            by_model[(brand, model.casefold())].add((code, name, path, model, "google-play"))
        added += 1

    for path, (brand, values) in files.items():
        content = render(brand, values)
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    print(f"{added:,} added, {enriched:,} codenames filled, {conflicts:,} conflicts; "
          f"{sum(len(v) for _, v in files.values()):,} total records")


def main():
    if len(sys.argv) > 2:
        raise SystemExit("Usage: python3 update-google-play.py [CSV]")
    if len(sys.argv) == 2:
        raw = Path(sys.argv[1]).read_bytes()
    else:
        with urlopen(SOURCE, timeout=60) as response:
            raw = response.read()
    merge(read_csv(raw))


if __name__ == "__main__":
    main()
