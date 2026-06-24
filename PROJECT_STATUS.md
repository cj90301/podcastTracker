# Project Status

更新日期：2026-06-24

## 目前階段

目前專案主成功標準已重新定義為：**財經 KOL 共識雷達**。

系統應定期取得追蹤的財經 podcast 內容，讓使用者：

1. 每天收到「KOL 共識雷達」與每集節目分析內容。
2. 每週一、四收到期間內節目的「題材熱度與共識週報」。
3. 在本機網站依題材、公司、節目瀏覽，並查看所有產生過的綜整內容與報告。
4. 在每集分析中取得題材、公司、產業、宏觀關鍵字，以及每個題材的偏多/偏空/中性語氣。

NotebookLM 精簡稿與 HTML email 美化列為 nice-to-have，不阻塞 KOL 共識雷達主線。

目前處於 **Stage 1.8: Reliability Gate** 與 **Stage 2: 每日 KOL 共識雷達 Email** 的交界；同時已有 **Stage 3.5: 週一/週四題材熱度與共識週報、本機網站** 的 PRD、domain language、ADR、prompt、資料庫與網站雛形。

## 最新進度摘要

- 已建立 `PRD_WEEKLY_SYNTHESIS_AND_LOCAL_WEB.md`，定義週一/週四綜整、本機 SQLite、本機網站、empty/failed report 與 email metadata 規則。
- 已建立 `CONTEXT.md`，統一 Episode Analysis、Daily Digest、Synthesis Report、Source Reference、Cross-Source Signal 等專案語言。
- 已建立 ADR：
  - `docs/adr/0001-sqlite-for-local-analysis-store.md`
  - `docs/adr/0002-local-first-read-only-web-viewer.md`
- 已新增 YAML prompt 設定：
  - `config/analysis_prompts.yaml`
  - `config/analysis_prompts.yaml.example`
- 已保留 legacy properties prompt 支援，程式現在預設優先讀 YAML，並可 fallback 到 properties。
- 已建立週一/週四綜整實作 issues：GitHub #36 到 #42。
- 目前程式已包含 SQLite 分析儲存、mention extraction、週期計算、synthesis report、本機 web app 與相關測試檔。
- 需要把新產品目標補進現有 prompt/schema：每集分析要穩定抽取題材、公司、產業、宏觀關鍵字，並判斷題材語氣。
- 上次記錄測試結果為 `33 passed`；拉取最新 master 後尚未在本分支重新執行完整測試。

## 階段狀態

### Stage 0: 文件與環境清理

- 已完成：README 排程範例改為相對路徑，不再保留舊專案名稱或硬編絕對路徑。
- 已完成：README 明確以 `.\.venv\Scripts\python.exe` 作為主要執行方式。
- 已完成：`AGENTS.md` 補充讀寫 Markdown/text 文件需明確使用 UTF-8。
- 待補強：建立 smoke test 指令清單。

### Stage 1: 單集與每日 Digest 穩定產出

- 已完成：使用 RSS 取得 Gooaye 股癌最新節目資訊。
- 已完成：下載、壓縮、切段、轉錄與中文摘要。
- 已完成：每日流程逐集執行分析，每集產生各自摘要；每日 digest 只組裝結果，不做跨集二次整合。
- 已完成：輸出 UTF-8 TXT 分析結果。
- 已完成：`--source-name` 搭配 `--latest-only`。
- 已完成：單集與每日流程輸出成本 JSON。
- 已完成：每日 digest 保留每集 episode link；無 link 時明確標示。
- 已完成：`--dry-run` 不更新 `data/state.json` 的測試覆蓋。
- 已完成：prompt 設定改為優先讀 `config/analysis_prompts.yaml`，並保留 legacy properties fallback。
- 待調整：逐集分析格式需升級為「可結構化抽取」的 KOL 分析內容，至少包含題材、公司、產業、宏觀關鍵字、題材語氣、代表論點與風險。
- 待調整：分析 artifact 與 SQLite 欄位需能支援每日 KOL 共識雷達與週報統計，不只保存自然語言摘要。

