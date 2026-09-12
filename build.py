#!/usr/bin/env python3
"""把 code_dictionary.csv 聚合成緊湊的 data.js（供靜態網頁離線載入）。

聚合單位：(type, code)。同一代碼跨子庫(CKD/HMD/KTX/PD)、跨來源表的列會合併，
名稱去重並標記主要名稱(is_primary_name=1)。每月重跑 nephDB-codedict 後重跑本檔即可。

用法：uv run --no-project python3 build.py
"""
import csv
import json
import os
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve().parent
# 字典主檔（SSOT，ADR-0014）＝ Space2_Rule/Dictionary/code_dictionary.csv。
# 本目錄不再留副本；優先序：環境變數 → 工作區主檔 → 本地檔（供 repo 單獨 clone 時使用）。
_MASTER = _HERE.parents[1] / "Space2_Rule" / "Dictionary" / "code_dictionary.csv"


def _resolve_csv():
    env = os.environ.get("NEPHDB_CODEDICT")
    if env:
        return Path(env)
    if _MASTER.exists():
        return _MASTER
    return _HERE / "code_dictionary.csv"


CSV = _resolve_csv()
OUT = _HERE / "data.js"


def to_int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return 0


def main():
    groups = defaultdict(list)
    with open(CSV, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            groups[(row["type"], row["code"])].append(row)

    entries = []
    for (typ, code), rows in groups.items():
        # 收集名稱：主要名稱(is_primary_name=1) 優先，其餘為別名
        name_score = defaultdict(int)   # name -> 累積 n_records，用來挑代表名
        primary_names = {}              # name -> 是否曾被標記為主要
        for r in rows:
            nm = (r["name"] or "").strip()
            if not nm:
                continue
            name_score[nm] += to_int(r["n_records"])
            primary_names[nm] = primary_names.get(nm, False) or r["is_primary_name"] == "1"

        if not name_score:
            continue

        # 主要名稱：在被標記 primary 的名稱中取 n_records 最高者；沒有就取整體最高
        primaries = [n for n in name_score if primary_names.get(n)]
        pool = primaries if primaries else list(name_score)
        primary = max(pool, key=lambda n: name_score[n])
        aliases = sorted((n for n in name_score if n != primary),
                         key=lambda n: -name_score[n])

        domains = sorted({r["domain"] for r in rows if r["domain"]})
        n_records = sum(to_int(r["n_records"]) for r in rows)
        n_patients = sum(to_int(r["n_patients"]) for r in rows)
        freq = max((to_int(r["freq_rank"]) for r in rows), default=0)

        first = rows[0]
        e = {
            "t": typ,
            "c": code,
            "s": first.get("code_system", ""),
            "n": primary,
            "a": aliases,
            "d": domains,
            "nr": n_records,
            "np": n_patients,
            "f": freq,
        }
        # 選填欄位（取第一個非空值）
        for key, col in (("atc", "atc_code"), ("dc", "drug_class"),
                         ("sp", "specimen"), ("u", "unit")):
            val = next((r[col].strip() for r in rows if r.get(col, "").strip()), "")
            if val:
                e[key] = val
        entries.append(e)

    # 預設排序：常用程度(freq) 高者在前，再依記錄數
    entries.sort(key=lambda e: (-e["f"], -e["nr"]))

    payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.DICT=")
        f.write(payload)
        f.write(";\n")

    types = defaultdict(int)
    for e in entries:
        types[e["t"]] += 1
    print(f"source : {CSV}")
    print(f"entries: {len(entries)}  -> {OUT}")
    print("by type:", dict(types))


if __name__ == "__main__":
    main()
