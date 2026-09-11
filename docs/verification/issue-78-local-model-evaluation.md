# Issue #78 Local Transcription Model Evaluation

Evaluation date: 2026-09-11.

## Decision

Use `large-v3` as `TRANSCRIBE_LOCAL_MODEL`. It tied Breeze-ASR-25 for the highest
company-name score and was the only candidate with a perfect number score. Use `medium` as
the documented second choice when lower GPU memory is more important than company-name
accuracy.

This recommendation uses a checklist assembled from public episode titles, prior full-run
transcripts and agreement across the three candidate outputs. Before closing #78, the
operator should listen to the four generated five-minute clips and confirm that every
checklist item is actually spoken. Audio, transcripts and result JSON remain under ignored
`data/evaluations/issue-78/`; they must not be committed.

## Conditions

- GPU: NVIDIA GeForce RTX 3060 Ti, 8 GB.
- Runtime: faster-whisper 1.2.1, CTranslate2 4.8.2.
- Device and compute type: `cuda`, `int8_float16`.
- Decoder: batch 8, beam 5, `language="zh"`, VAD enabled, no initial prompt.
- Input: the pipeline's 16 kHz mono 48 kbps compressed MP3, clipped to the same five-minute
  window for every model.
- Output normalization: OpenCC `s2tw`.
- GPU memory: maximum total device usage sampled from `nvidia-smi` during inference.
- Load time: cached model load, excluding the first download.

## Samples

| ID | Source | Episode | Window |
| --- | --- | --- | ---: |
| `statementdog-562-nand` | 財報狗 | 562. NAND Flash 產業 | 00:00-05:00 |
| `jawaguys-1178-optics-memory` | 兆華與股惑仔 | EP1178 大立光、記憶體、CCL | 17:30-22:30 |
| `jenny-20260910-aapl` | 美股投資學-財女珍妮 | 2026/09/10 AAPL | 08:00-13:00 |
| `wilsonrice-96-hybrid-bonding` | 股海飯桶WilsonRice | EP96 Hybrid bonding | 15:00-20:00 |

Company checklists:

- 財報狗：長鑫存儲、蘋果、ASML、三星、SK 海力士、美光。
- 兆華：大立光、聯發科、蘋果、先進光、玉晶光。
- 財女珍妮：Meta、Alphabet／Google、Fortum、DeepMind、Microsoft、Micron、AMD、Intel、OpenAI。
- WilsonRice：頎邦、南茂。

Number checklists:

- 財報狗：2028／2029／2030、2022–2023、DDR4、DDR5、LPDDR6、16 奈米、落後三代。
- 兆華：9 月 10 日、2000 多元、9／10 月營收、8／9／10 三個月、關 5 天、2 分鐘分盤。
- 財女珍妮：下跌 2.3%、130 億歐元、151 億美元、三座資料中心、22 年協議、上漲 2.8%、上漲約 3%。
- WilsonRice：100 台、20 台或 10 台、四到六個季度。

## Results

| Model | Companies | Numbers | Load s | Cache GiB | Mean realtime | Peak GPU MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `large-v3` | 16/22 | 23/23 | 6.032 | 2.879 | 18.434x | 6708 |
| `medium` | 14/22 | 23/23 | 3.281 | 1.425 | 27.979x | 4305 |
| `SoybeanMilk/faster-whisper-Breeze-ASR-25` | 16/22 | 22/23 | 6.094 | 2.880 | 19.557x | 6673 |

| Model | Sample | Companies | Numbers | OpenCC changes / 1k Han | Realtime | Peak GPU MiB |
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

## Error Review

- All three models missed 長鑫存儲, ASML, 頎邦 and Fortum.
- `large-v3` missed 先進光 and 南茂 but retained every checklist number.
- `medium` missed two more company names than `large-v3`, including 美光, while using about
  2.5 GB less peak GPU memory and running about 52% faster.
- Breeze-ASR-25 tied the `large-v3` company total, but missed 玉晶光 and changed an expected
  roughly 3% move to 3.5%. It also rendered NAND Flash as Netflix in the industry sample,
  which is a material domain-term error not captured by the company checklist.
- `large-v3` emitted substantially more Simplified Chinese, but OpenCC normalized it before
  downstream analysis. This affects conversion volume, not the final Traditional Chinese
  requirement.

## Reproduce

The tracked manifest uses local, ignored audio paths from the 2026-09-07 through 2026-09-10
operator run:

```powershell
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model large-v3
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model medium
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --model SoybeanMilk/faster-whisper-Breeze-ASR-25
```

After auditing or changing accepted checklist spellings, rescore existing transcripts without
GPU inference:

```powershell
.\.venv\Scripts\python.exe .\scripts\evaluate_transcription_models.py --manifest .\docs\verification\issue-78-manifest.json --rescore-only
```
