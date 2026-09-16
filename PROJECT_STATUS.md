# Project Status

更新日期：2026-09-14。依本機程式、測試、執行紀錄與 GitHub 狀態整理；手動執行成功不等同排程驗收完成。

## 目前進度

主線是「財經 KOL 共識雷達」：每日逐集分析與雷達、每週一／四題材熱度與共識報告，以及可追溯來源的本機網站。Turso Analysis Store 已合併至 `master` 並由每日流程實際讀寫；PR #92 已實作管理員專屬異常通知與手動補寄，尚待合併。Windows 排程啟用與連續 7 天交付仍待完成。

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
- Daily Digest 依結果選擇訂閱者或管理員 audience，兩者交付狀態分開保存；管理員地址不寫入資料庫或日誌。
- `--resend-digest YYYY-MM-DD --send-email` 只寄送既有 Digest，不重跑 RSS、轉錄或 OpenAI，並防止重複交付。
- 本機 GPU 轉錄支援 `faster-whisper`、CUDA、模型快取與繁體中文轉換；#82 已完成 operator 實機驗收，`.env` 與程式預設為 `TRANSCRIBE_BACKEND=local`、模型 `large-v3`。


## 行為界線與已知限制

- Daily `--dry-run` 只檢查 RSS、列出目標集數並寫 run log；不產生 digest、預覽 Email body、呼叫 OpenAI／SMTP 或寫入 state／分析資料庫。
- Synthesis `--dry-run` 會讀取所選分析資料庫、預覽期間與輸入數；不產生報告或寄信。Turso 模式仍需可用連線。
- 分析先保存；寄信成功後才將 Daily Digest 標為 `delivered`，並寫入本次新分析對應的 `processed` 交付紀錄。retry queue 可在寄信前更新，不能將整個 state.json 視為只在寄信後寫入。
- 每日流程的既有 Digest shortcut 仍可能跳過輸出；未交付訂閱者的 Digest 必須使用明確的 `--resend-digest`，不以一般重跑或 `--force` 代替。
- `--send-email` 會啟用空日輸出；空日只通知管理員。`SEND_EMPTY_EMAIL=true` 可啟用空日輸出，本身不會授權寄信。

## 已驗證

2026-09-14，以 `DATABASE_BACKEND=sqlite` 執行完整 pytest：**143 passed, 1 warning**。警告為 Starlette/httpx TestClient 棄用提示。Issue #88 的路由、SMTP envelope、獨立 audience 狀態、補寄拒絕條件與並行防重複均有測試。

PR #89 已合併至 `master`（merge commit `b4a4f44`），包含 Turso 後端、依 Analysis Store 成功資料去重，以及將 libsql 原生 panic 轉為不洩漏憑證的可控錯誤。

目前 `.env` 選用 Turso。2026-09-11 的執行紀錄顯示 2026-09-07 至 2026-09-10 四個 Daily Digest 均完成分析保存與 Email 流程，可作為 Turso 端到端操作證據；本次文件盤點未另跑 `--check-database`，因此專用連線／schema 檢查仍應在排程上線前執行。

同批執行以本機 CUDA、`large-v3`、`int8_float16` 完成轉錄，證明本機 GPU 路徑可運作。2026-09-12 已依 #78 的四集模型比較決議採用 `large-v3`，`medium` 保留為低顯存替代方案。四天資料是在同一天手動補跑，不是連續四天排程證據；2026-09-07 曾有一次未完成紀錄，後續重試成功。

#82 以財報狗 EP563 完成 `--latest-only` 實機驗收：35 分 21 秒音檔分兩段，以本機 CUDA 轉錄並寫入 Turso；完整流程 154.593 秒、GPU 顯存峰值 6765 MiB，兩段皆為 `backend: local` 且轉錄預估成本為 0。#84 已將程式與 operator `.env` 預設切為 `local`，第一次排程執行仍待排程註冊後驗證。

本機測試指令見 [AGENTS.md](AGENTS.md#testing-guidelines)，測試後會還原原有後端環境變數。

## 待驗收與下一步

1. 合併並在正式設定驗證 PR #92 的管理員路由與手動補寄。
2. 完成 Turso 匯出至本機 SQLite 的備份流程（#75），並執行專用 `--check-database` 驗證連線與 schema。
3. 觀察 #84 切換後第一次排程執行及連續一週本機轉錄；`large-v3` 已成為預設，OpenAI 保留為明確指定的回退 backend。
4. 註冊 Windows 排程。兩個預設工作 `Podcast Finance Digest Daily Radar` 與 `Podcast Finance Digest Synthesis Reports` 目前都不存在。
5. 依 [交付驗收文件](docs/scheduled-delivery-validation.md) 記錄連續 7 天每日交付與週一／四綜整；目前沒有已完成驗收的證據。
6. 完成 #20 的 source 停用支援與 RSS 憑證問題、#23 的實際清理命令，以及 #42 的獨立精簡信件與交付 metadata。

## Stage 對照

| Stage | 狀態 |
| --- | --- |
| 1 單集與每日基礎流程 | 已實作；本機測試通過 |
| 1.8 Reliability Gate | 錯誤處理、日誌、重試、資料庫去重與手動補寄已於 PR #92 實作；待合併／正式驗收 |
| 2 每日雷達 Email | 已實作管理員／訂閱者路由；持續交付待驗收 |
| 3 Windows 排程 | 註冊腳本已實作；預設工作尚未註冊，7 天觀察未開始 |
| 3.5 綜整與網站 | 主要查詢／生成流程已實作；Turso 每日流程已有操作證據，綜整排程與專用連線檢查待驗收 |
| 4–5 擴充與加值 | 依 ROADMAP 規劃；本次未逐項驗收 |

ROADMAP、README、兩份 PRD 與排程交付文件已同步本次狀態；PRD 保留並標示原始需求與待完成項目。操作方式以 README 與上述操作文件為準。

## 2026-09-14 Issue 關閉盤點

- 可關閉（依目前契約）：#16、#17、#18。#16 的 description fallback 與 #17 的 Email body dry-run preview 已由 PRD revision 明確取代。
- 不可關閉：#20 尚無 `enabled=false` 行為，且本次 10 個來源 dry-run 有 8 個因本機 CA/SSL 驗證失敗；#23 只有規劃文件、沒有 CLI；#42 尚無獨立五分鐘 Email 版本及完整交付 metadata；#50 尚未註冊工作或完成 7 天驗收。
- 本節只記錄建議，尚未代替 maintainer 關閉 GitHub issues。
