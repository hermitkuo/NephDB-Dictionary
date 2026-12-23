#!/usr/bin/env python3
"""把 code_dictionary.csv 聚合成緊湊的 data.js（供靜態網頁離線載入）。

聚合單位：(type, code)。同一代碼跨子庫(CKD/HMD/KTX/PD)、跨來源表的列會合併，
名稱去重並標記主要名稱(is_primary_name=1)。每月重跑 nephDB-codedict 後重跑本檔即可。

另併入「醫令」類：門診／急診／住院醫令檔的 醫令院內碼＋醫令名稱 去重（需 duckdb）。
另併入健保署「醫療服務給付項目及支付標準」：代碼相同者附上健保中文／英文名稱與支付點數；
院內資料沒出現的健保代碼另列為「健保」類。更新健保檔：加 --fetch-nhi。

用法：uv run --no-project --with duckdb python3 build.py [--fetch-nhi]
"""
import csv
import json
import os
import sys
import urllib.request
from datetime import date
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

# 健保署 醫療服務給付項目及支付標準（data.gov.tw 174450，政府資料開放授權第1版，每日更新）
NHI_CSV = Path(os.environ.get("NEPHDB_NHI", _HERE.parent / "健保支付標準_診療項目.csv"))
NHI_URL = "https://info.nhi.gov.tw/api/iode0000s01/Dataset?rId=A21030000I-D20021-001"
NHI_TYPES = {"醫令", "檢查", "檢驗"}  # 只比對這些類別（ICD 碼與健保碼偶有同字串，不比）


def fetch_nhi():
    tmp = NHI_CSV.with_suffix(".tmp")
    urllib.request.urlretrieve(NHI_URL, tmp)
    with open(tmp, encoding="utf-8-sig") as f:
        head = f.readline()
    if "診療項目代碼" not in head:
        tmp.unlink()
        sys.exit(f"健保檔格式不符，未覆蓋：{head[:80]}")
    tmp.replace(NHI_CSV)
    print(f"nhi    : 已下載 -> {NHI_CSV}")


def load_nhi():
    """代碼 -> {zh, en, pt}；同代碼多列時取今天有效者，否則取生效起日最新者。"""
    if not NHI_CSV.exists():
        print(f"nhi    : 找不到 {NHI_CSV}，略過（可加 --fetch-nhi 下載）")
        return {}
    today = date.today().strftime("%Y%m%d")
    best = {}
    with open(NHI_CSV, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            code = (r["診療項目代碼"] or "").strip()
            if not code:
                continue
            start, end = r["生效起日"].strip(), r["生效迄日"].strip()
            key = (start <= today <= end, start)
            if code not in best or key > best[code][0]:
                best[code] = (key, r)
    out = {code: {"zh": r["中文項目名稱"].strip(), "en": r["英文項目名稱"].strip(),
                  "pt": r["健保支付點數"].strip()} for code, (_, r) in best.items()}
    print(f"nhi    : {len(out)} 個健保代碼 <- {NHI_CSV.name}")
    return out


def attach_nhi(entries, nhi):
    """代碼相同 → 加 hz/he/hp 欄；院內沒有的健保碼 → 新增「健保」類。entries 為 (排序鍵, entry)。"""
    used, hit = set(), 0
    for _, e in entries:
        if e["t"] in NHI_TYPES and e["c"] in nhi:
            x = nhi[e["c"]]
            e["hz"], e["hp"] = x["zh"], x["pt"]
            if x["en"]:
                e["he"] = x["en"]
            used.add(e["c"])
            hit += 1
    extra = []
    for code, x in nhi.items():
        if code in used:
            continue
        e = {"t": "健保", "c": code, "s": "健保支付標準", "n": x["zh"] or x["en"],
             "a": [x["en"]] if (x["en"] and x["zh"]) else [], "d": [], "f": 0, "hp": x["pt"]}
        extra.append((-1, e))
    print(f"nhi    : 院內代碼對上 {hit} 筆；另增健保類 {len(extra)} 筆")
    return entries + extra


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
    if "--fetch-nhi" in sys.argv:
        fetch_nhi()
    entries = attach_nhi(entries, load_nhi())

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
