# Contributing to NKNU INFO (`nknu-mcp`)

歡迎高師大師生與開源開發者一起維護、擴充這套校園 AI 資訊基礎設施！無論是回報漏抓的系所公告、修正單位別名、改善文件解析，或協助串接未來的校方官方 API，都非常歡迎提交 Issue 或 Pull Request。

## 開發環境設定

需要 Python `3.13` 與 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/loptio/nknu-mcp.git
cd nknu-mcp
uv sync
```

若要開發轉文字管線或執行向量／重排模型，請安裝對應 extras：

```bash
uv sync --extra pipeline
# 如需開發 Playwright 瀏覽器採集：
uv sync --extra browser
```

## 常見貢獻方向

1. **補齊遺漏網站或修正單位別名**：檢查 `config/` 下的單位樹、別名與站點對應設定，或直接開立 [Missing Data Issue](.github/ISSUE_TEMPLATE/missing_site.yml)。
2. **改善文件解析與切段**：針對特殊版面的校內 PDF、表格或公告頁面改善 `src/nknu/totext/` 與 `src/nknu/content/` 並附上精簡去識別化測試夾具（fixture）。
3. **官方資料源整合**：協助將原本仰賴爬蟲的校內資訊源逐步切換為穩定、結構化的官方 API／開放資料。

## 程式碼規範與必要檢查

提交 Pull Request 前，請務必執行以下檢查並確保全部通過：

```bash
# 1. 程式碼風格檢查
uv run ruff check src tests

# 2. 執行自動化測試
uv run pytest

# 3. 推送前合規掃描（授權檢查 + 全追蹤檔個資掃描 + TLS 安全檢查）
uv run nknu check
```

## 重要原則

- **隱私優先**：切勿將真實學號、姓名、電話、信箱、身分證字號、校方未公開內部系統或需登入頁面的資料提交進 Git（`nknu check` 會自動阻擋個資）。
- **禮貌採集**：所有新增爬蟲必須遵守 `robots.txt`、維持單站限速且絕不繞過登入或存取控制。
- **授權相容**：專案採 Apache-2.0 授權，請勿引入 GPL / AGPL 授權依賴套件。
