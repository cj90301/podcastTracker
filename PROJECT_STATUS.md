# Project Status

更新日期：2026-12-09。依本機程式、測試、執行紀錄與 GitHub 狀態整理。

## 目前進度

財經Podcast追蹤器提供每日摘要、逐集分析，以及可追溯來源的本機網站。Turso Analysis Store 已合併至 `master` 並由每日流程實際讀寫；PR #92 已合併，支援管理員專屬異常通知與手動補寄。操作人員已確認 Windows 每日排程可正常運作，連續 7 天交付仍待補齊驗收紀錄。

週一／四 Synthesis Report 已從 CLI、網站與排程移除。既有報告資料及匯出檔仍保留。

## 已實作

- RSS 檢查、音檔下載／壓縮／分段轉錄、逐集分析、TXT、成本 JSON 與 run log。
- Episode Analysis 必須有成功 transcript；RSS description 只作 metadata。
- `kol_radar_signals` 抽取題材、公司、產業、宏觀關鍵字與偏多／偏空／中性語氣。
- Daily Digest 整理當日重點、逐集分析、無新集數與失敗狀態；只有 `--send-email` 才寄信。
- 每日與 `--latest-only` 分析保存、Daily Digest 保存、歷史 daily／single-episode artifact backfill。
- SQLite 本機開發後端與 Turso 後端共用 Analysis Store；CLI 與網站可使用所選後端。Turso 不依賴本機 DB 檔案。
- 依資料庫中的成功 Episode Analysis 去重；每日流程重用已存分析，`--latest-only` 跳過已成功分析的集數。
- 轉錄片段重試、跨日期 episode retry queue，以及成功分析後移除對應 retry entry。
- 網站支援每日摘要、單集分析、題材、公司、節目與轉錄歷史。見 [網站操作文件](docs/local-web-viewer.md)。
- 排程註冊腳本與操作機設定均為每日 03:00，處理前一天。
- Daily Digest 依結果選擇訂閱者或管理員 audience，兩者交付狀態分開保存；管理員地址不寫入資料庫或日誌。
- `--resend-digest YYYY-MM-DD --send-email` 只寄送既有 Digest，不重跑 RSS、轉錄或 OpenAI，並防止重複交付。
- 本機 GPU 轉錄支援 `faster-whisper`、CUDA、模型快取與繁體中文轉換；#82 已完成 operator 實機驗收，`.env` 與程式預設為 `TRANSCRIBE_BACKEND=local`、模型 `large-v3`。


## 行為界線與已知限制

- Daily `--dry-run` 只檢查 RSS、列出目標集數並寫 run log；不產生 digest、預覽 Email body、呼叫 OpenAI／SMTP 或寫入 state／分析資料庫。
- 分析先保存；寄信成功後才將 Daily Digest 標為 `delivered`，並寫入本次新分析對應的 `processed` 交付紀錄。retry queue 可在寄信前更新，不能將整個 state.json 視為只在寄信後寫入。
- 每日流程的既有 Digest shortcut 仍可能跳過輸出；未交付訂閱者的 Digest 必須使用明確的 `--resend-digest`，不以一般重跑或 `--force` 代替。
- `--send-email` 會啟用空日輸出；空日只通知管理員。`SEND_EMPTY_EMAIL=true` 可啟用空日輸出，本身不會授權寄信。

## 已驗證

2026-09-14，以 `DATABASE_BACKEND=sqlite` 執行完整 pytest：**143 passed, 1 warning**。警告為 Starlette/httpx TestClient 棄用提示。Issue #88 的路由、SMTP envelope、獨立 audience 狀態、補寄拒絕條件與並行防重複均有測試。

PR #89 已合併至 `master`（merge commit `b4a4f44`），包含 Turso 後端、依 Analysis Store 成功資料去重，以及將 libsql 原生 panic 轉為不洩漏憑證的可控錯誤。

目前 `.env` 選用 Turso。2026-09-11 的執行紀錄顯示 2026-09-07 至 2026-09-10 四個 Daily Digest 均完成分析保存與 Email 流程。2026-12-09 執行 `--check-database`，Turso 連線與必要資料表名稱檢查通過。

