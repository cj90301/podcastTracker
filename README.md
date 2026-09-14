# Podcast 財經摘要 MVP

本機每天讀取指定 Podcast RSS，找出台灣時間當天發布的新集數，逐集下載音檔、轉錄，並用 OpenAI 對每一集各自產生財經摘要。每日輸出的 UTF-8 `.txt` 與 email 會保留每集獨立摘要，不再把多集內容混成單一綜合分析。只有加上 `--send-email` 才會實際寄信。

主成功標準：每天自動寄出 Podcast 財經摘要 email。正常結果寄給一般收件者；沒有新集數時只寄管理員狀態信，列出已檢查頻道供人工確認。

## 目前試行頻道

- Gooaye 股癌
- 韭菜畢業班
- 定錨產業筆記-科技產業趨勢領航者

設定檔在 `config/sources.json`，之後新增頻道只要加 RSS source。

## 安裝

1. 安裝 Python 3.11 或更新版本。
2. 在此資料夾建立虛擬環境並安裝套件：

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

若本機沒有 `py` launcher，可使用專案內 runtime：

```powershell
.\.python\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

後續指令都使用 `.\.venv\Scripts\python.exe`，避免依賴本機是否有 `py` 或 `python` 全域指令。

3. 複製 `.env.example` 為 `.env`，填入：

- `OPENAI_API_KEY`
- Gmail SMTP 設定可以先不填；只有使用 `--send-email` 時才需要。
- `ADMINISTRATOR_EMAIL` 只在無集數、零成功分析或最終轉錄失敗需改寄管理員時才是必要設定。

4. `requirements.txt` 會安裝 `imageio-ffmpeg`，提供 bundled ffmpeg。Podcast 音檔常超過 OpenAI 單次上傳大小，程式會用 `ffmpeg` 自動切段。

如果你想改用獨立 portable ffmpeg，也可以用腳本把 ffmpeg 放在專案內：

```powershell
.\scripts\Install-PortableFFmpeg.ps1
```

程式會依序尋找：

- `.env` 的 `FFMPEG_PATH`
- `tools\ffmpeg\bin\ffmpeg.exe`
- 系統 PATH 裡的 `ffmpeg`
- `imageio-ffmpeg` bundled ffmpeg

## 試跑

抓今天的新集，產生 UTF-8 txt，不寄信：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py
```

輸出位置：

```text
data\digests\YYYY-MM-DD.txt
```

只檢查 RSS 是否可抓取，並列出目標日期的新集數；不下載音檔、不轉錄、不呼叫 OpenAI、不產生 digest：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --dry-run
```

回看最近 7 天的 RSS 集數，用於第一次測試：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --lookback-days 7 --dry-run
```

只處理指定頻道最新一集，例如 Gooaye 股癌：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --source-name "Gooaye 股癌" --latest-only
```

此模式會輸出：

```text
data\audio\
data\audio_compressed\
data\transcripts\
data\digests\
data\costs\
```

真的要寄 email 時才加：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --send-email
```

每日 email 規則：

- 使用純文字 Markdown，不附檔。
- 開頭包含 5 行以內總覽。
- 成功摘要區依 episode 分段；每一集單獨執行分析 prompt，輸出各自的摘要內容。
- 不對多集摘要再做跨集整合，避免不同集數的觀點、公司或題材被混在一起。
- 內容分為成功摘要、無新集數、失敗需人工確認。
- 使用 `--send-email` 時，沒有新集數會將狀態 email 只寄給 `ADMINISTRATOR_EMAIL`，不寄給一般收件者或 Bcc。
- 只要有最終轉錄失敗（包含成功／失敗混合），整封 Daily Digest 只寄給管理員；成功的 Episode Analysis 仍會保存。
- 若至少一集分析成功且沒有最終轉錄失敗，仍寄給既有一般收件者與 Bcc。部分 RSS、下載或分析錯誤不會單獨改變路由；零成功分析則只寄管理員。
- email 成功後才記錄對應 audience 的成功交付；失敗重試佇列可在寄信前寫入 `data/state.json`。SMTP 失敗不會標成成功，補寄請使用下述明確指令。
- `--dry-run` 只做 RSS 檢查與集數列出；即使加上 `--send-email` 也不會寄信、不會預覽 digest body、不會寫 state。

### 重跑與手動補寄

