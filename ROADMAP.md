# Podcast Digest Roadmap

## 成功標準

主線成功標準是把專案做成「財經 KOL 共識雷達」：定期取得追蹤 podcast 內容後，讓使用者每天知道各節目重點，也能快速看出多數 KOL 正在形成共識、分歧或升溫的投資題材。

第一優先目標：

1. 每天寄送「KOL 共識雷達」與每集節目分析內容。
2. 每週一、四寄送期間內節目的「題材熱度與共識週報」。
3. 提供本機網站，可依題材、公司、節目瀏覽，也能查看所有產生過的綜整內容與報告。
4. 每集分析需抽取題材、公司、產業、宏觀關鍵字，並判斷每個題材的語氣：偏多、偏空、中性。

NotebookLM 精簡稿與 HTML 美化 email 是 nice-to-have，不阻塞 KOL 共識雷達主線。

每日 email 使用純文字 Markdown，不附檔。開頭需有 5 行以內「KOL 共識雷達」，至少包含今日共識題材、升溫題材、主要分歧、成功分析集數、失敗需確認數與預估總成本。成功摘要需依 episode 分段呈現，每集各自執行分析 prompt，不再把多集摘要送進第二次跨集整合。

每日 digest 不被週一/週四綜整取代。每日流程負責逐集分析、結構化抽取與資料收集；每日 KOL 共識雷達是當日輕量跨集整理，週一/週四題材熱度與共識週報是第二層報告，用已產生的逐集分析整理共同題材、共同公司、共同產業、宏觀變數、語氣變化、觀點差異與來源 episode。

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
- `--dry-run` 不寫 state，並可預覽 digest。
- 成本估算可人工抽查欄位合理性。

## Stage 1.8: Reliability Gate

目標是在進入每日寄信與擴頻道前，先把失敗邊界、狀態紀錄與可觀測性補齊。

### 工作項目

- 建立 `data/logs/`，記錄 RSS 抓取、下載、壓縮、轉錄、摘要、成本、寄信與錯誤。
- 加入 config validation，檢查 JSON 格式、source name 不重複、RSS URL 不空，以及 `enabled`、`category`、`priority` 的預設行為。
- 部分 RSS 或 episode 失敗時不中斷整批流程。
- 音檔不存在但有 RSS description 時，用 description 產生摘要並標示「未轉錄，僅依 RSS description 摘要」。
- 轉錄失敗且 description 可用時，fallback 到 description 摘要，並標示「轉錄失敗，改用 RSS description 摘要」。
- 若轉錄失敗且 description 不可用，列入「失敗需人工確認」，不寫入 state。
- `data/state.json` 記錄 `summary_source`、`emailed_at`、`digest_date`、`delivery_status`；email 未成功寄出時不得寫入 state。
- `--force` 可把 `description_fallback` 摘要升級成完整 `transcript` 摘要，並重新寄出。

### 驗收標準

- 每次執行都有 log file。
- 單一 source/episode 失敗不影響其他成功項目。
- `--dry-run --send-email` 只模擬 recipient、subject、body，不連 SMTP、不寫 state。
- email 成功寄出後才更新 state。

## Stage 2: 每日 Email 交付主線

目標是每天都寄出一封純文字 Markdown「KOL 共識雷達」與逐集分析摘要。

### 工作項目

- 沒有新集數時也寄 email，列出所有追蹤頻道並標示沒有新集數。
- 部分失敗時也寄 email，內容分為「成功摘要」、「無新集數」、「失敗需人工確認」。
- email 開頭提供「KOL 共識雷達」：今日共識題材、升溫題材、主要分歧、單集但值得追蹤、宏觀關鍵字。
- 「成功摘要」不得改寫成跨集總結；只呈現每集已產生的獨立摘要。
- email 總覽顯示當日處理集數、預估總成本與整體狀態。
- 成功摘要區顯示每集成本小計；token、模型、音檔大小等細節保留在 `data/costs/*.json`。
- 不設 episode 處理上限，但支援警示門檻，例如 `COST_WARNING_USD`、`EPISODE_WARNING_COUNT`。
- 超過警示門檻時照常處理與寄信，但 email 總覽需標示成本偏高或集數偏多。

