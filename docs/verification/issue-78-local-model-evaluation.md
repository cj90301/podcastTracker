# Issue #78 本機轉錄模型評測

評測日期：2026-09-11。

## 最終決議

2026-09-12 決議將 `large-v3` 設為 `TRANSCRIBE_LOCAL_MODEL`。它與 Breeze-ASR-25
並列最高公司名稱得分，且是唯一數字項目全數正確的候選模型。當降低 GPU
顯存需求比公司名稱準確度更重要時，以 `medium` 作為替代方案。

本次檢查表依據公開節目標題、先前完整流程產生的逐字稿，以及三個候選模型
輸出的交叉比對整理而成。音檔、逐字稿與結果 JSON 保留在已被 Git 忽略的
`data/evaluations/issue-78/`，不得提交至版本庫。

## 評測條件

- GPU：NVIDIA GeForce RTX 3060 Ti，8 GB。
- 執行環境：faster-whisper 1.2.1、CTranslate2 4.8.2。
- 裝置與運算類型：`cuda`、`int8_float16`。
- 解碼設定：batch 8、beam 5、`language="zh"`、啟用 VAD、不使用 initial prompt。
- 輸入格式：沿用正式流程的 16 kHz、單聲道、48 kbps 壓縮 MP3；每個模型使用
  相同的五分鐘片段。
- 輸出正規化：OpenCC `s2tw`。
- GPU 顯存：推論期間由 `nvidia-smi` 取樣到的裝置總用量最大值。
- 載入時間：模型已快取後的載入時間，不包含首次下載。

## 評測樣本

| ID | 節目 | 集數／主題 | 時間範圍 |
| --- | --- | --- | ---: |
| `statementdog-562-nand` | 財報狗 | 562. NAND Flash 產業 | 00:00-05:00 |
| `jawaguys-1178-optics-memory` | 兆華與股惑仔 | EP1178 大立光、記憶體、CCL | 17:30-22:30 |
| `jenny-20260910-aapl` | 美股投資學-財女珍妮 | 2026/09/10 AAPL | 08:00-13:00 |
| `wilsonrice-96-hybrid-bonding` | 股海飯桶WilsonRice | EP96 Hybrid bonding | 15:00-20:00 |

公司名稱檢查表：

- 財報狗：長鑫存儲、蘋果、ASML、三星、SK 海力士、美光。
- 兆華：大立光、聯發科、蘋果、先進光、玉晶光。
- 財女珍妮：Meta、Alphabet／Google、Fortum、DeepMind、Microsoft、Micron、AMD、Intel、OpenAI。
- WilsonRice：頎邦、南茂。

數字檢查表：

- 財報狗：2028／2029／2030、2022–2023、DDR4、DDR5、LPDDR6、16 奈米、落後三代。
- 兆華：9 月 10 日、2000 多元、9／10 月營收、8／9／10 三個月、關 5 天、2 分鐘分盤。
- 財女珍妮：下跌 2.3%、130 億歐元、151 億美元、三座資料中心、22 年協議、上漲 2.8%、上漲約 3%。
- WilsonRice：100 台、20 台或 10 台、四到六個季度。

## 評測結果

| 模型 | 公司名稱 | 數字 | 載入秒數 | 快取 GiB | 平均即時倍速 | GPU 顯存峰值 MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `large-v3` | 16/22 | 23/23 | 6.032 | 2.879 | 18.434x | 6708 |
| `medium` | 14/22 | 23/23 | 3.281 | 1.425 | 27.979x | 4305 |
| `SoybeanMilk/faster-whisper-Breeze-ASR-25` | 16/22 | 22/23 | 6.094 | 2.880 | 19.557x | 6673 |

| 模型 | 樣本 | 公司名稱 | 數字 | 每千漢字 OpenCC 變更數 | 即時倍速 | GPU 顯存峰值 MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `large-v3` | 財報狗 | 4/6 | 7/7 | 296.443 | 18.426x | 6708 |
| `large-v3` | 兆華 | 4/5 | 6/6 | 200.000 | 16.962x | 5940 |
| `large-v3` | 財女珍妮 | 8/9 | 7/7 | 328.050 | 18.916x | 5844 |
| `large-v3` | WilsonRice | 0/2 | 3/3 | 261.461 | 19.433x | 6168 |
| `medium` | 財報狗 | 3/6 | 7/7 | 0.000 | 27.467x | 4305 |
| `medium` | 兆華 | 4/5 | 6/6 | 0.620 | 26.228x | 4017 |
| `medium` | 財女珍妮 | 7/9 | 7/7 | 38.934 | 28.358x | 3857 |
| `medium` | WilsonRice | 0/2 | 3/3 | 2.171 | 29.863x | 3953 |
| `Breeze-ASR-25` | 財報狗 | 4/6 | 7/7 | 0.672 | 19.592x | 6673 |
| `Breeze-ASR-25` | 兆華 | 3/5 | 6/6 | 1.249 | 17.893x | 6257 |
| `Breeze-ASR-25` | 財女珍妮 | 8/9 | 6/7 | 2.764 | 19.336x | 5777 |
| `Breeze-ASR-25` | WilsonRice | 1/2 | 3/3 | 2.195 | 21.406x | 6096 |

## 錯誤分析

- 三個模型都未正確辨識長鑫存儲、ASML、頎邦與 Fortum。
- `large-v3` 未正確辨識先進光與南茂，但保留了檢查表中的所有數字。
- `medium` 比 `large-v3` 多漏掉兩個公司名稱，其中包含美光；但 GPU 顯存峰值
  少約 2.5 GB，推論速度快約 52%。
- Breeze-ASR-25 的公司名稱總分與 `large-v3` 相同，但未正確辨識玉晶光，並將
  預期約 3% 的漲幅轉為 3.5%。它也在產業樣本中將 NAND Flash 辨識為 Netflix；
  這是公司名稱檢查表未涵蓋，但會實質影響後續分析的領域詞彙錯誤。
- `large-v3` 原始輸出包含較多簡體中文，但在進入後續分析前會由 OpenCC 完成
  正規化。此差異增加轉換量，但不影響最終繁體中文需求。

## RTX 3090 完整流程驗證

2026-10-23 使用 RTX 3090（24 GB）處理台北時間 2026-10-22 發布的 6 集節目。
執行紀錄確認使用本機 `large-v3`、`cuda`、`float16`、batch 16。該次使用 beam 5、
啟用 VAD，外層音檔切段上限為 1200 秒。

6 集均完成轉錄與分析，沒有轉錄重試或顯存不足。逐集分析及每日摘要均寫入資料庫，
摘要也成功寄給一般收件者。從執行開始到寄送完成約 11 分鐘，包含下載、轉錄、
分析 API 呼叫和寄信。快取模型載入時間為 18.25 秒。

此次使用完整集數驗證日常流程。上面的 RTX 3060 Ti 評測使用固定的五分鐘片段；
兩次測試的耗時無法直接比較。本次未量測 RTX 3090 的顯存峰值或逐字稿準確率。
RTX 3090 參數為本機選用設定，預設仍沿用 RTX 3060 Ti 的 `int8_float16` 與 batch 8。

## RTX 3060 Ti 評測重跑方式

版本庫內的 manifest 使用 2026-09-07 至 2026-09-10 操作紀錄中已被 Git 忽略的
本機音檔：

```powershell
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model large-v3
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model medium
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model SoybeanMilk/faster-whisper-Breeze-ASR-25
```

日後抽查或調整可接受拼法時，可直接依既有逐字稿重新計分，不需再次執行 GPU
推論：

```powershell
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --rescore-only
```