同批執行以本機 CUDA、`large-v3`、`int8_float16` 完成轉錄，證明本機 GPU 路徑可運作。2026-09-12 已依 #78 的四集模型比較決議採用 `large-v3`，`medium` 保留為低顯存替代方案。四天資料是在同一天手動補跑，不是連續四天排程證據；2026-09-07 曾有一次未完成紀錄，後續重試成功。

#82 以財報狗 EP563 完成 `--latest-only` 實機驗收：35 分 21 秒音檔分兩段，以本機 CUDA 轉錄並寫入 Turso；完整流程 154.593 秒、GPU 顯存峰值 6765 MiB，兩段皆為 `backend: local` 且轉錄預估成本為 0。#84 已切換為預設本機轉錄。2026-11-11 的 03:00 每日流程完成寄送，對應 2026-11-10 的成本紀錄顯示 `backend: local` 與轉錄預估成本 0。

2026-10-23 使用 RTX 3090（24 GB）及 `large-v3`、CUDA、`float16`、batch 16 完成 2026-10-22 的每日流程。6 集分析與每日摘要均寫入資料庫，並成功寄信。這組參數可在本機選用，CUDA 預設仍沿用 RTX 3060 Ti 的 `int8_float16` 與 batch 8。詳見[本機轉錄評測紀錄](docs/verification/issue-78-local-model-evaluation.md#rtx-3090-完整流程驗證)。

本機測試指令見 [AGENTS.md](AGENTS.md#testing-guidelines)，測試後會還原原有後端環境變數。

## 待驗收與下一步

1. 在正式設定驗證 PR #92 的管理員路由與手動補寄。
2. 完成 Turso 匯出至本機 SQLite 的備份流程（#75）。
3. 整理連續一週本機轉錄的排程、成本與失敗紀錄（#80）。
4. 補齊連續 7 天的排程交付與收件驗收紀錄（#50）。
5. 依 [交付驗收文件](docs/scheduled-delivery-validation.md) 記錄連續 7 天每日交付；目前沒有已完成驗收的證據。
6. 完成 #20 的 source 停用支援與 RSS 憑證問題、#23 的實際清理命令。

## Stage 對照

| Stage | 狀態 |
| --- | --- |
| 1 單集與每日基礎流程 | 已實作；本機測試通過 |
| 1.8 Reliability Gate | 錯誤處理、日誌、重試、資料庫去重與手動補寄已於 PR #92 實作；待正式驗收 |
| 2 每日雷達 Email | 已實作管理員／訂閱者路由；持續交付待驗收 |
| 3 Windows 排程 | 每日工作已註冊並確認可執行，目前停用，7 天交付待驗收 |
| 3.5 本機網站 | 已支援每日摘要、逐集分析與雷達查詢，Turso 連線與必要表名檢查已通過 |
| 4–5 擴充與加值 | 依 ROADMAP 規劃；本次未逐項驗收 |

ROADMAP、README、兩份 PRD 與排程交付文件已同步本次狀態；PRD 保留並標示原始需求與待完成項目。操作方式以 README 與上述操作文件為準。

## 2026-09-14 Issue 關閉盤點

- 可關閉（依目前契約）：#16、#17、#18。#16 的 description fallback 與 #17 的 Email body dry-run preview 已由 PRD revision 明確取代。
- 不可關閉：#20 尚無 `enabled=false` 行為，且本次 10 個來源 dry-run 有 8 個因本機 CA/SSL 驗證失敗；#23 只有規劃文件、沒有 CLI；#42 尚無獨立五分鐘 Email 版本及完整交付 metadata；#50 尚未註冊工作或完成 7 天驗收。
- 本節只記錄建議，尚未代替 maintainer 關閉 GitHub issues。

## 2026-12-09 Issue 關閉盤點

- 已關閉為已完成：#70、#71、#72、#74。Turso 連線與必要表名檢查通過，逐集及每日分析已有實機寫入證據，Viewer 與去重有後端相容測試。
- 已關閉為不再規劃：#42、#73。PR #93 已移除週一／四 Synthesis Report 功能。
- #84 已有自動執行使用本機轉錄及零轉錄 API 成本的證據，結案前將摘要貼回 issue，並確認是否需要補查切換後首筆排程。
- #50 的 Synthesis 部分已由 PR #93 取代。每日工作曾成功執行，目前停用，仍待連續 7 天交付驗收；#80 也仍待一週本機轉錄證據。