### Stage 1.8: Reliability Gate

- 已完成：run log 基礎設施與多處流程 log。
- 已完成：config validation 測試，錯誤訊息可指出設定缺口。
- 已完成：description-only 與 description-fallback 摘要路徑。
- 已完成：state delivery metadata 基礎欄位，例如 `summary_source`、`emailed_at`、`digest_date`、`delivery_status`。
- 已完成：email 失敗時不更新 state 的測試覆蓋。
- 待補強：`--dry-run --send-email` 完整預覽 recipient、subject、body，且不連 SMTP、不寫 state。

### Stage 2: 每日 KOL 共識雷達 Email

- 已存在：寄信功能與 Gmail SMTP 設定欄位。
- 已完成：每日 digest 以純文字 Markdown 保存並可寄出。
- 已完成：部分 RSS 或 episode 失敗時仍保留成功摘要，並列出錯誤。
- 待調整：每日 email 開頭需從普通狀態總覽升級為「KOL 共識雷達」，包含今日共識題材、升溫題材、主要分歧、單集但值得追蹤、宏觀關鍵字。
- 待執行：沒有新集數也寄 email，列出所有追蹤頻道。
- 待執行：每日 email 模板收斂為正式狀態報告，明確分為成功摘要、無新集數、失敗需人工確認。
- 待執行：成本/集數警示門檻。

### Stage 3: Windows 排程與 7 天驗收

- 已存在：Windows 排程註冊腳本 `scripts/Register-PodcastDigestTask.ps1`。
- 待驗證：排程可在本機每天穩定執行。
- 待驗證：連續 7 天每日收到 email。

### Stage 3.5: 週一/週四題材熱度與共識週報、本機網站

- 已決策：每日 digest 不被取代，仍作為逐集分析與資料收集管線。
- 已決策：週一/週四題材熱度與共識週報以每日逐集分析後產生的內容為資料來源。
- 已決策：週一 08:00 報告涵蓋上週四 00:00 到週日 23:59；週四 08:00 報告涵蓋本週一 00:00 到週三 23:59，時區為 `Asia/Taipei`。
- 已決策：報告期間以分析結果產生時間為準，不以 episode 發布日為準。
- 已決策：第一版使用本機 SQLite 與本機網站，之後保留對外部署路徑。
- 已完成：PRD、CONTEXT glossary 與 ADR。
- 已完成：週一/週四綜整 prompt 已加入 YAML prompt 設定。
- 已完成：GitHub issue #36 到 #42 已建立，並標記 `ready-for-agent`。
- 已完成/已存在：SQLite schema、analysis store、mention extraction、synthesis report、FastAPI + Jinja/HTMX 本機網站的第一版程式與測試檔已在最新 master 中出現。
- 待驗證：在本分支重新執行測試與 CLI smoke check，確認最新 master 的資料庫、綜整與網站功能可正常運作。
- 待調整：週報內容需明確改成「題材熱度與共識週報」，輸出題材熱度、共識度、語氣分布、相關公司/產業、宏觀關鍵字與來源 episode。
- 待調整：本機網站需確認有題材、公司、節目瀏覽入口，並能看到所有歷史綜整內容與報告。

### Stage 4: 擴頻道與 Prompt/Model 評測

- 已開始：分析 prompt 已調整為更保守的市場筆記格式。
- 已完成：prompt 從 properties 遷移到 YAML，較適合維護多行 prompt。
- 待執行：擴充到 5 到 10 個頻道。
- 待執行：prompt version 與 model 成本/品質評測。

### Stage 5: Nice-to-Have

- NotebookLM：已完成一次手動驗證，待整合為可選 CLI。
- HTML email：尚未開始。
- 音檔清理：決策為先記錄手動命令，不預設自動排程。

## 目前已驗證產物

