#!/usr/bin/env python3
"""researchmap API から教員全員の業績データを取得して data/researchmap/<ID>/ に保存する。

使い方:  python scripts/fetch_researchmap.py
対象の researchmap ID は content/site.yaml の researchmap_ids に書く。
取得に失敗したカテゴリは既存のファイルをそのまま残す（ビルドは前回のデータで続行できる）。
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = ROOT / "data" / "researchmap"
CATEGORIES = [
    "published_papers", "presentations", "misc", "books_etc", "awards",
    "industrial_property_rights", "research_projects", "research_interests",
]
UA = "uy-cs-aslab.github.io site builder (+https://github.com/uy-cs-aslab/uy-cs-aslab.github.io)"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_all(rid, cat):
    items, start = [], 1
    while True:
        d = get(f"https://api.researchmap.jp/{rid}/{cat}?limit=1000&start={start}")
        got = d.get("items", [])
        items += got
        total = d.get("total_items", len(items))
        if not got or len(items) >= total:
            break
        start += len(got)
        time.sleep(0.5)
    return {"total_items": len(items), "items": items}


def main():
    site = yaml.safe_load((ROOT / "content" / "site.yaml").read_text(encoding="utf-8"))
    failed = []
    for rid in site["researchmap_ids"]:
        out = BASE / rid
        out.mkdir(parents=True, exist_ok=True)
        for cat in CATEGORIES:
            try:
                data = fetch_all(rid, cat)
                (out / f"{cat}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"{rid}/{cat}: {data['total_items']}")
            except urllib.error.HTTPError as e:
                if e.code == 404:  # カテゴリにデータがない
                    (out / f"{cat}.json").write_text('{"total_items": 0, "items": []}', encoding="utf-8")
                    print(f"{rid}/{cat}: 0")
                else:
                    failed.append((rid, cat, e))
            except Exception as e:  # noqa: BLE001
                failed.append((rid, cat, e))
            time.sleep(0.5)
    for rid, cat, e in failed:
        print(f"WARNING: {rid}/{cat} の取得に失敗（前回のデータを使用）: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
