# Project Status

更新日期：2026-06-26

## 專案目標

專案主成功標準是：**財經 KOL 共識雷達**。

目的：定期取得追蹤的財經 podcast 內容後，快速了解多數 KOL 共同提到的投資題材、趨勢、公司與宏觀關鍵字，並能快速瀏覽各節目重點與來源。

主要交付：

1. 每天寄送「KOL 共識雷達」與每集節目完整分析內容。
2. 每週一、四寄送期間內節目的「題材熱度與共識週報」。
3. 建立本地網站，可依題材、公司、節目瀏覽，也能查看所有 Daily Digest、Episode Analysis、Synthesis Report。
4. 分析內容時抽取題材、公司、產業、宏觀關鍵字，並判斷每個題材在該集的語氣：偏多 / 偏空 / 中性。

NotebookLM 精簡稿與 HTML email 美化仍是 nice-to-have，不阻塞 KOL 共識雷達主線。

目前狀態：**Stage 2 每日 KOL 共識雷達 Email 已完成主要功能；Stage 3.5 本機 SQLite / Web Viewer 已支援 Daily Digest、Episode Analysis、Synthesis Report，以及依 KOL radar signals 瀏覽 topic/company/source/episode 的主要查詢路徑；single-episode runtime persistence、artifact backfill、週一/週四題材熱度與共識報告核心生成也已補齊。#50 已補上排程註冊、scheduled synthesis dry-run/email delivery 與 7 天驗收 checklist；下一步是實機註冊 Windows Task Scheduler 並連續觀察 7 天。**

## 已完成重點

- 已從 `master` 建立 `codex/update-target`，並更新 roadmap/status/agent setup。
- #45 已完成 baseline verification。
- #46 已完成 structured Episode Analysis extraction，會抽取 `kol_radar_signals`：題材、公司、產業、宏觀關鍵字與語氣。
- #47 已完成每日 KOL 共識雷達 email，包含空日寄送、dry-run preview、成功/無新集數/失敗區塊與成本/集數警示。
- #51 已完成 Daily Digest SQLite persistence。
- #52 已完成 Local Web Viewer 的 Daily Digest list/detail。
- 已加入 `OPENAI_FORCE_TLS12=true` OpenAI client TLS fallback。
- #53 已完成 `--latest-only` runtime 寫入 SQLite。
- #54 已完成 single-episode analysis artifacts backfill。
- #48 已完成 Monday/Thursday Topic Heat and Consensus Reports 核心功能：使用 `kol_radar_signals` 聚合題材熱度、共識程度、語氣分布、共同公司、來源參照，並把 common topics/companies 寫回 mentions。
- #49 已完成 Local Web Viewer 的 KOL radar browsing：首頁入口、topic/company signal 聚合、podcast source list/detail、episode signal 區塊、report source references。
- #50 已完成排程交付驗證支援：daily radar 與 Monday/Thursday synthesis 分離註冊、synthesis dry-run 不呼叫 OpenAI/SMTP/DB 寫入、synthesis `--send-email` delivery、run log run_type、7 天驗收文件。
- 目前完整測試：`81 passed, 1 warning`。

## 已完成 GitHub Issues / 功能

- #45 Verify KOL radar baseline after latest master sync
- #46 Add structured Episode Analysis extraction for KOL radar signals
- #47 Send daily KOL Consensus Radar email with episode analyses
- #48 Generate Monday and Thursday Topic Heat and Consensus Reports
- #51 Persist Daily Digest Records to SQLite
- #52 Show Daily Digests in the Local Web Viewer
- #53 Persist Single-Episode Analyses at Runtime
- #54 Backfill Single-Episode Analysis Artifacts Into SQLite
- #49 Expose KOL radar browsing in the local web viewer
- #50 Validate scheduled delivery for daily radar and Monday Thursday reports

注意：2026-06-26 查詢 GitHub 時，#45、#46、#47、#48、#51、#52、#53、#54 的功能在本地已完成，但 GitHub issue 仍顯示 open / ready-for-agent，尚未同步關閉。#49、#50 也已在本地完成，GitHub issue 尚未同步關閉。

## 待做 GitHub Issues

- 實機 Windows Task Scheduler 連續 7 天觀察仍需人工執行與紀錄。

## Stage 狀態

### Stage 1: 單集與 Daily Digest 基礎流程

已完成：

- 每日 RSS 檢查、新集數摘要、TXT/cost JSON/run log。
- `--dry-run` 不更新 state。
- YAML prompt source 與 legacy fallback。
- 每日與 `--latest-only` 單集分析寫入 SQLite。
- `metadata_json.kol_radar_signals` 保存題材、公司、產業、宏觀關鍵字與 stance。

### Stage 1.8: Reliability Gate

已完成：

- run log。
- config validation。
- RSS/source/episode failure handling。
- Episode Analysis transcript-only quality gate；RSS description 不作為分析內容來源。
- state delivery metadata。
- `--dry-run --send-email` preview。
- OpenAI TLS 1.2 fallback：`OPENAI_FORCE_TLS12=true`。

