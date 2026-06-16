# NephDB Dictionary 速查

輸入代碼或名稱即可**模糊搜尋** nephDB 的代碼字典（檢驗 / 檢查 / 藥物 / 診斷 / 透析中給藥）。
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
| `build.py` | 把 `code_dictionary.csv` 聚合成 `data.js` |

`code_dictionary.csv`（原始資料）未納入版控。

## 更新資料

每月重跑 nephDB-codedict 取得新的 `code_dictionary.csv` 後：

```bash
uv run --no-project python3 build.py
```

即重新產生 `data.js`。
