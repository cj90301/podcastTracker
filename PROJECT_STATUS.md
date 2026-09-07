# Project Status

更新日期：2026-09-06。依本機程式與測試整理，不代表遠端分支已合併或正式環境已驗收。

## 目前進度

主線是「財經 KOL 共識雷達」：每日逐集分析與雷達、每週一／四題材熱度與共識報告，以及可追溯來源的本機網站。核心功能已實作；正式 Turso 連線、Windows 排程啟用與連續 7 天交付仍待驗收。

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

## 行為界線與已知限制

- Daily `--dry-run` 只檢查 RSS、列出目標集數並寫 run log；不產生 digest、預覽 Email body、呼叫 OpenAI／SMTP 或寫入 state／分析資料庫。
- Synthesis `--dry-run` 會讀取所選分析資料庫、預覽期間與輸入數；不產生報告或寄信。Turso 模式仍需可用連線。
- 分析先保存；寄信成功後才將 Daily Digest 標為 `delivered`，並寫入本次新分析對應的 `processed` 交付紀錄。retry queue 可在寄信前更新，不能將整個 state.json 視為只在寄信後寫入。
- 每日流程在「無待處理集數、無處理錯誤、當日 Daily Digest 已存在」時跳過輸出，未依 email status 區分。SMTP 失敗或先前未要求寄信後，直接重跑不保證補寄，仍需後續處理與驗收。
- `--send-email` 會啟用空日輸出，但仍受既有 Daily Digest 跳過條件影響。`SEND_EMPTY_EMAIL=true` 可啟用空日輸出，本身不會授權寄信。

## 已驗證

2026-09-06，以 `DATABASE_BACKEND=sqlite` 執行完整 pytest：**116 passed, 1 warning**。警告為 Starlette/httpx TestClient 棄用提示。

同日未覆寫後端的測試為 99 passed、17 failed；失敗涉及 Turso/libsql 讀取 Windows 平台憑證遭拒（PermissionDenied）。SQLite 測試通過不代表正式 Turso 已驗證，此環境問題尚未解決。

本機測試指令見 [AGENTS.md](AGENTS.md#testing-guidelines)，測試後會還原原有後端環境變數。

## 待驗收與下一步

1. 確認正式 Turso 連線與 schema，查明 Windows 憑證讀取問題。
2. 確認 Windows 排程註冊與執行結果。本次名稱含 Podcast 的排程查詢未回傳項目，不等同證明沒有其他名稱的排程。
3. 依 [交付驗收文件](docs/scheduled-delivery-validation.md) 記錄連續 7 天每日交付與週一／四綜整；目前沒有已完成驗收的證據。
4. 驗證 SMTP 失敗與既有未交付 Daily Digest 的補寄流程。
5. 重新確認 GitHub issue／PR 狀態。舊文件記錄 #45–#54 功能已在本機完成；本次未重新查詢 GitHub，不宣稱 issue 已關閉或分支已合併。

## Stage 對照

| Stage | 狀態 |
| --- | --- |
| 1 單集與每日基礎流程 | 已實作；本機測試通過 |
| 1.8 Reliability Gate | 錯誤處理、日誌、重試已實作；交付恢復與正式環境待驗收 |
| 2 每日雷達 Email | 已實作；持續交付待驗收 |
| 3 Windows 排程 | 註冊腳本已實作；實機啟用與 7 天觀察待確認 |
| 3.5 綜整與網站 | 主要查詢／生成流程已實作；Turso 正式環境待驗證 |
| 4–5 擴充與加值 | 依 ROADMAP 規劃；本次未逐項驗收 |

ROADMAP、CONTEXT、兩份 PRD 與 ADR 0001／0002 已同步本次文件更新；PRD 保留並標示原始需求與待完成項目。操作方式以 README 與上述操作文件為準。
