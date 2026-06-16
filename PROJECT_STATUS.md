# Project Status

更新日期：2026-06-16

## 目前階段

目前專案處於 **Stage 1: 驗證最小可行性** 後段，已完成單集端到端驗證，並已開始把臨時手動流程整合回主程式。

### Stage 1 狀態

- 已完成：使用 RSS 取得 Gooaye 股癌最新節目資訊。
- 已完成：下載最新一集音檔。
- 已完成：安裝 portable ffmpeg。
- 已完成：將音檔壓縮成 mono / 16kHz / 48kbps MP3。
- 已完成：將壓縮後音檔送 OpenAI 轉錄。
- 已完成：將轉錄稿送分析模型產生中文分析。
- 已完成：輸出 UTF-8 TXT 分析結果。
- 已實作，待驗證：可用 `--source-name` 搭配 `--latest-only` 處理指定頻道最新一集。
- 已實作，待驗證：可輸出單集原始音檔、壓縮音檔、轉錄稿、分析稿與成本 JSON。
- 已實作，待驗證：每日批次流程會輸出成本 JSON。

### Stage 2 狀態

- 已開始：分析 prompt 已調整為更保守的市場筆記格式。
- 已開始：prompt 已加入忽略廣告、贊助商、工商與折扣碼的規則。
- 已開始：與投資無關內容會被分類至「其他」。
- 待執行：尚未擴充到 5 到 10 個頻道。
- 待執行：尚未比較不同轉錄與分析模型的品質/成本。
- 待執行：尚未建立 prompt 版本紀錄。

### Stage 3 狀態

- 已存在：Windows 排程註冊腳本 `scripts/Register-PodcastDigestTask.ps1`。
- 已存在：寄信功能與 Gmail SMTP 設定欄位。
- 待驗證：尚未確認排程可在本機每天穩定執行。
- 待驗證：尚未確認 email 實際寄送成功。
- 待補強：尚未建立完整執行 log。

### 額外項目狀態

- 已完成一次手動驗證：Gooaye EP670 已產生 NotebookLM 精簡稿。
- 待整合：NotebookLM 精簡稿尚未納入正式 CLI 參數或每日流程。

## 目前已驗證產物

- `data/audio/gooaye-ep670.mp3`: 原始音檔，約 49.84 MB。
- `data/audio_compressed/gooaye-ep670-mono-48k.mp3`: 壓縮音檔，約 17.89 MB。
- `data/transcripts/gooaye-ep670-transcript.txt`: OpenAI 轉錄稿。
- `data/digests/gooaye-ep670-analysis.txt`: 中文分析結果。
- `data/notebooklm/gooaye-ep670-clean-transcript.txt`: NotebookLM 精簡稿。

## 已具備功能

- 讀取 Podcast RSS。
- 解析 episode 標題、發布時間、連結、音檔 URL。
- 下載 Podcast 音檔。
- 尋找 ffmpeg，支援 `.env`、專案內 portable ffmpeg、系統 PATH、`imageio-ffmpeg`。
- 壓縮音檔。
- 大音檔切段。
- 使用 OpenAI 進行音訊轉錄。
- 使用 OpenAI 產生繁體中文財經摘要。
- 輸出 UTF-8 TXT。
- 指定單一 RSS source 並處理最新一集。
- 輸出成本估算報告到 `data/costs/`。
- 記錄已處理 episode，避免重複處理。
- 可選擇寄送 email。
- 可用 Windows Scheduled Task 自動執行。

## 建議 Issue 開立方式

建議以「一個 issue 對應一個可驗收成果」來拆，不要把整個 stage 開成單一巨大 issue。每個 issue 建議包含：

- Title：動詞開頭，描述要完成的具體成果。
- Labels：`stage-1`、`stage-2`、`stage-3`、`automation`、`prompt`、`cost`、`docs` 等。
- Problem：目前缺口。
- Scope：這張 issue 要做什麼。
- Acceptance Criteria：完成判斷標準。
- Notes：相關檔案、測試方式、風險。

範例：

```markdown
## Problem

目前...

## Scope

- ...

## Acceptance Criteria

- [ ] ...
- [ ] ...

## Notes

- Related files: `src/podcast_digest.py`
```

## 建議開立 Issues

### Issue 1: 將手動 Gooaye 單集流程整合回 CLI

Labels：`stage-1`, `cli`, `mvp`

Problem：Gooaye EP670 已用手動 PowerShell/curl 驗證成功，但正式 CLI 尚未提供「只處理指定頻道最新一集」的穩定流程。

Scope：

- 新增 CLI 參數，例如 `--source-name`、`--latest-only`。
- 可指定只抓 Gooaye 股癌最新一集。
- 走正式 Python 流程完成下載、壓縮、轉錄、分析與輸出。

Acceptance Criteria：

- [ ] 可用一行指令處理 Gooaye 股癌最新一集。
- [ ] 不需要手動寫 PowerShell/curl。
- [ ] 輸出 transcript、analysis、compressed audio。
- [ ] 失敗時有清楚錯誤訊息。

### Issue 2: 自動估算單集處理成本

Labels：`stage-1`, `cost`

Problem：目前已知道音檔大小與輸出檔大小，但尚未自動計算轉錄與分析成本。

Scope：

- 記錄原始音檔大小、壓縮後大小、音檔長度、轉錄模型、分析模型。
- 解析 OpenAI response usage，記錄 prompt/completion token。
- 產生每集成本估算。

Acceptance Criteria：