待做：

- 連續 7 天排程觀察與紀錄。

### Stage 2: 每日 KOL 共識雷達 Email

已完成：

- Daily Digest / email 開頭提供 `## KOL 共識雷達`。
- Radar 包含今日共識題材、主要分歧、單集但值得追蹤、宏觀關鍵字與狀態摘要。
- Email 送出需要 `--send-email`。
- `--dry-run --send-email` 只 preview，不打 SMTP。
- 支援 `COST_WARNING_USD` 與 `EPISODE_WARNING_COUNT`。
- SMTP 實測已可寄送 Daily Digest + 每集分析內容。

待做：

- Windows Scheduler 正式排程與連續觀察。

### Stage 3: Windows 每日 7 點排程

未完成：

- Windows Task Scheduler helper script。
- 每天 7 點執行、email、log/state/SQLite 端到端確認。

### Stage 3.5: 週一/週四題材熱度與共識週報、本機網站

已完成：

- SQLite local analysis store。
- `episodes`、`episode_analyses`、`daily_digests`、`daily_digest_items`、`synthesis_reports`、`topic_mentions`、`company_mentions`、`source_references`。
- Daily run 與 dry-run 會寫 Daily Digest record。
- Empty-day email 會寫 Daily Digest record。
- `--latest-only` 寫入 SQLite。
- `--backfill-analyses` 支援 Daily artifact backfill 與 Single-episode artifact backfill。
- Local Web Viewer 已支援：
  - `/`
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
- #48 completed reports 會插入 deterministic `題材熱度與共識雷達` 區塊，並保存 common topic/company mentions。

待做：

- #49 已擴充網站依 `kol_radar_signals` 瀏覽，不只依 report-level mentions。
- #50 已補齊 daily radar 與 Monday/Thursday reports 的排程註冊、dry-run 與驗收文件；實機 7 天觀察待人工執行。
- podcast/source 後續進階瀏覽與比較頁。

## 資料表狀態

- `episodes`：episode metadata。
- `episode_analyses`：單集分析、analysis time、summary source、prompt/model、artifact paths、transcription error、`metadata_json.kol_radar_signals`。
- `daily_digests`：daily digest/radar markdown、checked/no-new sources、errors、artifact paths、cost metadata、email subject/status。
- `daily_digest_items`：Daily Digest 與 episode analyses 的 linkage。
- `synthesis_reports`：週一/週四或 ad-hoc synthesis report。
- `topic_mentions`、`company_mentions`：report-level common mentions。
- `source_references`：mention 對應 episode analysis。

## Mail / Website 對照

### Mail

- 每日 `(1) Daily Digest / KOL 共識雷達`：已完成主要功能。
- 每日 `(2) 每集節目完整分析內容`：Daily digest/email 已包含，`--latest-only` runtime persistence 已完成。
- 每週一、四 `synthesis_reports`：核心生成與存放已完成；正式排程交付待 #50。

### Website

- 每集分析內容：已支援 `/analyses` 與 `/episodes/{analysis_id}`。
- 每日 digest：已支援 `/daily-digests` 與 `/daily-digests/{id}`，detail 只附 episode links，不展開逐集內容。
- 每個 synthesis report：已支援 `/reports` 與 `/reports/{report_id}`。
- 題材/公司瀏覽：已有 report mention 層級；#49 會擴充到 KOL radar signal 層級。
- 節目/source 瀏覽：尚未完成。

## Backfill 狀態

已規劃並實作：

1. Daily Artifact Backfill：從 `data/state.json` 與 `data/digests/YYYY-MM-DD.txt` 匯入 Episode Analysis。
2. Single-Episode Artifact Backfill：從 `data/costs/*-cost.json` 的 `artifacts.analysis_path` 匯入 Episode Analysis。
3. Runtime Persist：日後新跑 `--latest-only` 會直接寫入 SQLite。

差異：

- Daily Digest Backfill 的資料來源是 `data/state.json` + `data/digests/YYYY-MM-DD.txt`，適合每日流程產物。
- Single Episode Backfill 的資料來源是 `data/costs/{episode-slug}-cost.json` + `data/digests/{episode-slug}-analysis.txt` + optional transcript，適合歷史 `--latest-only` 產物。

## 下一步建議

1. 實機執行 `.\scripts\Register-PodcastDigestTask.ps1` 註冊排程，依 `docs\scheduled-delivery-validation.md` 連續觀察 7 天。
2. 同步整理 GitHub issue 狀態：已完成但仍 open 的 #45、#46、#47、#48、#49、#50、#51、#52、#53、#54 應在確認後關閉或加註完成紀錄。
3. 補 podcast/source 的後續進階瀏覽，例如依 source 比較題材變化。

## 驗證指令

```powershell
.\.venv\Scripts\python.exe -m pytest
```

結果：

```text
81 passed, 1 warning
```

目前 warning：

- `tests/test_web_app.py::test_home_page_handles_empty_database`
- Starlette/httpx TestClient deprecation warning，不阻塞目前功能。