- `data/audio/gooaye-ep670.mp3`: 原始音檔，約 49.84 MB。
- `data/audio_compressed/gooaye-ep670-mono-48k.mp3`: 壓縮音檔，約 17.89 MB。
- `data/transcripts/gooaye-ep670-transcript.txt`: OpenAI 轉錄稿。
- `data/digests/gooaye-ep670-analysis.txt`: 中文分析結果。
- `data/notebooklm/gooaye-ep670-clean-transcript.txt`: NotebookLM 精簡稿。

## 已具備功能

- 讀取 Podcast RSS。
- 解析 episode 標題、發布時間、連結、音檔 URL。
- 下載、壓縮與切段 Podcast 音檔。
- 尋找 ffmpeg，支援 `.env`、portable ffmpeg、系統 PATH、`imageio-ffmpeg`。
- 使用 OpenAI 逐集進行音訊轉錄與繁體中文財經摘要。
- 輸出 UTF-8 TXT。
- 指定單一 RSS source 並處理最新一集。
- 輸出成本估算報告到 `data/costs/`。
- 記錄已處理 episode，避免重複處理。
- 可選擇寄送 email。
- 可用 Windows Scheduled Task 自動執行。
- 可使用 YAML prompt 設定維護逐集分析與週一/週四綜整 prompt。
- 可使用本機 SQLite 保存分析資料與綜整報告雛形。
- 可使用本機 web app 瀏覽分析與報告雛形。

## 已建立 GitHub Issues

### 週一/週四綜整與本機網站

- #36 Persist Episode Analyses to SQLite
- #37 Backfill Existing Episode Analyses Into SQLite
- #38 Generate Scheduled Synthesis Report Periods
- #39 Create Synthesis Reports From Episode Analyses
- #40 Persist Mentions and Source References
- #41 Build Read-Only Local Web Viewer
- #42 Send Scheduled Synthesis Email Summary

### 建議下一步

1. 先驗證最新 master 已拉入的 SQLite、mention extraction、synthesis report 與 web app 測試是否全綠。
2. 調整逐集 prompt/schema，讓 episode analysis 穩定輸出題材、公司、產業、宏觀關鍵字與題材語氣。
3. 將每日 email 改成「KOL 共識雷達 + 逐集分析」。
4. 將週一/週四綜整改成「題材熱度與共識週報」，補齊熱度、共識度、語氣分布與來源追溯。
5. 驗證本機網站可依題材、公司、節目瀏覽，也能查看所有歷史綜整與報告。

## 建議 Issue 開立方式

建議以「一個 issue 對應一個可驗收成果」來拆。每個 issue 建議包含：

- Title：動詞開頭，描述具體成果。
- Labels：`stage-1`、`reliability`、`email`、`automation`、`prompt`、`cost`、`docs` 等。
- Problem：目前缺口。
- Scope：這張 issue 要做什麼。
- Acceptance Criteria：完成判斷標準。
- Notes：相關檔案、測試方式、風險。

## 建議開立 Issues

### Issue 1: 驗證單集與每日 Digest 流程

Labels：`stage-1`, `cli`, `mvp`

Scope：

- 驗證 `--source-name`、`--latest-only`、每日流程與 `--dry-run`。
- 確認 digest、transcript、compressed audio、cost JSON 都會輸出。
- 確認每日流程以 episode 為單位逐集呼叫分析，並為每集保留各自摘要區塊。
- 確認每日 digest 不把多集摘要送入第二次模型整合，避免跨集混淆。
- 確認每集摘要包含原始 episode link。

Acceptance Criteria：

- [ ] 可用一行指令處理指定頻道最新一集。
- [ ] 每日流程可輸出 digest TXT 與 cost JSON。
- [ ] `--dry-run` 不更新 `data/state.json`。
- [ ] 同日多集處理時，每集摘要各自分段呈現，不被合併改寫。
- [ ] 每集摘要包含原始 link 或標示未提供。

### Issue 2: 驗證並文件化成本估算

Labels：`stage-1`, `cost`

Scope：