### 驗收標準

- 每日 email 必定寄出，除非 SMTP 本身失敗。
- email 開頭可在 5 分鐘內掌握今日 KOL 共識、分歧與值得追蹤題材。
- 空摘要 email 可供人工確認所有追蹤頻道都已檢查。
- email 失敗時不更新 `data/state.json`，下次排程可重新處理。
- email 使用純文字 Markdown，不附 digest、transcript、cost JSON 或音檔。

## Stage 3: Windows 排程與 7 天驗收

目標是讓每日寄信流程在本機自動穩定運作。

### 工作項目

- 使用 `scripts/Register-PodcastDigestTask.ps1` 設定 Windows Task Scheduler。
- 確認排程使用正確 working directory、Python path 與 `.env`。
- 每天執行結果需有 log 可查。

### 驗收標準

- 連續 7 天每日收到 email。
- email 可包含正常摘要、無新集數報告或部分失敗報告。
- 7 天內若 SMTP 失敗、排程未啟動、state 誤更新或無 email，Stage 3 不算完成。

## Stage 3.5: 週一/週四題材熱度與共識週報、本機網站

目標是把每日逐集分析沉澱成可查詢資料庫，並在週一、週四產生真正值得閱讀的「題材熱度與共識週報」。

### 工作項目

- 新增本機 SQLite：`data/podcast_tracker.db`。
- 每日逐集分析完成後寫入 `episodes`、`episode_analyses` 與抽取結果資料表，並保留既有 TXT/JSON artifact。
- 新增 backfill/import 指令，將既有 `data/digests/` 與成本 artifact 匯入資料庫。
- 週一 08:00 產生上週四 00:00 到週日 23:59 的綜整報告。
- 週四 08:00 產生本週一 00:00 到週三 23:59 的綜整報告。
- 報告期間以分析產生時間為準，時區固定 `Asia/Taipei`。
- 綜整報告列出題材熱度、共識度、語氣分布、共同公司、共同產業、宏觀關鍵字、來源節目、來源集數、分析日期與原始 link。
- 共同題材與共同公司至少需被 2 個 episode 提到；只被 1 集提到但重要者可放入「單集但值得追蹤」區。
- 週一/週四 email 提供精簡版，網站保存完整可追溯版。
- 第一版本機網站使用 FastAPI + Jinja/HTMX + SQLite，先只讀。
- 公司標準化先用 `config/company_aliases.json`，題材標準化後續再建立 taxonomy。

### 驗收標準

- 每日逐集分析完成後可在 SQLite 查到 episode 與 analysis metadata。
- 可用指令匯入既有分析結果。
- 週一/週四期間計算有測試涵蓋。
- 綜整報告每個共同題材與公司都可追溯來源 episode。
- 本機網站可查看最新綜整、歷史綜整、逐集分析、公司頁、題材頁、節目頁、所有報告列表。
- 題材頁可查看熱度變化、語氣變化、來源 episode 與相關公司/產業/宏觀關鍵字。
- 第一版不需要公開部署、登入或網站編輯功能。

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
- `data/state.json` 去重與 delivery metadata 測試。
- `--dry-run` 與 `--dry-run --send-email` 不寫 state、不寄信測試。
- email mock 測試，包含空摘要、部分失敗、SMTP 失敗。
- 多集摘要測試：確認每集各自呼叫摘要流程，且每日 digest 不做二次模型整合。
- description fallback 與完全失敗不寫 state 測試。
- cost JSON schema 與警示門檻測試。
- 逐集結構化抽取測試：題材、公司、產業、宏觀關鍵字與題材語氣。
- 週一/週四報告期間計算測試，包含跨週與 `Asia/Taipei`。
- SQLite 初始化、每日分析寫入與 backfill/import 測試。
- company alias normalization 測試，例如 `TSMC`、`2330`、`台積電` 合併。
- topic normalization 與題材語氣彙總測試。
- 本機網站主要頁面空狀態與資料顯示測試。
- 缺少 OpenAI key、SMTP 設定或 ffmpeg 時，錯誤訊息需清楚可行動。
