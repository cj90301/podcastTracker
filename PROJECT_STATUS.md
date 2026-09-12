# Project Status

更新日期：2026-09-12。依本機程式、測試、執行紀錄與 GitHub 狀態整理；手動執行成功不等同排程驗收完成。

## 目前進度

主線是「財經 KOL 共識雷達」：每日逐集分析與雷達、每週一／四題材熱度與共識報告，以及可追溯來源的本機網站。Turso Analysis Store 已合併至 `master` 並由每日流程實際讀寫；Windows 排程啟用、補寄恢復與連續 7 天交付仍待完成。

## 已實作

- RSS 檢查、音檔下載／壓縮／分段轉錄、逐集分析、TXT、成本 JSON 與 run log。
- Episode Analysis 必須有成功 transcript；RSS description 只作 metadata。
- `kol_radar_signals` 抽取題材、公司、產業、宏觀關鍵字與偏多／偏空／中性語氣。
- Daily Digest 組裝 KOL 共識雷達、逐集分析、無新集數與失敗狀態；只有 `--send-email` 才寄信。
- 每週一／四綜整報告生成、來源追溯、保存與 Email 流程。
- 每日與 `--latest-only` 分析保存、Daily Digest 保存、歷史 daily／single-episode artifact backfill。
- SQLite 本機開發後端與 Turso 後端共用 Analysis Store；CLI、綜整與網站可使用所選後端。Turso 不依賴本機 DB 檔案。
- 依資料庫中的成功 Episode Analysis 去重；每日流程重用已存分析，`--latest-only` 跳過已成功分析的集數。
- 轉錄片段重試、跨日期 episode retry queue，以及成功分析後移除對應 retry entry。
- 網站支援每日摘要、單集分析、綜整報告、題材、公司、節目與轉錄歷史。見 [網站操作文件](docs/local-web-viewer.md)。
- 排程註冊腳本：每日 00:00 處理前一天；每週一／四 08:00 產生綜整。
- 本機 GPU 轉錄支援 `faster-whisper`、CUDA、模型快取與繁體中文轉換；#82 已完成 operator 實機驗收，`.env` 與程式預設為 `TRANSCRIBE_BACKEND=local`、模型 `large-v3`。

## 行為界線與已知限制

- Daily `--dry-run` 只檢查 RSS、列出目標集數並寫 run log；不產生 digest、預覽 Email body、呼叫 OpenAI／SMTP 或寫入 state／分析資料庫。
- Synthesis `--dry-run` 會讀取所選分析資料庫、預覽期間與輸入數；不產生報告或寄信。Turso 模式仍需可用連線。
- 分析先保存；寄信成功後才將 Daily Digest 標為 `delivered`，並寫入本次新分析對應的 `processed` 交付紀錄。retry queue 可在寄信前更新，不能將整個 state.json 視為只在寄信後寫入。
- 每日流程在「無待處理集數、無處理錯誤、當日 Daily Digest 已存在」時跳過輸出，未依 email status 區分。SMTP 失敗或先前未要求寄信後，直接重跑不保證補寄，仍需後續處理與驗收。
- `--send-email` 會啟用空日輸出，但仍受既有 Daily Digest 跳過條件影響。`SEND_EMPTY_EMAIL=true` 可啟用空日輸出，本身不會授權寄信。

## 已驗證

2026-09-12，以 `DATABASE_BACKEND=sqlite` 執行完整 pytest：**138 passed, 1 warning**。警告為 Starlette/httpx TestClient 棄用提示。

PR #89 已合併至 `master`（merge commit `b4a4f44`），包含 Turso 後端、依 Analysis Store 成功資料去重，以及將 libsql 原生 panic 轉為不洩漏憑證的可控錯誤。

目前 `.env` 選用 Turso。2026-09-11 的執行紀錄顯示 2026-09-07 至 2026-09-10 四個 Daily Digest 均完成分析保存與 Email 流程，可作為 Turso 端到端操作證據；本次文件盤點未另跑 `--check-database`，因此專用連線／schema 檢查仍應在排程上線前執行。

同批執行以本機 CUDA、`large-v3`、`int8_float16` 完成轉錄，證明本機 GPU 路徑可運作。2026-09-12 已依 #78 的四集模型比較決議採用 `large-v3`，`medium` 保留為低顯存替代方案。四天資料是在同一天手動補跑，不是連續四天排程證據；2026-09-07 曾有一次未完成紀錄，後續重試成功。

#82 以財報狗 EP563 完成 `--latest-only` 實機驗收：35 分 21 秒音檔分兩段，以本機 CUDA 轉錄並寫入 Turso；完整流程 154.593 秒、GPU 顯存峰值 6765 MiB，兩段皆為 `backend: local` 且轉錄預估成本為 0。#84 已將程式與 operator `.env` 預設切為 `local`，第一次排程執行仍待排程註冊後驗證。

本機測試指令見 [AGENTS.md](AGENTS.md#testing-guidelines)，測試後會還原原有後端環境變數。

## 待驗收與下一步

1. 實作既有未交付 Daily Digest 的補寄流程：重用成功分析，不以 `--force` 重跑轉錄與分析。
2. 完成 Turso 匯出至本機 SQLite 的備份流程（#75），並執行專用 `--check-database` 驗證連線與 schema。
3. 觀察 #84 切換後第一次排程執行及連續一週本機轉錄；`large-v3` 已成為預設，OpenAI 保留為明確指定的回退 backend。
4. 註冊 Windows 排程。兩個預設工作 `Podcast Finance Digest Daily Radar` 與 `Podcast Finance Digest Synthesis Reports` 目前都不存在。
5. 依 [交付驗收文件](docs/scheduled-delivery-validation.md) 記錄連續 7 天每日交付與週一／四綜整；目前沒有已完成驗收的證據。
6. 整理 GitHub issue 狀態：#70–#74 的功能已隨 PR #89 合併但 issue 仍開啟；另依優先順序處理 #88、#42 等後續工作。

## Stage 對照

| Stage | 狀態 |
| --- | --- |
| 1 單集與每日基礎流程 | 已實作；本機測試通過 |
| 1.8 Reliability Gate | 錯誤處理、日誌、重試與資料庫去重已實作；補寄恢復待完成 |
| 2 每日雷達 Email | 已實作；持續交付待驗收 |
| 3 Windows 排程 | 註冊腳本已實作；預設工作尚未註冊，7 天觀察未開始 |
| 3.5 綜整與網站 | 主要查詢／生成流程已實作；Turso 每日流程已有操作證據，綜整排程與專用連線檢查待驗收 |
| 4–5 擴充與加值 | 依 ROADMAP 規劃；本次未逐項驗收 |

ROADMAP、README、兩份 PRD 與排程交付文件已同步本次狀態；PRD 保留並標示原始需求與待完成項目。操作方式以 README 與上述操作文件為準。