- 驗證 cost JSON 欄位合理性。
- README 說明成本估算僅供參考，實際帳單以 OpenAI usage dashboard 為準。
- email 未來只顯示總成本與每集小計，細節留在 JSON。

Acceptance Criteria：

- [ ] 成本紀錄寫入 JSON。
- [ ] 至少包含 transcription cost 與 summary cost。
- [ ] 有 cost JSON schema 或 smoke check。

### Issue 3: 建立 Reliability Gate

Labels：`reliability`, `logging`, `config`

Scope：

- 建立 `data/logs/`。
- 加入 config validation。
- 部分 RSS 或 episode 失敗不中斷整批流程。
- 實作 description fallback 與失敗人工確認區。

Acceptance Criteria：

- [ ] 每次執行都有 log file。
- [ ] 單一 source/episode 失敗不影響其他項目。
- [ ] config 格式錯誤時有清楚錯誤訊息。
- [ ] 轉錄失敗時可 fallback 到 RSS description。
- [ ] 完全失敗的 episode 不寫 state。

### Issue 4: 強化 State 與 Delivery Metadata

Labels：`reliability`, `state`, `email`

Scope：

- state entry 記錄 `summary_source`、`emailed_at`、`digest_date`、`delivery_status`。
- email 成功寄出後才更新 state。
- `--force` 可將 `description_fallback` 升級成 `transcript` 摘要並重新寄出。

Acceptance Criteria：

- [ ] email 失敗時不更新 state。
- [ ] fallback 摘要成功寄出後可寫 state。
- [ ] `--force` 可重新處理已寄出的 episode。

### Issue 5: 建立每日 KOL 共識雷達 Email

Labels：`stage-2`, `email`

Scope：

- email 使用純文字 Markdown，不附檔。
- 開頭 5 行內提供 KOL 共識雷達。
- KOL 共識雷達包含今日共識題材、升溫題材、主要分歧、單集但值得追蹤、宏觀關鍵字。
- 內容分為成功摘要、無新集數、失敗需人工確認。
- 成功摘要區依 episode 分段呈現，直接使用每集已產生的摘要內容。
- 不在 email 產生階段對多集摘要再做模型整合。
- 沒有新集數也寄 email，列出所有追蹤頻道。
- 部分失敗也寄 email。

Acceptance Criteria：

- [ ] 每日 email 必定寄出，除非 SMTP 本身失敗。
- [ ] email 開頭可快速回答「今天多數 KOL 在講什麼、方向是否一致、哪些題材升溫」。
- [ ] 空摘要 email 列出所有已檢查頻道。
- [ ] 部分失敗 email 包含成功、無新集、失敗三區。
- [ ] 成功摘要區保留每集標題、原始 link 與該集摘要，不混入其他集內容。
- [ ] `--dry-run --send-email` 只模擬 recipient、subject、body。

### Issue 6: 加入成本與集數警示門檻

Labels：`stage-2`, `cost`, `email`

Scope：

- 不限制每日 episode 數量。
- 新增 `COST_WARNING_USD`、`EPISODE_WARNING_COUNT` 或等效設定。
- 超過門檻時照常處理，但 email 總覽標示警示。

Acceptance Criteria：

- [ ] 成本偏高時 email 顯示警示。
- [ ] 集數偏多時 email 顯示警示。
- [ ] 不因超過門檻而跳過處理。

### Issue 7: 驗證 Windows 排程與 7 天交付

Labels：`stage-3`, `automation`, `windows`

Scope：

- 使用 `scripts/Register-PodcastDigestTask.ps1` 註冊排程。
- 確認 working directory、Python path、`.env` 正確。
- 連續 7 天驗證每日 email。

Acceptance Criteria：

- [ ] Windows Task Scheduler 中成功建立任務。
- [ ] 連續 7 天每日收到 email。
- [ ] 每天執行結果有 log 可查。
- [ ] 7 天內無 SMTP 失敗、排程未啟動、state 誤更新或漏信。

### Issue 7.5: 建立週一/週四題材熱度與共識週報、本機網站