- [ ] 每次處理 episode 後輸出成本摘要。
- [ ] 成本紀錄寫入 JSON 或 TXT。
- [ ] 至少包含 transcription cost 與 summary cost。

### Issue 3: 將 NotebookLM 精簡稿納入正式流程

Labels：`stage-1`, `notebooklm`

Problem：NotebookLM 精簡稿已手動產生一次，但尚未整合為正式功能。

Scope：

- 新增 `--write-notebooklm` 或類似參數。
- 將轉錄稿整理成精簡文字稿。
- 輸出到 `data/notebooklm/`。

Acceptance Criteria：

- [ ] CLI 可選擇輸出 NotebookLM 精簡稿。
- [ ] 檔名能對應 podcast、episode 與日期。
- [ ] 內容移除廣告、口頭禪、重複語句與低資訊量片段。

### Issue 4: 擴充 RSS 頻道設定到 5 到 10 個

Labels：`stage-2`, `config`

Problem：目前設定檔只有 3 個 RSS source，尚未達 Stage 2 目標。

Scope：

- 新增 2 到 7 個目標頻道。
- 為每個 source 增加可選欄位，例如 `enabled`、`category`、`priority`。
- 驗證每個 RSS source 都能解析最新 episode。

Acceptance Criteria：

- [ ] `config/sources.json` 有 5 到 10 個頻道。
- [ ] 可停用單一頻道。
- [ ] 所有啟用頻道都能成功解析 RSS。

### Issue 5: 建立 prompt 版本與評測紀錄

Labels：`stage-2`, `prompt`, `evaluation`

Problem：prompt 已開始優化，但目前沒有版本紀錄，也不容易比較不同 prompt 的輸出品質。

Scope：

- 將 prompt 從程式內抽出，或至少集中管理。
- 建立 prompt version，例如 `finance-v1`、`finance-v2`。
- 用同一集節目比較不同 prompt 的輸出。

Acceptance Criteria：

- [ ] 可以知道每份分析結果使用哪個 prompt version。
- [ ] 至少保留 2 個 prompt 版本比較。
- [ ] 有簡單評估表，記錄準確性、可讀性、成本與保守程度。

### Issue 6: 比較轉錄與分析模型的 CP 值

Labels：`stage-2`, `model`, `cost`

Problem：目前預設使用 `whisper-1` 與 `gpt-4o-mini`，尚未比較其他組合。

Scope：

- 選 2 到 3 組轉錄/分析模型組合。
- 用相同音檔測試輸出品質與成本。
- 記錄建議預設組合。

Acceptance Criteria：

- [ ] 至少比較 2 組模型設定。
- [ ] 記錄成本、速度與輸出品質。
- [ ] 文件中有推薦設定與原因。

### Issue 7: 強化錯誤處理與執行 log

Labels：`stage-2`, `stage-3`, `logging`

Problem：目前單集失敗會盡量不中斷整批流程，但排查資訊仍不足。

Scope：

- 建立 `data/logs/`。
- 記錄 RSS 抓取、下載、壓縮、轉錄、分析、寄信各步驟。
- 將錯誤摘要寫入 digest 或 log。

Acceptance Criteria：

- [ ] 每次執行都有 log file。
- [ ] 錯誤包含 source、episode、階段、錯誤訊息。
- [ ] 單一 episode 失敗不影響其他 episode。

### Issue 8: 驗證 Windows 排程自動執行

Labels：`stage-3`, `automation`, `windows`

Problem：排程腳本存在，但尚未驗證每日自動執行是否成功。

Scope：

- 使用 `scripts/Register-PodcastDigestTask.ps1` 註冊排程。
- 測試指定時間自動執行。
- 確認工作目錄、Python path、`.env` 讀取正常。

Acceptance Criteria：

- [ ] Windows Task Scheduler 中成功建立任務。
- [ ] 任務能自動產生 digest。
- [ ] 任務失敗時可從 log 查原因。

### Issue 9: 驗證 email 寄送流程

Labels：`stage-3`, `email`

Problem：寄信功能已存在，但尚未確認 Gmail SMTP 設定與寄送結果。

Scope：

- 補齊 `.env` SMTP 設定。
- 使用 `--send-email` 測試寄送。
- 確認收件內容格式可讀。

Acceptance Criteria：

- [ ] 成功寄出 digest email。
- [ ] 收件者收到 UTF-8 中文內容。
- [ ] 缺少 SMTP 設定時有清楚錯誤訊息。

### Issue 10: 文件整理與第一次使用流程

Labels：`docs`

Problem：README 已有基礎說明，但目前新增了 roadmap、狀態、手動驗證產物與 prompt 規則，需要整理成清楚的第一次使用流程。

Scope：

- 更新 README。
- 說明 `.env`、ffmpeg、OpenAI key、Gmail SMTP。
- 補上常用指令與輸出檔案位置。

Acceptance Criteria：

- [ ] 新使用者可以照 README 完成 Stage 1 試跑。
- [ ] 文件說明如何處理單一最新 episode。
- [ ] 文件說明各資料夾用途。

## 建議優先順序

1. Issue 1：先把手動成功流程整合回 CLI。
2. Issue 2：補成本估算，完成 Stage 1 驗收。
3. Issue 3：把 NotebookLM 精簡稿納入正式流程。
4. Issue 7：補 log 與錯誤處理，讓後續擴頻道比較穩。
5. Issue 4 到 6：進入 Stage 2，擴頻道並比較 prompt/model。
6. Issue 8 到 9：最後做排程與 email 自動化。
