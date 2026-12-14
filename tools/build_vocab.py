"""CI only (run once, by hand, from the Actions tab): build heusk/data/vocab_wow.json
from the game's own data tables on wago.tools (frFR + enUS), plus the slang
and class lists already in the file. Prints what it found for each table."""
import csv
import io
import json
import sys
import urllib.request

PRODUCT = sys.argv[1] if len(sys.argv) > 1 else ""
# table -> name columns to take
TABLES = {
    "QuestV2CliTask": ["QuestTitle_lang"],
    "AreaTable": ["AreaName_lang"],
    "Map": ["MapName_lang"],
    "ChrClasses": ["Name_lang"],
    "ChrSpecialization": ["Name_lang", "FemaleName_lang"],
}
LOCALES = ["frFR", "enUS"]


def fetch(table, locale):
    url = f"https://wago.tools/db2/{table}/csv?locale={locale}" + (f"&product={PRODUCT}" if PRODUCT else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Heusk-vocabulary-build"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8-sig"))))


def main():
    path = "heusk/data/vocab_wow.json"
    data = json.load(open(path, encoding="utf-8"))
    terms = set(data["terms"])
    report = []
    for table, cols in TABLES.items():
        for loc in LOCALES:
            try:
                rows = fetch(table, loc)
            except Exception as e:
                report.append(f"{table} {loc}: FAILED ({e})")
                continue
            found = {(r.get(c) or "").strip() for r in rows for c in cols}
            found = {t for t in found if 2 < len(t) <= 80 and not t.startswith(("[", "UNUSED", "zzOLD"))}
            terms |= found
            report.append(f"{table} {loc}: {len(rows)} rows, {len(found)} names")
    data["terms"] = sorted(terms, key=str.lower)
    data["source"] = "wago.tools " + (PRODUCT or "default product") + " + hand-made slang/classes"
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("\n".join(report))
    print("total terms:", len(data["terms"]))


if __name__ == "__main__":
    main()
