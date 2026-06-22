# PRD: Weekly Synthesis Reports and Local Web Viewer

Issue label: `ready-for-agent`

## Problem Statement

目前每日 digest 已能作為 Podcast 單集分析管線，但多數追蹤節目每週只更新 2 到 3 次，因此每日 digest 的閱讀價值低於「一段期間內市場反覆出現的共同題材與公司」。使用者需要在週一、週四早上看到期間內已產生分析結果的綜整報告，並能在本機網站隨時查詢歷史分析、共同題材、共同公司與來源集數。

這個目標不取代每日 digest。每日 digest 仍是逐集分析與資料收集管線；週一/週四綜整是建立在已產生逐集分析之上的第二層報告。

## Goals

- 每週一與週四早上 08:00 產生綜整報告，時區固定 `Asia/Taipei`。
- 週一報告涵蓋上週四 00:00 到週日 23:59 期間內產生的分析結果。
- 週四報告涵蓋本週一 00:00 到週三 23:59 期間內產生的分析結果。
- 期間判斷以分析結果產生時間為準，不以 podcast episode 發布日為準。
- 綜整報告列出共同題材、共同公司，以及每個項目由哪些節目與集數提到。
- 綜整報告可做輕量觀點整合，但每段結論必須可追溯到來源 episode。
- 建立本機網站，讓使用者可查看綜整報告、逐集分析、公司與題材來源。
- 第一版使用本機資料庫與本機網站；之後保留對外部署路徑。

## Non-Goals

- 不取代每日 digest。
- 不在每日 email 產生階段做跨集二次整合。
- 第一版不做公開網站、登入、雲端資料庫或部署 pipeline。
- 第一版網站不提供編輯功能；公司 alias 先用設定檔人工維護。
- 第一版不要求每日逐集分析額外呼叫模型來抽 topic/company。

## Data Source

資料來源同每日逐集分析完成後產生的內容。第一版應避免為了結構化資料而增加額外模型呼叫。

建議資料流：

1. 每日流程逐集產生分析文字。
2. 程式將 episode metadata、分析全文、artifact paths、summary source、prompt/model metadata 與分析產生時間寫入 SQLite。
3. 週一/週四綜整從 SQLite 讀取指定期間內的 episode analyses。
4. 綜整模型一次處理該期間分析結果，抽出共同題材、共同公司、觀點差異與可追蹤問題。
5. 綜整結果寫回 SQLite，並保留 Markdown/TXT artifact 供人工閱讀與除錯。

Backfill / 回填是從既有 TXT/Markdown/JSON artifacts 重建或補齊 SQLite 的資料。回填不是重新分析，不應呼叫 OpenAI API。回填不得改變既有的 Analysis Created At；若 artifact 缺少時間資訊，才可使用檔案時間推測，並需標記 metadata quality 為 inferred 或等效欄位。

## Database Decision

第一版使用本機 SQLite：

```text
data/podcast_tracker.db
```

保留既有 TXT/Markdown/JSON artifact 作為可讀備份與除錯材料。SQLite 負責網站查詢、報告期間查詢、來源追溯與未來部署遷移。

建議資料表：

- `episodes`: 節目、集數標題、guid、發布時間、原始連結、音檔 URL、source name。
- `episode_analyses`: 分析全文、分析產生時間、summary source、prompt version、model、artifact paths、cost path。
- `synthesis_reports`: 報告類型、報告狀態、期間起訖、產生時間、網站完整版 Markdown、email 精簡版 Markdown、email subject、input analysis IDs、prompt version、model、cost metadata、email delivery metadata。
- `topic_mentions`: canonical topic、顯示名稱、來源 report、來源 episode analysis、evidence snippet。
- `company_mentions`: canonical company、顯示名稱、來源 report、來源 episode analysis、evidence snippet。
- `company_aliases`: canonical company 與 alias，可由設定檔同步。

## Report Rules

