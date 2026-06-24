# Local Web Viewer

第一版本機網站是唯讀 SQLite viewer，用來查看逐集分析、週一/週四綜整報告、共同公司、共同題材與來源參照。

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

網站讀取：

```text
data/podcast_tracker.db
```

如果資料庫尚未建立，可以先回填既有逐集分析：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --backfill-analyses
```

再產生週一或週四綜整報告：

```powershell
.\.venv\Scripts\python.exe .\src\podcast_digest.py --generate-synthesis scheduled
```

## 頁面

- `/`：最新綜整報告。
- `/reports`：歷史綜整報告列表。
- `/reports/{report_id}`：綜整報告全文、狀態、期間、metadata、共同公司與共同題材。
- `/episodes/{analysis_id}`：逐集分析全文與 metadata。
- `/companies`：共同公司列表。
- `/companies/{name}`：公司來源參照與支撐集數。
- `/topics`：共同題材列表。
- `/topics/{name}`：題材來源參照與支撐集數。

## 限制

- 第一版只讀，不提供 alias 編輯、刪除、重新產生報告或資料修正功能。
- 公司 alias 修正仍由程式/設定維護；網站只顯示已保存的 aliases 與來源參照。
