#!/usr/bin/env python3
"""Import product identifiers from public manufacturer catalogs."""
import base64
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent / "chipsets"
QUALCOMM = "https://www.qualcomm.com/smartphones/products"
QUALCOMM_API = "https://prdgraphql.www.qualcomm.com/graphql"
SAMSUNG = "https://semiconductor.samsung.com/technologies/image-processing/"
UNISOC = "https://www.unisoc.com/en/product/SmartPhoneUS"
EXYNOS_KERNEL = "https://android.googlesource.com/kernel/common/+/refs/heads/android-mainline/drivers/soc/samsung/exynos-chipid.c?format=TEXT"
QUERY = """
query GetDxComparisonTable($searchInput: InterceptorSearchInput!,
                           $headingsInput: [String]!, $aggregateHeadings: Boolean) {
  getDxComparisonTable(searchInput: $searchInput, headingsInput: $headingsInput,
                       aggregateHeadings: $aggregateHeadings) {
    numberFound
    products { title specifications { title values { value } } }
  }
}
"""


def fetch(url, payload=None):
    headers = {"User-Agent": "Mozilla/5.0"}
    data = None
    if payload is not None:
        headers.update({"Content-Type": "application/json",
                        "Origin": "https://www.qualcomm.com", "Referer": QUALCOMM})
        data = json.dumps(payload).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=40) as response:
        return response.read().decode("utf-8")


def qualcomm():
    # Read the product IDs from the same public comparison-page model.
    components = json.loads(fetch(QUALCOMM + ".model.json"))[":items"]["root"][":items"]["responsivegrid"][":items"]
    product_ids = sorted({product for item in components.values()
                          for product in item.get("productPIMIds", [])})
    if not product_ids:
        raise ValueError("Qualcomm product list unavailable")
    variables = {
        "headingsInput": [], "aggregateHeadings": False,
        "searchInput": {
            "facetFields": ["specificationsProductFinder"],
            "filterFields": [
                {"field": "publishingApplication", "values": ["WWW-AEM"]},
                {"field": "isActive", "values": ["True"]},
                {"field": "resourceType", "values": ["Products"]},
                {"field": "pimProductIds", "values": product_ids},
            ],
            "start": 0, "rows": 1000,
            "resourceFields": ["title", "url", "pimProductIds", "specificationsObject",
                               "entityId", "publishedOn", "resourceType", "resourceSubType"],
        },
    }
    table = json.loads(fetch(QUALCOMM_API, {"query": QUERY, "variables": variables}))["data"]["getDxComparisonTable"]
    if len(table["products"]) != table["numberFound"] or not table["products"]:
        raise ValueError("Qualcomm catalog incomplete")
    for product in table["products"]:
        name = re.sub(r"\s+(?:Mobile Platform|Processor|Platform)$", "", product["title"].strip())
        name = name.removeprefix("Qualcomm ") if name.startswith("Qualcomm Snapdragon") else name
        if not name:
            continue
        for spec in product["specifications"]:
            if spec["title"] == "Part Number(s)":
                for item in spec["values"]:
                    code = item["value"].strip()
                    if re.fullmatch(r"[A-Za-z0-9]+(?:[- ][A-Za-z0-9.]+)*", code) and any(c.isdigit() for c in code):
                        yield "Qualcomm", code, name, "catalog"


def samsung():
    page = fetch(SAMSUNG)
    pairs = re.findall(r'<h5>\s*(Exynos[^<]+)</h5>\s*<div class="specs">\s*<div>\s*<dl>\s*<dt>Part Number</dt>\s*<dd>([^<]+)</dd>', page)
    if not pairs:
        raise ValueError("Samsung product list unavailable")
    for name, code in pairs:
        yield "Samsung", code.strip(), name.strip(), "catalog"


def samsung_kernel():
    # The Samsung-contributed Android kernel driver reports these SoC names
    # through sysfs and identifies the exact hardware product IDs.
    source = base64.b64decode(fetch(EXYNOS_KERNEL)).decode("utf-8")
    pairs = re.findall(r'\{\s*"(EXYNOS\d+)"\s*,\s*(0x[0-9A-Fa-f]+)\s*\}', source)
    if not pairs:
        raise ValueError("Exynos chip ID table unavailable")
    for code, product_id in pairs:
        number = int(code.removeprefix("EXYNOS"))
        name = f"Exynos {number}"
        for identifier in (code, product_id):
            yield "Samsung", identifier, name, "android-kernel"


def unisoc():
    page = fetch(UNISOC)
    codes = re.findall(r'<p title="([^"]+)" class="title"', page)
    if not codes:
        raise ValueError("UNISOC product list unavailable")
    for code in codes:
        if re.fullmatch(r"(?:T|SC|S)\d{3,5}[A-Z]?", code):
            yield "UNISOC", code, "UNISOC " + code, "catalog"


def natural_key(value):
    return tuple(int(part) if i % 2 else part.casefold()
                 for i, part in enumerate(re.split(r"([0-9]+)", value)))


def render(brand, rows):
    lines = [json.dumps(dict(model=model, name=name, source=source), ensure_ascii=False)
             for model, name, source in sorted(rows, key=lambda row: (natural_key(row[1]), natural_key(row[0]), row))]
    return ('{\n  "brand": ' + json.dumps(brand, ensure_ascii=False)
            + ',\n  "chipsets": [\n    ' + ',\n    '.join(lines) + '\n  ]\n}\n')


def merge(rows):
    existing, files, paths = {}, {}, {}
    for path in sorted(ROOT.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        brand = data["brand"]
        values = {(r["model"], r["name"], r["source"]) for r in data["chipsets"]}
        files[path] = (brand, values)
        paths[brand] = path
        for code, name, source in values:
            key = brand, code.casefold()
            if key in existing:
                raise ValueError(f"Duplicate chipset identifier: {key}")
            existing[key] = name

    candidates = defaultdict(set)
    for brand, code, name, source in rows:
        candidates[(brand, code.casefold())].add((code, name, source))

    added = conflicts = 0
    for key, entries in sorted(candidates.items()):
        brand, _ = key
        names = {name for _, name, _ in entries}
        if len(names) > 1:
            conflicts += 1
            print(f"Ambiguous: {brand} {sorted(entries)}")
            continue
        code, name, source = min(entries)
        if key in existing:
            if existing[key] != name:
                conflicts += 1
                print(f"Conflict: {brand} {code}: {existing[key]!r} vs {name!r}")
            continue
        path = paths.setdefault(brand, ROOT / (brand.casefold().replace(" ", "-") + ".json"))
        file_brand, values = files.setdefault(path, (brand, set()))
        if file_brand != brand:
            raise ValueError(f"Brand filename collision: {path}")
        values.add((code, name, source))
        added += 1
    for path, (brand, values) in files.items():
        content = render(brand, values)
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    print(f"{added} added, {conflicts} conflicts; {sum(len(v) for _, v in files.values())} total identifiers")


if __name__ == "__main__":
    rows = []
    failed = False
    for collect in (qualcomm, samsung, samsung_kernel, unisoc):
        try:
            batch = list(collect())
            if not batch:
                raise ValueError("No identifiers returned")
            rows.extend(batch)
            print(f"{collect.__name__}: {len(batch)} source mappings")
        except Exception as error:
            failed = True
            print(f"{collect.__name__}: {error}")
    if not rows:
        raise SystemExit("No source data; catalog unchanged")
    merge(rows)
    if failed:
        raise SystemExit(1)