- 週一 08:00 報告：上週四 00:00 到週日 23:59。
- 週四 08:00 報告：本週一 00:00 到週三 23:59。
- 時區固定 `Asia/Taipei`。
- 期間篩選以 `episode_analyses.analysis_created_at` 為準。
- 排程綜整報告只納入報告產生當下已完成並已寫入 SQLite 的 episode analyses；仍在處理中的 episode 不等待。
- 若 episode analysis 在排程報告產生後才完成，應進入下一期報告，不回頭修改已寄出的排程報告。
- 手動重跑可產生 ad-hoc synthesis report，但不覆蓋原排程報告，除非使用者明確指定 regenerate。
- 若報告期間沒有任何可綜整的 episode analysis，仍應產生 empty scheduled synthesis report 並寄出精簡 email，作為排程有執行的交付訊號。
- 若資料庫查詢成功但模型綜整失敗，應寫入 failed scheduled synthesis report 並寄出 failure notice email。failed report 應記錄期間、原本要處理的 episode analysis 數量與錯誤摘要，但不得寫入 `topic_mentions` 或 `company_mentions`。
- 共同題材與共同公司至少需被 2 集不同 episode 提到才列入主要區塊。
- 2 個 episode 的門檻應在 normalization/grouping 後計算；例如 `台積電`、`TSMC`、`2330` 合併後可形成同一個共同公司。
- 同一節目不同 episode 重複提到也算共同，但報告需標示 `episode_count` 與 `source_count`。
- 共同題材與共同公司的排序優先看 `source_count`，再看 `episode_count`，同分時才由模型依市場重要性、討論強度與具體性排序。
- 只被 1 集提到但重要的項目可放入「單集但值得追蹤」區。
- 每個題材或公司都必須列出來源節目、集數、分析日期與原始 episode link。

## Synthesis Behavior

第一版先用一次模型處理整個期間的分析結果。若輸入超過 token 限制，設計上保留分批：

1. batch synthesis：分批整理題材、公司與來源。
2. final synthesis：合併 batch 結果並產生最終報告。

綜整報告可以比較不同節目的觀點差異，但不得產生無來源的總結看法。每個主要段落都應可追溯到來源 episode。

## Email vs Website

週一/週四綜整應寄 email，網站保存完整版本。

Email 是 5 分鐘讀完的精簡版：

- 本期時間範圍。
- 共同題材 Top 5。
- 共同公司 Top 10。
- 每項列 2 到 3 個代表來源。
- 可追蹤問題 3 到 5 條。
- 附本機網站連結；未來對外部署時改成公開 URL。

網站是完整可追溯版：

- 最新一份週一/週四綜整報告。
- 歷史綜整報告列表。
- 所有共同題材與共同公司。
- 每個項目的全部來源 episode。
- 單集分析全文。
- 依公司搜尋、依題材搜尋、依節目篩選。
- prompt version、model 與成本 metadata。
- metadata 應可查看但不放在主閱讀區；第一版可用折疊區塊呈現。
- 未標準化公司候選清單，方便之後手動補進 `config/company_aliases.json`。

## Company and Topic Normalization

公司需要標準化。第一版使用 alias table，不做複雜 NLP。

設定檔：

```text
config/company_aliases.json
```

範例：

```json
[
  {
    "canonical_name": "台積電",
    "aliases": ["TSMC", "台灣積體電路", "2330", "台積"]
  },
  {
    "canonical_name": "輝達",
    "aliases": ["NVIDIA", "NVDA", "Nvidia"]
  }
]
```

題材也需要標準化，但晚於公司。第一版先讓週一/週四綜整 prompt 合併相近題材，之後再建立 topic alias 或 topic taxonomy。

## Local Website

第一版使用 Python FastAPI + Jinja/HTMX + SQLite。

建議啟動方式：

```powershell
.\.venv\Scripts\python.exe -m src.web_app
```