管理員確認失敗已排除並重建原日期的 Daily Digest 後，可只讀取資料庫中的既有內容補寄，不會重新抓 RSS、轉錄或呼叫 OpenAI：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --date 2026-06-17 --force
.\.venv\Scripts\python.exe .\src\podcast_digest.py --resend-digest 2026-06-17 --send-email
```

補寄主旨會加上 `[補寄]`，並沿用既有一般收件者與 Bcc。若沒有儲存的 Digest、沒有成功分析、仍有轉錄錯誤、或訂閱者已交付／正在交付，命令會拒絕寄送。`--dry-run` 可預覽補寄資訊且不連線 SMTP、不更新交付狀態。無集數通知是管理員終止通知，不提供訂閱者補寄。

## ffmpeg 測試

確認 ffmpeg 是否可用：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-ffmpeg
```

切分已下載的音檔：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --split-audio .\data\audio\gooaye-ep670.mp3
```

壓縮已下載的音檔，預設轉成單聲道、16kHz、48kbps MP3：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --compress-audio .\data\audio\gooaye-ep670.mp3
```

切好的音檔會放在：

```text
data\audio_segments\
```

壓縮後音檔會放在：

```text
data\audio_compressed\
```

可用 `.env` 調整：

```text
AUDIO_BITRATE=48k
AUDIO_SAMPLE_RATE=16000
```

## Windows 排程

用內建腳本註冊工作排程器：

```powershell
.\scripts\Register-PodcastDigestTask.ps1
```

預設會建立兩個互不混用的工作：

- `Podcast Finance Digest Daily Radar`：每天 00:00 執行前一天的 daily radar 並寄信。例如 7/9 00:00 會處理 7/8 00:00 到 7/8 23:59 的資料。
- `Podcast Finance Digest Synthesis Reports`：每週一、四 08:00 產生題材熱度與共識報告並寄信。

只註冊其中一條流程：

```powershell
.\scripts\Register-PodcastDigestTask.ps1 -Mode Daily
.\scripts\Register-PodcastDigestTask.ps1 -Mode Synthesis
```

或手動建立 daily radar：

- 觸發程序：每天 00:00
- 動作：啟動程式
- 程式或指令碼：`.\.venv\Scripts\python.exe`
- 新增引數：`.\src\podcast_digest.py --date yesterday --send-email`
- 起始位置：專案根目錄

手動建立 Monday/Thursday synthesis report：

- 觸發程序：每週一、四 08:00
- 動作：啟動程式
- 程式或指令碼：`.\.venv\Scripts\python.exe`
- 新增引數：`.\src\podcast_digest.py --generate-synthesis scheduled --send-email`
- 起始位置：專案根目錄

建議優先使用腳本註冊排程；腳本會自動以目前專案根目錄組出 Python 路徑、程式路徑與 working directory。

排程驗證 checklist 見：

```text
docs\scheduled-delivery-validation.md
```

## Analysis database backend

SQLite remains the default for local development. To use Turso as the analysis
database, configure:

```dotenv
DATABASE_BACKEND=turso
TURSO_DATABASE_URL=libsql://your-database.turso.io
TURSO_AUTH_TOKEN=your-turso-auth-token
```

