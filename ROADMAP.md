# Podcast Digest Roadmap

更新日期：2026-09-14。本文件保留產品目標與驗收標準；工作項目列出不代表全部完成。實作證據與正式環境驗收見 [PROJECT_STATUS.md](PROJECT_STATUS.md)。

## 目前優先順序

| 範圍 | 目前狀態與下一步 |
| --- | --- |
| Stage 0–1 | 基礎流程、設定與測試已存在；持續維護安裝文件 |
| Stage 1.8–2 | 分析去重、重試、管理員專屬異常通知與手動補寄已於 PR #92 實作；待正式環境驗收 |
| Stage 3 | 排程腳本已實作；兩個預設 Windows 工作尚未註冊，連續 7 天驗收未開始 |
| Stage 3.5 | Turso 每日流程已有端到端操作證據；備份、專用連線檢查及進階趨勢瀏覽仍需補齊／驗收 |
| Stage 4–5 | 後續規劃；不因核心測試通過而視為完成 |

下一步補上 Turso 至本機 SQLite 備份與專用連線檢查，完成本機 GPU 預設切換後，再註冊排程並開始 7 天驗收。PR #92 的手動補寄與管理員路由已有模擬 SMTP 測試，但尚未取代正式排程收信證據。

## 成功標準

主線成功標準是把專案做成「財經 KOL 共識雷達」：定期取得追蹤 podcast 內容後，讓使用者每天知道各節目重點，也能快速看出多數 KOL 正在形成共識、分歧或升溫的投資題材。

第一優先目標：

1. 每天寄送「KOL 共識雷達」與每集節目分析內容。
2. 提供本機網站，可依每日摘要、單集分析、題材、公司與節目瀏覽。
4. 每集分析需抽取題材、公司、產業、宏觀關鍵字，並判斷每個題材的語氣：偏多、偏空、中性。

NotebookLM 精簡稿與 HTML 美化 email 是 nice-to-have，不阻塞 KOL 共識雷達主線。

每日 email 使用純文字 Markdown，不附檔。開頭需有 5 行以內「KOL 共識雷達」，至少包含今日共識題材、升溫題材、主要分歧、成功分析集數、失敗需確認數與預估總成本。成功摘要需依 episode 分段呈現，每集各自執行分析 prompt，不再把多集摘要送進第二次跨集整合。

每日流程負責逐集分析、結構化抽取與資料收集；每日 KOL 共識雷達整理當天的題材、公司與觀點。

## Stage 0: 文件與環境清理

目標是讓專案可重複安裝、試跑與交接。

### 工作項目

- 確認 README、roadmap、status 文件皆使用 UTF-8，且沒有舊專案名稱或舊絕對路徑。
- 補齊 `.env.example`、ffmpeg、OpenAI key、Gmail SMTP 與成本估算設定說明。
- 確認 README 主要指令使用 `.\.venv\Scripts\python.exe`，不依賴全域 `py` 或 `python`。
- 建立 smoke test 指令，例如 config 解析、CLI help、ffmpeg 檢查與 dry-run。

### 驗收標準

- 新使用者可照 README 建立環境並執行 Stage 1 試跑。
- 文件沒有舊名稱或硬編的個人絕對路徑。
- 設定檔可被 Python 正常解析。

## Stage 1: 單集與每日 Digest 穩定產出

目標是證明從 RSS 到 digest TXT、成本 JSON、state 的基本流程可穩定運作。

### 工作項目

- 從 1 到 3 個 Podcast RSS 取得節目、下載音檔、壓縮、轉錄與摘要。
- 分析產生摘要時必須以 episode 為單位執行；一集一次 prompt、一集一份摘要。
- 每集分析需輸出結構化欄位：題材、公司、產業、宏觀關鍵字、每個題材語氣、代表性論點與風險。
- 每集摘要需保留原始 episode link；若 RSS 未提供，需標示「原始連結：未提供」。
- 每日 digest 只組裝各集摘要與狀態資訊，不做跨集二次生成，避免不同集數內容混淆。
- 輸出 UTF-8 digest TXT 與 `data/costs/*.json`。
- `--dry-run` 不更新 `data/state.json`。
- 成本 JSON 記錄模型、token usage、音檔資訊與預估費用。