Labels：`stage-3.5`, `synthesis`, `web`, `database`

Scope：

- 新增 SQLite schema，讓每日逐集分析結果可被查詢與追溯。
- 新增 backfill/import 指令，匯入既有分析 artifact。
- 新增週一/週四期間計算與綜整報告產生流程。
- 綜整報告列出題材熱度、共識度、語氣分布、共同公司、共同產業、宏觀關鍵字，以及來源節目與集數。
- 新增本機網站查看最新綜整、歷史綜整、逐集分析、公司與題材頁。
- 週一/週四 email 寄出精簡版，網站保存完整可追溯版。

Acceptance Criteria：

- [ ] 每日逐集分析完成後寫入 SQLite，並保留原本 TXT/JSON artifact。
- [ ] 週一/週四報告期間符合 PRD 規則，且以分析產生時間為準。
- [ ] 共同題材與共同公司至少需有 2 個 episode 來源。
- [ ] 週報可看出哪些題材升溫、降溫、共識高、分歧高。
- [ ] 題材語氣可彙總為偏多、偏空、中性與分歧。
- [ ] 每個題材與公司都列出來源節目、集數、分析日期與原始 link。
- [ ] 本機網站可查看最新報告、歷史報告與單集分析全文。
- [ ] 週一/週四 email 提供 5 分鐘可讀的精簡版。

### Issue 8: 擴充 RSS 頻道設定到 5 到 10 個

Labels：`stage-4`, `config`

Scope：

- 新增 2 到 7 個目標頻道。
- 為 source 增加 `enabled`、`category`、`priority`。
- 驗證每個 RSS source 都能解析最新 episode。

Acceptance Criteria：

- [ ] `config/sources.json` 有 5 到 10 個頻道。
- [ ] 可停用單一頻道。
- [ ] 所有啟用頻道都能成功解析 RSS。

### Issue 9: 建立 Prompt/Model 評測紀錄

Labels：`stage-4`, `prompt`, `model`, `evaluation`

Scope：

- 建立 prompt version。
- 比較 2 到 3 組轉錄/分析模型。
- 記錄品質、速度、成本與推薦設定。

Acceptance Criteria：

- [ ] 每份分析結果可追溯 prompt version。
- [ ] 至少比較 2 組模型設定。
- [ ] 文件中有推薦設定與原因。

### Issue 10: 整合 NotebookLM 精簡稿

Labels：`stage-5`, `notebooklm`

Scope：

- 新增 `--write-notebooklm` 或類似參數。
- 輸出到 `data/notebooklm/`。

Acceptance Criteria：

- [ ] CLI 可選擇輸出 NotebookLM 精簡稿。
- [ ] 檔名能對應 podcast、episode 與日期。
- [ ] 內容保留主要脈絡並移除低資訊量片段。

### Issue 11: 記錄音檔清理手動命令

Labels：`stage-5`, `maintenance`

Scope：

- 規劃手動清理命令，不預設加入每日排程。
- 清理超過 30 天的原始音檔、壓縮音檔與音檔切段。
- 支援 dry-run 與 confirm。

Acceptance Criteria：

- [ ] README 或 roadmap 記錄清理命令。
- [ ] dry-run 可列出將刪除檔案。
- [ ] 實際刪除需明確 confirm。

## 建議優先順序

1. 驗證最新 master 的測試與 smoke check。
2. Issue 1 到 4：穩住逐集分析、狀態、fallback 與 delivery metadata。
3. 新增/調整逐集結構化抽取：題材、公司、產業、宏觀關鍵字、題材語氣。
4. Issue 5 到 6：完成每日 KOL 共識雷達 email。
5. Issue 7.5：完成週一/週四題材熱度與共識週報、本機網站瀏覽。
6. Issue 7：排程與 7 天驗收。
7. Issue 8 到 9：擴頻道與 prompt/model 評測。
8. Issue 10 到 11：NotebookLM 與維護型 nice-to-have。
