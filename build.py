#!/usr/bin/env python3
"""把 code_dictionary.csv 聚合成緊湊的 data.js（供靜態網頁離線載入）。

聚合單位：(type, code)。同一代碼跨子庫(CKD/HMD/KTX/PD)、跨來源表的列會合併，
名稱去重並標記主要名稱(is_primary_name=1)。每月重跑 nephDB-codedict 後重跑本檔即可。

另併入「醫令」類：門診／急診／住院醫令檔的 醫令院內碼＋醫令名稱 去重（需 duckdb）。

用法：uv run --no-project --with duckdb python3 build.py
"""
import csv
import json
import os
from collections import defaultdict
from pathlib import Path

_HERE = Path(__file__).resolve().parent
# 字典主檔（SSOT，ADR-0014）＝ Space2_Rule/代碼字典/code_dictionary.csv。
# 本目錄不再留副本；優先序：環境變數 → 工作區主檔 → 本地檔（供 repo 單獨 clone 時使用）。
_MASTER = _HERE.parent / "code_dictionary.csv"


def _resolve_csv():
    env = os.environ.get("NEPHDB_CODEDICT")
    if env:
        return Path(env)
    if _MASTER.exists():
        return _MASTER
    return _HERE / "code_dictionary.csv"


CSV = _resolve_csv()
OUT = _HERE / "data.js"

# 醫令來源（原始醫令檔，含病人資料，只取 代碼＋名稱，不進版控）
_ORDERS_DIR = Path(os.environ.get("NEPHDB_ORDERS_DIR", _HERE.parents[2] / "Space1_Data"))
ORDER_SOURCES = [  # (檔名, 代碼欄, 來源標籤)
    ("LLM_門診醫令檔.csv", "醫令院內碼", "門診"),
    ("LLM_急診醫令檔.csv", "醫令院內碼", "急診"),
    ("CKD_住院醫令.csv", "醫令代碼", "住院"),
]


def load_orders():
    """醫令院內碼 + 醫令名稱 去重 → 醫令類 entries。找不到檔案或沒裝 duckdb 就跳過。"""
    found = [(_ORDERS_DIR / f, col, src) for f, col, src in ORDER_SOURCES
             if (_ORDERS_DIR / f).exists()]
    if not found:
        print(f"orders : 找不到醫令檔（{_ORDERS_DIR}），略過醫令類")
        return []
    try:
        import duckdb
    except ImportError:
        print("orders : 未安裝 duckdb，略過醫令類（用 uv run --with duckdb）")
        return []
    union = " UNION ALL ".join(
        f"SELECT trim(\"{col}\") AS code, trim(\"醫令名稱\") AS name, '{src}' AS src "
        f"FROM read_csv('{str(path).replace(chr(39), chr(39)*2)}', all_varchar=true)"
        for path, col, src in found)
    rows = duckdb.sql(f"""
        WITH o AS ({union}),
        p AS (SELECT code, name, count(*) AS n, list(DISTINCT src) AS srcs
              FROM o WHERE code <> '' AND name <> '' GROUP BY code, name),
        c AS (SELECT code, sum(n) AS n_code FROM p GROUP BY code)
        SELECT p.code, p.name, p.n, p.srcs, c.n_code,
               ntile(5) OVER (ORDER BY c.n_code) AS f
        FROM p JOIN c USING (code)
    """).fetchall()

    by_code = defaultdict(list)
    for code, name, n, srcs, n_code, f in rows:
        by_code[code].append((name, n, srcs, n_code, f))
    out = []
    for code, items in by_code.items():
        items.sort(key=lambda x: -x[1])
        doms = sorted({s for it in items for s in it[2]}, key=["門診", "急診", "住院"].index)
        out.append((items[0][3], {
            "t": "醫令", "c": code, "s": "院內醫令", "n": items[0][0],
            "a": [it[0] for it in items[1:]], "d": doms,
            "f": max(it[4] for it in items),  # ntile 以代碼為單位，同代碼各列相同
        }))
    print(f"orders : {len(out)} 個醫令碼 <- {', '.join(f.name for f, _, _ in found)}")
    return out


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
        freq = max((to_int(r["freq_rank"]) for r in rows), default=0)

        first = rows[0]
        e = {
            "t": typ,
            "c": code,
            "s": first.get("code_system", ""),
            "n": primary,
            "a": aliases,
            "d": domains,
            "f": freq,
        }
        # 選填欄位（取第一個非空值）
        for key, col in (("atc", "atc_code"), ("dc", "drug_class"),
                         ("sp", "specimen"), ("u", "unit")):
            val = next((r[col].strip() for r in rows if r.get(col, "").strip()), "")
            if val:
                e[key] = val
        entries.append((n_records, e))

    entries.extend(load_orders())

    # 預設排序：常用程度(freq) 高者在前，再依記錄數。
    # 記錄數／病人數只用來排序，不寫進 data.js（公開網頁不揭露院內使用量與小人數）。
    entries.sort(key=lambda x: (-x[1]["f"], -x[0]))
    entries = [e for _, e in entries]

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
