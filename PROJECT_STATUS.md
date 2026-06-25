# Project Status

最後更新：2026-06-25

## 目前主線

專案主成功標準是：**財經 KOL 共識雷達**。

目標是定期取得追蹤的財經 podcast 內容後，讓使用者可以：

1. 每天收到「KOL 共識雷達」與每集節目完整分析內容。
2. 每週一、四收到期間內節目的「題材熱度與共識週報」。
3. 在本機網站依題材、公司、節目瀏覽，並查看所有產生過的 Daily Digest、Episode Analysis 與 Synthesis Report。
4. 分析內容時抽取題材、公司、產業、宏觀關鍵字，並判斷每個題材在該集的語氣：偏多 / 偏空 / 中性。

NotebookLM 精簡稿與 HTML email 美化仍是 nice-to-have，不阻塞 KOL 共識雷達主線。

目前狀態：**Stage 2 每日 KOL 共識雷達 Email 已完成主要功能；Stage 3.5 本機 SQLite / Web Viewer 已支援 Daily Digest、Episode Analysis、Synthesis Report 的主要查詢路徑；single-episode runtime persistence 與 artifact backfill 也已補齊。下一步應回到週一/週四題材熱度與共識週報，以及 KOL radar signal 的網站瀏覽。**

## 最新進度摘要

- 已拉取最新 `master`，並建立 `codex/update-target` 更新 roadmap/status/agent setup。
- #45 已完成 baseline verification，測試基準健康。
- #46 已完成 structured Episode Analysis extraction，會抽取 `kol_radar_signals`：題材、公司、產業、宏觀關鍵字與語氣。
- #47 已完成每日 KOL 共識雷達 email，包含空日寄送、dry-run preview、成功/無新集數/失敗區塊與成本/集數警示。
- #51 已完成 Daily Digest SQLite persistence。
- #52 已完成 Local Web Viewer 的 Daily Digest list/detail 頁。
- 已新增 `OPENAI_FORCE_TLS12=true` 支援，解決目前本機 Python/OpenSSL 預設 TLS 連 OpenAI SDK 被 reset 的問題。
- #53 已完成 `--latest-only` 單集分析 runtime 寫入 SQLite。
- #54 已完成 single-episode analysis artifacts backfill。
- 目前完整測試：`73 passed, 1 warning`。

## 已完成的 GitHub Issues

- #45 Verify KOL radar baseline after latest master sync
- #46 Add structured Episode Analysis extraction for KOL radar signals
- #47 Send daily KOL Consensus Radar email with episode analyses
- #51 Persist Daily Digest Records to SQLite
- #52 Show Daily Digests in the Local Web Viewer
- #53 Persist Single-Episode Analyses at Runtime
- #54 Backfill Single-Episode Analysis Artifacts Into SQLite

## 已建立但尚未完成的 GitHub Issues

- #48 Generate Monday and Thursday Topic Heat and Consensus Reports
- #49 Expose KOL radar browsing in the local web viewer
- #50 Validate scheduled delivery for daily radar and Monday Thursday reports

## Stage 狀態

### Stage 1: 單集與每日 Digest 穩定產出

已完成：

- 每日流程逐集執行分析，每集產生各自摘要。
- Daily Digest 只組裝結果，不把多集摘要送入第二次模型整合。
- Daily Digest 保留 episode link；無 link 時明確標示。
- 輸出 UTF-8 TXT、cost JSON、run log。
- `--dry-run` 不更新 `data/state.json`。
- YAML prompt 設定已成為主要 prompt source，保留 legacy properties fallback。
- 每日流程會把 Episode Analysis 寫入 SQLite，並保存 `metadata_json.kol_radar_signals`。
- `--latest-only` 單集分析成功後會寫入 SQLite，保存 analysis text、analysis time、summary source、model、analysis/cost/transcript paths、`kol_radar_signals` 與 `single_episode_artifacts`。

仍待觀察：

- 真實單集分析資料量變多後，需確認同一集重跑時的 analysis timestamp 與網站呈現是否符合閱讀需求。

### Stage 1.8: Reliability Gate

已完成：

- run log。
- config validation。
- RSS/source/episode failure handling。
- description-only 與 description-fallback。
- state delivery metadata：`summary_source`、`emailed_at`、`digest_date`、`delivery_status`。
- email 失敗不更新 state。
- `--dry-run --send-email` 可預覽 recipient、subject、body，且不送 SMTP、不改 state。
- OpenAI client factory 支援 `OPENAI_FORCE_TLS12=true`，可在本機 TLS 1.3 被 reset 時強制走 TLS 1.2。

仍待驗證：

- 實際環境連續 7 天每日寄送。

### Stage 2: 每日 KOL 共識雷達 Email

已完成：

- Daily Digest / email 開頭提供 `## KOL 共識雷達`。
- Radar 包含今日共識題材、主要分歧、單集但值得追蹤、宏觀關鍵字與狀態摘要。
- Email 分成成功摘要、無新集數、失敗需人工確認、已檢查 Podcast Sources。
- 空日 `--send-email` 也會寄出，不需 OpenAI。
- `--dry-run --send-email` 只顯示預覽，不送 SMTP、不改 state、不寫 SQLite。
- 支援 `COST_WARNING_USD` 與 `EPISODE_WARNING_COUNT`。
- SMTP password 更新後，測試寄送指定 Daily Digest + 三篇節目分析內容成功。

仍待驗證：

- 真實 Windows Scheduler 連續運作。
- 每日 email 的可讀性與資訊密度，需要累積幾天實際內容後微調。