第一版頁面：

- `/`: 最新綜整報告。
- `/reports`: 歷史綜整報告列表。
- `/reports/{report_id}`: 綜整報告完整內容與來源。
- `/episodes`: 逐集分析列表。
- `/episodes/{episode_id}`: 單集分析全文與 metadata。
- `/companies`: 公司列表與提及次數。
- `/companies/{company}`: 公司被哪些報告與 episode 提到。
- `/topics`: 題材列表與提及次數。
- `/topics/{topic}`: 題材被哪些報告與 episode 提到。

第一版網站只讀。alias 修正先透過 `config/company_aliases.json`，第二版再考慮管理頁。第一版可顯示未標準化公司候選，但不提供網站內編輯。

單集分析頁應提供 summary source、analysis created at、prompt version、model 與 cost path。綜整報告頁應提供 report status、period、generated at、prompt version、model、input analysis count、estimated cost 與 email delivery status。

## Report and Email Status

Report generation status and email delivery status are separate.

Report status:

- `completed`: The synthesis report was generated successfully.
- `empty`: The scheduled report ran, but no episode analyses were available for the period.
- `failed`: The scheduled report ran, but synthesis failed.

Email delivery metadata:

- `email_subject`
- `email_markdown`
- `email_delivery_status`
- `emailed_at`
- `email_error`

A completed or empty report can still have failed email delivery. A failed report can still send a failure notice email.

## Implementation Order

1. 新增 SQLite schema，讓每日逐集分析完成後寫入 `episodes` 與 `episode_analyses`。
2. 新增 backfill/import 指令，把既有 `data/digests/` 與成本 artifact 匯入資料庫。
3. 新增週一/週四 report period 計算邏輯。
4. 新增 synthesis 指令，從資料庫讀取區間內分析結果並產生綜整報告。
5. 寫入 `synthesis_reports`、`topic_mentions`、`company_mentions`。
6. 新增本機網站，先讀報告與單集分析。
7. 新增週一/週四 email 精簡版。

## Acceptance Criteria

- [ ] 每日逐集分析完成後，資料會寫入 SQLite，且保留原本 TXT/JSON artifact。
- [ ] 可用指令匯入既有分析結果到 SQLite。
- [ ] 週一報告期間固定為上週四 00:00 到週日 23:59。
- [ ] 週四報告期間固定為本週一 00:00 到週三 23:59。
- [ ] 報告期間以分析產生時間為準。
- [ ] 共同題材與共同公司至少需有 2 個 episode 來源。
- [ ] 每個共同題材與公司都列出來源節目、集數、分析日期與 episode link。
- [ ] 綜整報告寫入 SQLite 並輸出可讀 Markdown/TXT。
- [ ] 週一/週四 email 提供精簡版，網站提供完整可追溯版。
- [ ] 沒有可綜整資料時仍產生 empty scheduled synthesis report，並可在網站歷史列表查到。
- [ ] 綜整失敗時仍寫入 failed scheduled synthesis report，寄出 failure notice email，且不產生 topic/company mentions。
- [ ] 本機網站可查看最新報告、歷史報告、逐集分析、公司與題材頁。
- [ ] 第一版不需要公開部署或登入。

## Testing Decisions

- 測試週一/週四期間計算，包含跨週與時區。
- 測試 SQLite schema migration 或初始化可重複執行。
- 測試每日分析寫入資料庫時不破壞現有 TXT/JSON 輸出。
- 測試 backfill/import 可處理既有 artifact 缺少 metadata 的情況。
- 測試共同題材與共同公司門檻：1 集不進主要區塊，2 集以上進主要區塊。
- 測試 company alias normalization，例如 `TSMC`、`2330`、`台積電` 合併。
- 測試本機網站主要頁面可讀取 SQLite 並顯示空狀態。
- 測試 email 精簡版與網站完整版使用同一份 `synthesis_reports` 來源。
