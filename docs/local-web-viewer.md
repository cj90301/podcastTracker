# Local Web Viewer

本機網站提供唯讀瀏覽介面，可查看每日摘要、逐集分析、週一／四綜整報告、題材、公司、節目與來源參照。資料來自所選 Analysis Store：預設 SQLite，也支援 Turso。

## 啟動

先安裝依賴：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

啟動網站：

```powershell
.\.venv\Scripts\python.exe -m src.web_app
```

預設網址：

```text
http://127.0.0.1:8000
```

也可以用 Uvicorn：

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.web_app:app --reload
```

## 資料來源

網站依 process environment 的 `DATABASE_BACKEND` 選擇後端：

- `sqlite`（預設）：讀取 `data/podcast_tracker.db`；啟動時初始化本機 schema。
- `turso`：需要 `TURSO_DATABASE_URL` 與 `TURSO_AUTH_TOKEN`；不需要本機 DB 檔案。架構依據見 [ADR 0003](adr/0003-turso-production-analysis-store.md)。

CLI 會載入根目錄 `.env`，網站的直接啟動指令不會。若要讓網站載入 `.env`，可使用以下指令；既有 process environment 仍優先，請確認未殘留測試用的 `DATABASE_BACKEND=sqlite`：

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.web_app:app --host 127.0.0.1 --port 8000 --env-file .env
```

Turso 的連線與 schema 可由 CLI `--check-database` 唯讀檢查，但它不是初始化或資料遷移指令。正式遠端連線需另外驗證；本機 pytest 通過不代表遠端可用。

若要將既有逐集分析 artifacts 回填至所選後端（會寫入資料庫），使用：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --backfill-analyses
```

再產生週一或週四綜整報告：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --generate-synthesis scheduled
```

## 頁面

- `/`：最新綜整、題材／公司摘要與節目入口。
- `/daily-digests`、`/daily-digests/{digest_id}`：每日摘要列表／全文與單集分析連結。
- `/analyses`：單集分析列表。
- `/episodes/{analysis_id}`：分析全文、metadata 與 KOL radar signals。
- `/transcription-history`：分析紀錄所提供的轉錄歷史資訊。
- `/reports`、`/reports/{report_id}`：綜整列表／全文、期間、狀態與來源參照。
- `/companies`、`/companies/{name}`：公司彙總與來源分析。
- `/topics`、`/topics/{name}`：題材彙總、語氣與來源分析。
- `/sources`、`/sources/{name}`：節目列表與各節目的分析／signals。

## 限制

- 第一版只讀，不提供 alias 編輯、刪除、重新產生報告或資料修正功能。
- 公司 alias 修正仍由程式/設定維護；網站只顯示已保存的 aliases 與來源參照。

- 網站沒有登入或編輯介面，預設僅綁定 `127.0.0.1`。Turso 是遠端資料來源，不代表網站已公開部署。
