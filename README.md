# 財經Podcast追蹤器

追蹤財經 Podcast 的 RSS，自動下載並轉錄新集數，用 OpenAI 產生逐集分析，擷取公司、題材、產業和觀點。每日摘要會整理當天的共識與分歧、逐集分析和執行狀態。可選擇用 Email 交付，或由本機網站回查原始集數。

## 快速開始

以下指令在 Windows PowerShell 執行，工作目錄為專案根目錄。需要 Python 3.11 以上。

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

如果已經有 `.env`，保留既有設定，對照範本補齊即可。執行實際分析前，在 `.env` 填入 `OPENAI_API_KEY`。節目清單與時區在 `config/sources.json`，預設使用台北時間。先確認 ffmpeg 並試抓 RSS：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-ffmpeg
.\.venv\Scripts\python.exe .\src\podcast_digest.py --lookback-days 7 --dry-run
```

每日流程的 `--dry-run` 會抓 RSS、列出符合條件的集數並寫執行日誌。它不下載音檔、不產生摘要或郵件預覽，也不寫入分析資料庫或交付狀態。

### 選擇轉錄方式

預設使用本機 `faster-whisper` 的 `large-v3` 模型。即使使用本機轉錄，逐集分析與每日雷達仍會呼叫 OpenAI。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-local-transcribe.txt
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-transcriber
```

初次診斷會下載並載入模型，請在啟用排程前完成。裝置預設為 auto，有可用的 CUDA 時使用 GPU，否則使用 CPU。顯存不足時可在 `.env` 降低 `TRANSCRIBE_LOCAL_BATCH_SIZE`，或把 `TRANSCRIBE_LOCAL_MODEL` 改為 medium。想改用付費雲端轉錄時，明確設定 `TRANSCRIBE_BACKEND=openai`。本機轉錄失敗後會依重試設定處理。模型選擇與 CUDA 設定可參考[本機轉錄決策](docs/adr/0003-local-gpu-transcription.md)。

CUDA 預設沿用 RTX 3060 Ti（8 GB）的驗證設定：`large-v3`、`int8_float16`、batch 8。
RTX 3090（24 GB）可在本機 `.env` 選用以下已驗證設定：

```dotenv
TRANSCRIBE_BACKEND=local
TRANSCRIBE_LOCAL_MODEL=large-v3
TRANSCRIBE_LOCAL_DEVICE=cuda
TRANSCRIBE_LOCAL_COMPUTE_TYPE=float16
TRANSCRIBE_LOCAL_BATCH_SIZE=16
```

調整後可用 `--check-transcriber` 確認實際載入的設定。兩張顯卡的驗證條件與結果見[本機轉錄評測紀錄](docs/verification/issue-78-local-model-evaluation.md)。

### 跑一次分析

```powershell
# 先測試指定節目的最新一集
.\.venv\Scripts\python.exe .\src\podcast_digest.py --source-name "Gooaye 股癌" --latest-only

# 產生前一天的每日摘要
.\.venv\Scripts\python.exe .\src\podcast_digest.py --date yesterday
```

日期也可指定為 `YYYY-MM-DD`。每日摘要輸出到 `data/digests/`，成本估算在 `data/costs/`，執行日誌在 `data/logs/`。轉錄成功後才會產生逐集分析。程式會依資料庫中的成功分析去重，並在 `data/state.json` 保存失敗重試與交付紀錄。

## 啟用每日 Email

在 `.env` 設定 SMTP 與 `ADMINISTRATOR_EMAIL`，在 `config/sources.json` 設定 `email.recipient` 和選填的 `email.bcc`。測試寄送前請用獨立開發環境，確認所選資料庫與一般收件者、Bcc、管理員地址皆為測試設定。若日期已有摘要且無待處理集數，指令可能略過寄送，請以實際收件確認。

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --date yesterday --send-email
```

| 每日結果 | 寄給誰 |
| --- | --- |
| 至少一集分析成功，且沒有最終轉錄失敗 | 一般收件者與 Bcc |
| 無新集數、零成功分析，或有最終轉錄失敗 | 僅管理員 |

有成功分析時，部分 RSS、下載或分析錯誤會列入摘要。SMTP 成功後才會記錄對應收件群組的成功交付。

如果訂閱者尚未收到當天摘要，先確認已儲存的摘要有成功分析，且其錯誤紀錄已無未解決的轉錄失敗，再預覽補寄資訊或補寄。每日排程於 03:00 執行，補寄是手動指令：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --resend-digest YYYY-MM-DD --dry-run
.\.venv\Scripts\python.exe .\src\podcast_digest.py --resend-digest YYYY-MM-DD --send-email
```

將 `YYYY-MM-DD` 換成摘要日期。預覽顯示日期、主旨與收件群組，可能初始化所選資料庫。補寄使用已儲存的摘要，主旨加上 `[補寄]`。SMTP 部分拒收時須人工確認實際收到信的名單。

## Windows 每日排程

手動確認寄送正常後，註冊工作排程：

```powershell
.\scripts\Register-PodcastDigestTask.ps1
```

預設每天 03:00 處理前一天的集數並寄送結果。若 03:00 工作已註冊且停用，可直接在 Windows 工作排程器啟用。依[每日交付驗收指南](docs/scheduled-delivery-validation.md)檢查執行日誌和連續七天的收信紀錄。舊版 `Podcast Finance Digest Synthesis Reports` 工作應維持停用。

## 分析資料庫與本機網站

預設以 SQLite 開發，資料庫位於 `data/podcast_tracker.db`。使用已建好 schema 的 Turso 環境時，在 `.env` 設定 `DATABASE_BACKEND=turso`、`TURSO_DATABASE_URL` 與 `TURSO_AUTH_TOKEN`，再檢查連線與必要資料表：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --check-database
```

將 API 金鑰、SMTP 密碼和 Turso 憑證保存在本機 `.env`。

啟動唯讀網站：

```powershell
.\.venv\Scripts\python.exe -m src.web_app
```

開啟 [127.0.0.1:8000](http://127.0.0.1:8000)，可查看每日摘要、單集分析、題材、公司、節目與轉錄歷史。網站直接啟動時會讀取目前程序的環境變數，預設使用 SQLite；若要載入 `.env` 或改用 Turso，請參考[本機網站操作指南](docs/local-web-viewer.md)。

## 開發與專案狀態

本機測試使用 SQLite，指令與環境設定見[測試指南](AGENTS.md#testing-guidelines)。已完成項目、排程驗收與後續工作見[專案進度](PROJECT_STATUS.md)和[路線圖](ROADMAP.md)。
