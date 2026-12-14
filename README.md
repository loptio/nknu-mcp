<div align="center">

<img src="assets/banner.png" alt="NKNU INFO for AI Agent" width="100%" />

<br />

[![Live MCP](https://img.shields.io/badge/MCP-Live%20Endpoint-00b8d9?style=flat-square&logo=modelcontextprotocol&logoColor=white)](https://nknu-mcp.tail3615fc.ts.net)
[![License](https://img.shields.io/badge/License-Apache--2.0-2563eb?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.13-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Corpus](https://img.shields.io/badge/Corpus-146%20Sites%20%C2%B7%20~90K%20Docs-0f766e?style=flat-square)](#architecture)
[![Tests](https://img.shields.io/badge/Tests-6%2C394-16a34a?style=flat-square)](#development)

**面向 AI Agent 的國立高雄師範大學（NKNU）公開校園資訊檢索引擎**  
*Read-only, zero-LLM hybrid retrieval over Model Context Protocol — grounded in original school documents with source URLs and timestamps.*

[Quick Start](#quick-start) · [Benchmarks](#benchmarks) · [Architecture](#architecture) · [MCP Tools & API](#mcp-tools--http-api) · [Self-Hosting](#self-hosting) · [Contributing](CONTRIBUTING.md)

</div>

---

## Overview

**NKNU INFO (`nknu-mcp`)** 將國立高雄師範大學公開網站的公告、法規、課程大綱、課表、行政表單與行事曆，建立為標準化、免登入、唯讀的 **Model Context Protocol (MCP)** 資訊層。任何支援 MCP 的 AI Agent（Claude、ChatGPT、Cursor、VS Code、Gemini 等）皆可直接檢索並閱讀學校原文，不再受限於傳統網頁搜尋的索引盲區與跨校雜訊。

| 項目 | 說明 |
|---|---|
| **公開 MCP 端點** | `https://nknu-mcp.tail3615fc.ts.net/mcp`（Streamable HTTP，免登入、無須 API Key） |
| **公開網頁與搜尋** | `https://nknu-mcp.tail3615fc.ts.net`（支援瀏覽器直查、JSON API 與 `/llms.txt`） |
| **資料規模** | 涵蓋 **146 個網站**、約 **90,000 份文件**、**750,000 個文字片段（chunks）** |
| **自動更新** | 每日 `01:00` 排程增量採集、解析建庫，通過品質閘門逐份核對後無停機切換 |
| **零生成式模型** | 線上服務**不呼叫任何 LLM**，僅使用 `bge-m3` 與 `bge-reranker-v2-m3` 排序，只回傳學校原文、發布日期與原始網址 |

> **非官方聲明**：本專案由高師大學生開源維護，**非國立高雄師範大學官方系統**。重要權益、選課與時程請務必以學校原頁公告為準。

---

## Quick Start

將下方公開端點直接加入你的 AI 助理即可使用（無須登入、金鑰或本機代理程式）：

```text
https://nknu-mcp.tail3615fc.ts.net/mcp
```

### Claude Code

```bash
claude mcp add --transport http --scope user nknu https://nknu-mcp.tail3615fc.ts.net/mcp
```

### Claude Desktop / Claude Web

前往 **Settings → Connectors → Add custom connector**，填入端點網址：

```text
https://nknu-mcp.tail3615fc.ts.net/mcp
```

### Cursor

在 `~/.cursor/mcp.json` 加入：

```json
{
  "mcpServers": {
    "nknu": {
      "url": "https://nknu-mcp.tail3615fc.ts.net/mcp"
    }
  }
}
```

### VS Code（GitHub Copilot / MCP）

在專案 `.vscode/mcp.json` 或使用者設定加入：

```json
{
  "servers": {
    "nknu": {
      "type": "http",
      "url": "https://nknu-mcp.tail3615fc.ts.net/mcp"
    }
  }
}
```

### OpenAI Codex CLI / ChatGPT Desktop

```bash
codex mcp add nknu --url https://nknu-mcp.tail3615fc.ts.net/mcp
```

### Google Gemini CLI

```bash
gemini mcp add --scope user --transport http nknu https://nknu-mcp.tail3615fc.ts.net/mcp
```

<details>
<summary><strong>不支援 MCP 的客戶端？直接使用網頁或 HTTP JSON API</strong></summary>

- **網頁檢索**：`https://nknu-mcp.tail3615fc.ts.net/search?q=停修怎麼申請`
- **JSON API**：`https://nknu-mcp.tail3615fc.ts.net/api/search?q=停修怎麼申請`
- **Agent 說明檔**：`https://nknu-mcp.tail3615fc.ts.net/llms.txt`

</details>

---

## Why NKNU MCP?

傳統通用搜尋引擎在大學校園場景存在兩項結構性限制：

1. **表單互動盲區（`GET` vs `POST`）**：搜尋引擎主要索引具固定網址的靜態頁面（`GET`），但課程大綱、班級課表、教師履歷與 ASP.NET PostBack 附件皆位於表單互動（`POST`）之後。實測 15 題課程大綱問題，AI 接 Google 搜尋答對率為 **`0 / 15`**。
2. **開放網路跨校干擾**：即使查詢明確帶有校名，Google 搜尋前 10 筆結果仍有 **`48%`** 來自別校校規（22%）、補習班／外部網站（17%）與社群論壇（9%），容易誤導模型產生幻覺。
3. **複雜附件解析斷裂**：校內大量規章以多欄 PDF 表格、舊版 `.doc` / `.odt` 或純掃描圖片發布，一般網頁搜尋往往遺漏正文內容。

透過 **MCP 解耦架構**，本專案不在單一官網內綁死獨立聊天機器人，而是將乾淨、可驗證的校園事實層直接開放給使用者慣用的任何 AI Agent。

---

## Benchmarks

### 1. 檢索架構消融實測（Retrieval Ablation）

以 **84 道學生口語真實提問** 直接查詢（`N = 750,000 chunks`），評估正確來源文件進入 **Top-10** 的命中率：

| 檢索架構 | Top-10 命中率 | 命中題數 | 說明 |
|---|---:|---:|---|
| Dense Only (`bge-m3`) | `59.5%` | 50 / 84 | 語意相近詞（如「停修 / 退選 / 休學」）容易混淆 |
| Sparse Only (`BM25 / FTS5`) | `61.9%` | 52 / 84 | 學生口語說法難以對齊公文專有名詞 |
| Sparse + Dense (`RRF`) | `70.2%` | 59 / 84 | 雙路各取 300 筆並以 Reciprocal Rank Fusion 融合 |
| **Hybrid Search + Reranker** | **`84.5%`** | **71 / 84** | 融合後取前 50 筆交由 `bge-reranker-v2-m3` 精排取 Top 10 |

### 2. 端到端 AI Agent 問答對照（End-to-End Evaluation）

固定相同模型 `Qwen3.8-Flash-Next (IQ3_S)`、相同系統提示、上限 **4 輪工具呼叫（Max 4 Turns）**，僅替換檢索工具（Google 聯網搜尋 vs NKNU MCP）：

| 測試題組 | 題數 | Google 搜尋 | **NKNU MCP** | 差異 |
|---|---:|---:|---:|---:|
| **有答案總計（A + B + C）** | **236** | `75.4%` | **`96.2%`** | **`+20.8%`** |
| A. 規章文件 | — | `89.0%` | **`95.0%`** | `+6.0%` |
| B. 學生日常 | — | `82.1%` | **`97.6%`** | `+15.5%` |
| C. 表單後網頁（`POST` 課綱／課表等） | — | `38.5%` | **`96.2%`** | **`+57.7%`** |
| D. 無答案題（驗證不編造） | — | `82.5%` | **`85.0%`** | `+2.5%` |

---

## Architecture

系統嚴格分離 **每晚離線建庫管線** 與 **線上唯讀檢索服務**，兩端僅透過單一原子切換的 SQLite 資料庫銜接：

```mermaid
flowchart LR
  subgraph Offline["01–03 離線管線（每晚 01:00 自動執行）"]
    direction TB
    S["高師大 146 站<br/>httpx + Playwright（補 POST）"] --> W["WARC 原樣封存<br/>warc.gz + 變更帳本"]
    W --> P["統一轉文字與 OCR<br/>Docling · RapidOCR · LibreOffice"]
    P --> I["切段與雙索引建置<br/>Chunking · FTS5 · bge-m3"]
    I --> G["品質閘門<br/>逐份差異驗證後換庫"]
  end

  G --> DB[("SQLite 正式庫<br/>~90,000 份文件<br/>750,000 chunks")]

  subgraph Online["04 線上唯讀服務（Zero-LLM）"]
    direction TB
    A["AI Agent / Web<br/>/mcp · /api · /search"] --> R1["雙路召回<br/>BM25 (300) + bge-m3 (300)"]
    R1 --> R2["RRF 融合<br/>Reciprocal Rank Fusion"]
    R2 --> R3["精排模型<br/>bge-reranker-v2-m3 (Top 50 → 10)"]
    R3 --> O["回傳學校原文<br/>出處網址 · 日期 · 適用單位"]
  end

  DB -. 唯讀查詢 .-> R1
  DB -. 原文讀取 .-> O
```

### 核心工程設計

- **WARC 原樣封存與禮貌採集**：所有抓取內容以標準 `warc.gz` 保存，修改解析或切段邏輯時可離線重算、不重複請求校方伺服器。每台主機單線程、間隔 1–2 秒、遵守 `robots.txt`，不繞過任何登入驗證。
- **多格式解析與繁中 OCR 分流**：舊版 `.doc` / `.xls` / `.odt` 經 LibreOffice 正規化；電子版 PDF 與跨頁表格由 Docling 保留結構（切段自動補齊表頭）；純掃描頁與亂碼文字層自動分流至 RapidOCR 繁體模型，並處理康熙部首歸一與公文斷字還原。
- **附件歸屬與多格式去重**：區分正文、附件區與側邊欄避免誤掛；按鈕僅寫「下載」「PDF」時回溯表格列還原真名；同份表單的 `.doc` / `.odt` / `.pdf` 合併為主文件並保留副本連結，避免重複佔用檢索名額。
- **品質閘門與原子換庫**：換庫前逐份比對舊庫消失文件，異常比例超標即中止換庫；單站異常則保留該站舊資料，其餘站點照常更新，線上服務無需重啟即生效。
- **隱私與流量保護**：免登入、不記錄來源 IP 與使用者身分；查詢紀錄於寫入前自動遮蔽學號、電話與信箱等個資；內建單客端 `60 req/min` 限流與並發名額控管（同時最多 4 個模型檢索請求，逾時回報忙碌而非偽稱查無資料）。

---

## MCP Tools & HTTP API

### MCP Tools

| Tool | 用途 | 參數 |
|---|---|---|
| `search` | 混合檢索高師大校園文件與原文段落 | `query`：查詢關鍵字或問句（繁體中文）<br>`detail`：`passage`（預設，約 500 字）／`snippet`（約 200 字）／`full`（前 5 筆完整內容或目錄）<br>`limit`：`1–50`（預設 `10`）<br>`unit`：指定單位全稱或簡稱（會自動納入全校共用規章，並額外回傳 `other_units` 相關 3 筆防止篩錯單位）<br>`sort`：`relevance`（預設）或 `date`（由新到舊） |
| `fetch` | 依文件編號或收錄網址讀取全文或特定章節 | `id`：`search` 回傳的 `id`，或已收錄之學校網頁／附件 URL<br>`part`：留空讀全文（長文件回傳目錄＋開頭）、填節號讀單節、填 `toc` 僅讀目錄 |

每次回傳皆嚴格控制在 50 KB 精簡 JSON 內，內含 `data_as_of`（站點更新日）、文件身分、日期來源與原始網址。

### HTTP / Web Routes

| 路徑 | 說明 |
|---|---|
| `POST /mcp` | MCP Streamable HTTP 端點（無狀態 JSON） |
| `GET /` | 公開首頁、搜尋框與各家 AI 接入指南 |
| `GET /search?q=...` | 網頁搜尋結果（支援 `unit`、`sort`、`limit`） |
| `GET /doc/<id>` | 單份文件全文檢視（長文件支援 `?part=<節號>`） |
| `GET /api/search` · `/api/fetch` | 與 MCP 工具完全一致之 JSON API |
| `GET /llms.txt` | 供外部 Agent 讀取之服務說明 |
| `GET /health` | 服務健康狀態與目前資料庫建置時間 |

---

## Repository Structure

```text
.
├── src/nknu/
│   ├── archive/        # 禮貌爬蟲、Playwright JS/POST 採集、WARC 封存、每晚排程與異常偵測
│   ├── totext/         # 多格式轉文字（Docling、LibreOffice、RapidOCR 繁體分流）
│   ├── content/        # 附件認親、日期推斷、單位樹、章節切段、bge-m3 向量化與品質閘門
│   ├── retrieval/      # BM25 + Dense RRF 混合檢索、bge-reranker、FastMCP 服務與 Web/JSON 介面
│   ├── ops/            # 內部維運檢視台（每晚管線監控、站點覆蓋、查詢除錯）
│   ├── core/           # 共用模組（漢字正規化、個資遮蔽、模型管理）
│   └── admin/          # `nknu` CLI 工具（爬蟲管理、推送前合規掃描 `nknu check`）
├── config/             # 單位樹（units.yaml）、別名（aliases.yaml）、站點對應與採集設定
├── deploy/             # 實驗室主機容器配置、自動化排程與部署手冊
├── tests/              # 6,394 項自動化測試（單元、整合、解析與檢索回歸）
└── assets/             # Repository 視覺素材
```

> 第一版架構（僅含場館時間、行事曆與公告等 4 項工具）保留於 [`feat/v1`](../../tree/feat/v1) 分支。

---

## Self-Hosting

### 環境需求

- Python `3.13`（`>=3.13,<3.14`）
- [uv](https://docs.astral.sh/uv/)

### 啟動本機對外服務

> 完整資料庫檔案（SQLite + 向量）體積較大且為動態更新之校方公開內容，不包含在 Git 內。自架時請先依 `deploy/lab-crawler/` 與 `deploy/lab-pipeline/` 建立資料庫。

```bash
# 1. 安裝完整環境（含檢索與解析模型依賴；如需瀏覽器爬蟲另加 --extra browser）
uv sync --extra pipeline

# 2. 啟動 MCP + Web + JSON 服務（預設監聽 127.0.0.1:8770）
uv run python -m nknu.retrieval.public --db /path/to/aca.db --port 8770
```

初次啟動會自動從 Hugging Face 下載 `BAAI/bge-m3` 與 `BAAI/bge-reranker-v2-m3`。若僅需快速測試關鍵字檢索而不載入深度學習模型，可加上 `--no-dense --no-rerank`。

### Development

```bash
# 執行離線測試套件（預設排除需聯網與大型模型測試）
uv run pytest

# 推送前合規檢查（GPL/AGPL 授權掃描、全追蹤檔個資掃描、TLS 驗證與啟動檢查）
uv run nknu check
```

---

## Credits & License

本專案為 **國立高雄師範大學 軟體工程與管理學系 116 級畢業專題** 成果，並持續以開源方式開放校園開發者共同維護。

- **指導教授**：簡碩辰 教授
- **專題作者**：趙徊智、陳冠斌
- **開源授權**：[Apache License 2.0](LICENSE)