Run the read-only connection and schema check before a Turso workflow:

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-database
```

The Web Viewer and the episode, Daily Digest, and Synthesis workflows all use
the selected backend. Turso mode does not require a local
`data/podcast_tracker.db` file.

## 本機網站與測試

以預設 SQLite 啟動唯讀網站：

```powershell
.\.venv\Scripts\python.exe -m src.web_app
```

開啟 [本機網站](http://127.0.0.1:8000)，可瀏覽每日摘要、單集分析、綜整報告、題材、公司、節目與轉錄歷史。網站直接讀取 process environment，不會自行載入 `.env`；Turso 啟動方式見 [網站操作文件](docs/local-web-viewer.md)。

本機 pytest 請明確設定 `DATABASE_BACKEND=sqlite`，避免 CLI 測試載入 `.env` 後選到正式 Turso。完整指令與設定還原方式見 [測試指南](AGENTS.md#testing-guidelines)。2026-09-11 SQLite 測試結果為 137 passed、1 個棄用警告；Turso 操作證據與 7 天交付狀態見 [專案進度](PROJECT_STATUS.md)。

## 成本控制

- 每日與 `--latest-only` 依所選 Analysis Store 中成功的 Episode Analysis 去重，避免重複轉錄；每日流程可重用已存分析。`--force` 可要求重新處理。
- 摘要成本以每集獨立分析為單位；每日 digest 只負責組裝每集摘要與狀態資訊。
- `data/state.json` 的 `processed` 保存交付 metadata，`failed_episodes` 保存跨日期重試紀錄。分析成功與 Email 已交付是不同狀態。
- 音檔、壓縮音檔與切段音檔會先保留；規劃保留 30 天後由手動命令清理。
- Episode Analysis 必須有成功 transcript；`TRANSCRIBE_AUDIO=false` 不會改用 RSS description 產生內容。
- 壓縮音檔預設每 20 分鐘切段後轉錄；若片段仍超過大小上限，會再縮短片段。
- 每個轉錄片段可獨立重試，成功片段不會因後續片段暫時失敗而重跑。
- 轉錄或分析失敗的 episode 會進入持久化 retry queue，即使跨日期也會依退避時間重試；達嘗試上限後改列人工確認。
- 模型可調整：`OPENAI_TRANSCRIBE_MODEL`、`OPENAI_SUMMARY_MODEL`。
- 轉錄行為可調整：`TRANSCRIBE_SEGMENT_SECONDS`、`TRANSCRIBE_MAX_RETRIES`、`TRANSCRIBE_RETRY_BACKOFF_SECONDS`、`OPENAI_TRANSCRIBE_TIMEOUT_SECONDS`。
- Episode retry 可調整：`EPISODE_RETRY_MAX_ATTEMPTS`、`EPISODE_RETRY_BACKOFF_SECONDS`、`EPISODE_RETRY_MAX_BACKOFF_SECONDS`。
- 成本估算會寫入 `data/costs/`，實際帳單仍以 OpenAI usage dashboard 為準。
- 每日 email 顯示預估總成本與每集小計；token、模型、音檔大小等細節保留在 `data/costs/`。
- 可用 `.env` 調整估算單價：

```text
TRANSCRIBE_USD_PER_MINUTE=0.006
SUMMARY_INPUT_USD_PER_1M=0.15
SUMMARY_OUTPUT_USD_PER_1M=0.60
```

也可設定警示門檻；超過門檻時仍照常處理，但 email 總覽會標示成本偏高或集數偏多：

```text
COST_WARNING_USD=1.00
EPISODE_WARNING_COUNT=5
```

## 音檔清理規劃

音檔清理先不自動加入每日排程，需要時再手動執行。規劃命令如下：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --cleanup-audio --older-than-days 30 --dry-run
.\.venv\Scripts\python.exe .\src\podcast_digest.py --cleanup-audio --older-than-days 30 --confirm
```

清理範圍限原始音檔、壓縮音檔與音檔切段；`data/transcripts/`、`data/digests/`、`data/costs/`、`data/state.json` 不應刪除。
# 本地 GPU 轉錄（可選）

預設 `TRANSCRIBE_BACKEND=openai`；#78 已決議本機模型使用完整 decoder `large-v3`，公司名與數字品質優先於速度。顯存不足時改用 `medium`。本機 CUDA 已完成實際 Daily Digest 轉錄，正式切換預設前仍需完成 #82／#84 驗收。
Episode Analysis 與 Daily Digest 仍使用 OpenAI，因此正常分析流程仍需要 `OPENAI_API_KEY`。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-local-transcribe.txt
```

在 `.env` 設定 `TRANSCRIBE_BACKEND=local`、`TRANSCRIBE_LOCAL_DEVICE=auto`，再預先下載／載入模型：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-transcriber
```

診斷列出裝置、CUDA 數量、compute type、批次大小、模型快取狀態及載入時間。
本地診斷不需要 API 呼叫；首次執行會下載約數 GB 模型，請先完成再跑排程。
Windows 使用 pip 的 CUDA 12 cuBLAS/cuDNN 執行庫，不需完整 CUDA Toolkit；需相容的 NVIDIA 驅動。
若使用自行解壓的 DLL，可設定 `TRANSCRIBE_CUDA_DLL_DIR`。模型預設放在 repo 的 `tools/models`。

CUDA 預設 `int8_float16`、batch 8；記憶體不足時先降低 batch，或改 `TRANSCRIBE_LOCAL_BATCH_SIZE=0`
與 `TRANSCRIBE_LOCAL_COMPUTE_TYPE=float16`。CPU 可設 `TRANSCRIBE_LOCAL_DEVICE=cpu`、compute type `int8`。
OpenCC 預設 `s2tw`，`s2twp` 另轉換台灣用語，`off` 保留原文。

20 分鐘切段、逐段重試及工作排程設定維持原樣。本地 backend 不受上傳尺寸限制，
也不使用 `OPENAI_TRANSCRIBE_TIMEOUT_SECONDS`；原生推論沒有此網路 timeout。
`TRANSCRIBE_USD_PER_MINUTE` 只計算 OpenAI 轉錄；本地記錄 0 美元 API 成本，不代表電力／硬體免費。
本地失敗會沿用失敗清單與重試佇列，絕不自動改呼叫付費轉錄 API（#83）。既有成功紀錄與尚待驗收項目見 [專案進度](PROJECT_STATUS.md)。

#78 的樣本、檢查表、原始指標與重跑方式見 [本機模型評測紀錄](docs/verification/issue-78-local-model-evaluation.md)。