### 驗收標準

- 單集最新 episode 與每日流程都可重複執行。
- 多集同日處理時，每集在輸出中有獨立標題、原始連結與摘要內容。
- 每集分析結果可被程式讀出題材、公司、產業、宏觀關鍵字與題材語氣。
- 輸出的 TXT 可正常讀取中文。
- Daily `--dry-run` 僅檢查 RSS、列出集數並寫 run log；不寫 state／分析資料庫、不產生 digest。
- 成本估算可人工抽查欄位合理性。

## Stage 1.8: Reliability Gate

目標是在進入每日寄信與擴頻道前，先把失敗邊界、狀態紀錄與可觀測性補齊。

### 工作項目

- 建立 `data/logs/`，記錄 RSS 抓取、下載、壓縮、轉錄、摘要、成本、寄信與錯誤。
- 加入 config validation，檢查 JSON 格式、source name 不重複、RSS URL 不空，以及 `enabled`、`category`、`priority` 的預設行為。
- 部分 RSS 或 episode 失敗時不中斷整批流程。
- RSS description 僅作為 episode metadata，不得作為 Episode Analysis 的內容來源。
- 音檔不存在或轉錄失敗時，列入「失敗需人工確認」，不建立 Episode Analysis、不加入 Daily Digest item，也不寫入成功 state。
- 成功 Episode Analysis 寫入所選 Analysis Store，作為去重依據；`data/state.json` 的 `processed` 保存交付 metadata，`failed_episodes` 保存跨日期重試紀錄。分析保存與 retry 更新可先於 SMTP。
- `--force` 可在取得 transcript 後重新處理先前失敗的 episode。

### 驗收標準

- 每次執行都有 log file。
- 單一 source/episode 失敗不影響其他成功項目。
- Daily `--dry-run --send-email` 忽略寄信旗標，只檢查 RSS；不預覽 Email body、不連 SMTP、不寫 state／分析資料庫。
- email 成功後才將 Daily Digest 標為 `delivered`，並寫入本次新分析的 `processed` 交付紀錄；retry queue 可提前更新。

## Stage 2: 每日 Email 交付主線

目標是每天都寄出一封純文字 Markdown「KOL 共識雷達」與逐集分析摘要。

### 工作項目

- 沒有新集數時寄給管理員，列出所有追蹤頻道並標示沒有新集數，不寄一般收件者或 Bcc。
- 最終轉錄失敗（包含成功／失敗混合）時整封只寄管理員；其他部分失敗若仍有成功分析，維持一般收件者寄送。
- email 開頭提供「KOL 共識雷達」：今日共識題材、升溫題材、主要分歧、單集但值得追蹤、宏觀關鍵字。
- 「成功摘要」不得改寫成跨集總結；只呈現每集已產生的獨立摘要。
- email 總覽顯示當日處理集數、預估總成本與整體狀態。
- 成功摘要區顯示每集成本小計；token、模型、音檔大小等細節保留在 `data/costs/*.json`。
- 不設 episode 處理上限，但支援警示門檻，例如 `COST_WARNING_USD`、`EPISODE_WARNING_COUNT`。
- 超過警示門檻時照常處理與寄信，但 email 總覽需標示成本偏高或集數偏多。

### 驗收標準

- 每日通知必定寄出，除非 SMTP 本身失敗；正常結果寄訂閱者，無集數、零成功分析及最終轉錄失敗只寄管理員。
- email 開頭可在 5 分鐘內掌握今日 KOL 共識、分歧與值得追蹤題材。
- 管理員收到的空摘要 email 可供人工確認所有追蹤頻道都已檢查。
- SMTP 失敗不得標記成功交付；`--resend-digest YYYY-MM-DD --send-email` 應只讀取既有 Digest、重用成功分析並防止重複寄送。
- email 使用純文字 Markdown，不附 digest、transcript、cost JSON 或音檔。

## Stage 3: Windows 排程與 7 天驗收