### Stage 3: Windows 排程與 7 天驗證

已存在：

- Windows Task Scheduler helper script。

仍待執行：

- 設定正式排程。
- 連續 7 天驗證每日 email 與 log/state/SQLite 一致。

### Stage 3.5: 週一/週四題材熱度與共識週報、本機網站

已完成/已存在：

- SQLite local analysis store。
- `episodes`、`episode_analyses`、`synthesis_reports`、`topic_mentions`、`company_mentions`、`source_references`。
- #51 新增 `daily_digests` 與 `daily_digest_items`。
- Daily run 非 dry-run 時會保存 Daily Digest record，包含 digest markdown、checked sources、no-new sources、errors、artifact paths、cost metadata、email subject/status。
- Empty-day email 也會保存 Daily Digest record，且 episode items 為 0。
- Email 成功會把 Daily Digest email status 更新為 `delivered`；失敗會更新為 `failed`。
- `--latest-only` 產生的單集分析會寫入 SQLite，並可供網站與週報讀取。
- `--backfill-analyses` 會同時支援：
  - Daily artifact backfill：`data/state.json` + `data/digests/YYYY-MM-DD.txt`
  - Single-episode artifact backfill：`data/costs/*-cost.json` + `artifacts.analysis_path`
- Local Web Viewer 已有：
  - `/` 最新 synthesis report
  - `/reports`
  - `/reports/{report_id}`
  - `/analyses`
  - `/episodes/{analysis_id}`
  - `/companies`
  - `/companies/{name}`
  - `/topics`
  - `/topics/{name}`
  - `/daily-digests`
  - `/daily-digests/{id}`
- Daily Digest detail 頁只顯示 radar/digest 內容與 episode analysis links，不嵌入每集分析全文。
- Empty-day Daily Digest 可正常顯示。

仍不足：

- #48 週一/週四題材熱度與共識週報仍待實作/整合到正式交付流程。
- #49 KOL radar browsing 仍待擴充，尤其是依題材、公司、節目瀏覽所有 `kol_radar_signals`。
- 網站尚未有 podcast/source 專頁。
- Daily Digest detail 目前會過濾「成功摘要」與「原始集數連結」段落，之後若 Daily Digest markdown 結構改版，需要同步維護過濾規則。

## 目前資料表狀態

SQLite 目前承擔網站查詢、週報輸入與來源追溯：

- `episodes`：episode metadata。
- `episode_analyses`：每集分析全文、analysis time、summary source、prompt/model、artifact paths、transcription error、`metadata_json.kol_radar_signals`。
- `daily_digests`：每日 digest/radar markdown、checked/no-new sources、errors、artifact paths、cost metadata、email subject/status。
- `daily_digest_items`：Daily Digest 與 episode analyses 的 linkage。
- `synthesis_reports`：週一/週四或其他 synthesis report。
- `topic_mentions`、`company_mentions`：report-level common mentions。
- `source_references`：mention 回指 episode analysis。

## Mail / Website 目標對照

### Mail

- 每日 `(1) Daily Digest / KOL 共識雷達`：已完成主要功能。
- 每日 `(2) 每集節目完整分析內容`：每日 digest/email 已包含；`--latest-only` 單集 runtime persistence 已完成。
- 每週一、四 `synthesis_reports`：資料結構與部分生成流程存在，正式交付仍待 #48/#50。

### Website

- 每集分析內容：已存在 `/analyses` 與 `/episodes/{analysis_id}`。
- 每日 digest：已存在 `/daily-digests` 與 `/daily-digests/{id}`，detail 只附 episode links，不展開完整分析。
- 每個 synthesis report：已存在 `/reports` 與 `/reports/{report_id}`。
- 題材/公司瀏覽：已有 report mention 層級；尚待 #49 擴充到 KOL radar signal 層級。
- 節目/source 瀏覽：尚未完成。

## Backfill 狀態

目前有三種概念：

1. Daily Artifact Backfill：已完成，從 `data/state.json` 與 `data/digests/YYYY-MM-DD.txt` 匯入 Episode Analysis。
2. Single-Episode Artifact Backfill：已完成，從 `data/costs/*-cost.json` 的 `artifacts.analysis_path` 匯入 Episode Analysis。
3. Runtime Persist：每日流程與 `--latest-only` 均已完成。

Single Episode Backfill 與 Daily Digest Backfill 差異：

- Daily Digest Backfill 的資料來源是 `data/state.json` + `data/digests/YYYY-MM-DD.txt`，適合每日流程產物。
- Single Episode Backfill 的資料來源是 `data/costs/{episode-slug}-cost.json` + `data/digests/{episode-slug}-analysis.txt` + optional transcript，適合歷史 `--latest-only` 產物。

## 建議下一步

優先順序：

1. 實作/整理 #48：確認週一/週四 synthesis report 是否已符合「題材熱度與共識週報」格式，並補齊正式 email/web 交付。
2. 實作/擴充 #49：網站依題材、公司、節目瀏覽 `kol_radar_signals`，不只依 report-level mentions。
3. 執行 #50：正式排程與連續交付驗證。
4. 補 podcast/source 瀏覽頁，讓網站能從節目角度進入所有分析。

## 驗證基準

最近一次完整測試：

```powershell
.\.venv\Scripts\python.exe -m pytest
```

結果：

```text
73 passed, 1 warning
```

已知 warning：

- `tests/test_web_app.py::test_home_page_handles_empty_database`
- Starlette/httpx TestClient deprecation warning，不影響目前功能。
