# NephDB Dictionary 速查

輸入代碼或名稱即可**模糊搜尋** nephDB 的代碼字典（檢驗 / 檢查 / 藥物 / 診斷 / 透析中給藥 / 醫令）。
全離線、本機搜尋，單檔網頁，無需後端。

## 使用方式

**其他人可以直接用：**

1. 下載 / clone 本 repo
2. 直接雙擊開啟 `index.html`（不需架站、不需網路）

或啟用 GitHub Pages 後用網址開啟。

### 搜尋

- 代碼或名稱皆可，中英混合
- 多關鍵字以空格分隔 = AND（例：`amlo bena` → Amlodipine + Benazepril 複方）
- 命中字黃色高亮；**點代碼即複製**
- 上方 chip 可依類型篩選；右側顯示符合筆數
- 排序：完全相符 > 代碼前綴 > 包含 > 別名 > 模糊，再依常用程度（freq_rank 1–5）

> 註：字典使用院內縮寫，例如肌酸酐存為 `CRE`（非 "creatinine"）。建議用代碼或縮寫查。

## 檔案

| 檔案 | 說明 |
|---|---|
| `index.html` | 搜尋頁（內嵌 CSS/JS） |
| `data.js` | 預先聚合的字典資料（`window.DICT`），由 `build.py` 產生 |
| `build.py` | 把代碼字典主檔聚合成 `data.js` |

原始 CSV 未納入版控，**本目錄也不再留副本**（2026-09-06，ADR-0014「副本即漂移」）。

## 資料來源

`build.py` 依序尋找，取第一個找到的：

1. 環境變數 `NEPHDB_CODEDICT` 指定的路徑
2. **工作區主檔** `Space2_Rule/代碼字典/code_dictionary.csv`（SSOT，正常情況走這條）
3. 本目錄的 `code_dictionary.csv`（供本 repo 單獨 clone、脫離工作區時使用）

執行時會印出 `source:` 實際讀到哪一份，確認沒讀錯副本。

### 醫令類

另從工作區 `Space1_Data/` 的三個醫令檔取 **代碼＋名稱** 去重後併入（類別「醫令」，搜尋前綴 `order`）：

| 檔案 | 代碼欄 | 來源標籤 |
|---|---|---|
| `LLM_門診醫令檔.csv` | 醫令院內碼 | 門診 |
| `LLM_急診醫令檔.csv` | 醫令院內碼 | 急診 |
| `CKD_住院醫令.csv` | 醫令代碼 | 住院 |

- 同一代碼多個名稱：開立次數最多者為主名稱，其餘列為別名
- 常用程度＝依開立次數分五等（ntile）；次數本身不寫進 `data.js`
- 原始醫令檔含病人資料，不進版控；可用環境變數 `NEPHDB_ORDERS_DIR` 指定目錄。找不到檔案時略過醫令類

## 更新資料

主檔由 skill `nephdb-dictionary-update` 每月重跑產生，**不需要手動複製 CSV 過來**。
主檔更新後直接重跑：

```bash
uv run --no-project --with duckdb python3 build.py
```

即重新產生 `data.js`。