目標是讓每日寄信流程在本機自動穩定運作。

### 工作項目

- 使用 `scripts/Register-PodcastDigestTask.ps1` 設定 Windows Task Scheduler：每日 00:00 以 `--date yesterday --send-email` 處理前一天。
- 確認排程使用正確 working directory、Python path 與 `.env`。
- 每天執行結果需有 log 可查。

### 驗收標準

- 連續 7 天每日收到 email。
- email 可包含正常摘要、無新集數報告或部分失敗報告。
- 7 天內若 SMTP 失敗、排程未啟動、state 誤更新或無 email，Stage 3 不算完成。

## Stage 3.5: 分析資料庫與本機網站

- 以 Analysis Store 保存 Episode Analysis、Daily Digest 與交付紀錄，支援 SQLite 與 Turso。
- 提供分析匯入、唯讀 schema 檢查和 Turso 至本機 SQLite 備份。
- 本機網站可瀏覽每日摘要、單集分析、題材、公司、節目與轉錄歷史，並回查支援該訊號的單集分析。

## Stage 4: 擴頻道與 Prompt/Model 評測

目標是在每日交付穩定後，擴充追蹤範圍並改善摘要品質與成本。

### 工作項目

- 將追蹤頻道數量增加至 5 到 10 個。
- 優化 source 設定，支援停用、分類與優先順序。
- 建立 prompt version，例如 `finance-v1`、`finance-v2`。
- 比較 2 到 3 組轉錄與分析 model，記錄品質、速度與成本。

### 驗收標準

- 所有啟用 RSS source 都能通過 validation。
- 摘要格式固定，包含重點、風險、可行動資訊與原始連結。
- 文件中有推薦 prompt/model 設定與原因。

## Stage 5: Nice-to-Have

### NotebookLM 精簡稿

- 新增 `--write-notebooklm` 或類似參數。
- 輸出 `data/notebooklm/episode-title-clean-transcript.txt`。
- 內容比完整逐字稿短，但保留主要脈絡、名詞、數字、案例與結論。

### HTML Email 美化

- 可選擇產出 HTML 格式 email，改善手機閱讀與視覺層級。
- HTML email 不取代純文字 Markdown，先作為可選輸出。

### 音檔清理

- 原始音檔、壓縮音檔與音檔切段先保留 30 天。
- 轉錄稿、digest、cost JSON、NotebookLM 精簡稿長期保留。
- 先提供手動清理命令，不預設加入每日排程：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --cleanup-audio --older-than-days 30 --dry-run
.\.venv\Scripts\python.exe .\src\podcast_digest.py --cleanup-audio --older-than-days 30 --confirm
```

## 測試與驗證項目

- RSS parsing 測試。
- config validation 測試。
- Analysis Store 成功分析去重、`state.json` delivery metadata 與 retry queue 測試。
- `--dry-run` 與 `--dry-run --send-email` 不寫 state、不寄信測試。
- email mock 測試，包含空摘要、部分失敗、SMTP 失敗。
- 多集摘要測試：確認每集各自呼叫摘要流程，且每日 digest 不做二次模型整合。
- transcript quality gate：即使有 RSS description，轉錄失敗也不得建立成功分析；失敗可寫入 retry queue。
- cost JSON schema 與警示門檻測試。
- 逐集結構化抽取測試：題材、公司、產業、宏觀關鍵字與題材語氣。
- SQLite 初始化、共用 Analysis Store 保存／backfill，以及 mock Turso connector 測試；Turso 專用連線／schema 檢查與備份獨立驗證。
- company alias normalization 測試，例如 `TSMC`、`2330`、`台積電` 合併。
- topic normalization 與題材語氣彙總測試。
- 本機網站主要頁面空狀態與資料顯示測試。
- 缺少 OpenAI key、SMTP 設定或 ffmpeg 時，錯誤訊息需清楚可行動。

本機測試請依 [AGENTS.md](AGENTS.md#testing-guidelines) 明確選擇 SQLite 並還原環境；驗收紀錄見 [排程交付文件](docs/scheduled-delivery-validation.md)。
