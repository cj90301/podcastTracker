from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from episode_signals import extract_episode_radar_signals


def test_extract_episode_radar_signals_from_analysis_markdown():
    analysis = """
**🏷️ 標籤：** #AI伺服器 #半導體 #降息

### 1. 核心產業與題材觀察

*   **【AI 伺服器】**
    *   **語氣：** 偏多
    *   **產業：** 半導體、伺服器
    *   **宏觀：** 降息、資金流
    *   **邏輯 / 現況：** 北美雲端資本支出延續，AI rack 拉貨明確。
    *   **風險 / 反方：** 估值偏高、供應鏈交期拉長
    *   **涉及標的：**
        *   [台積電]：CoWoS 需求仍強。
        *   [鴻海]：AI server 組裝能見度提高。

*   **【消費電子】**
    *   **語氣：** 偏空
    *   **產業：** 電子零組件
    *   **邏輯 / 現況：** 手機需求疲弱，庫存去化慢。
    *   **涉及標的：**
        *   [大立光]：需求復甦仍待確認。

*   **【高股息 ETF】**
    *   **語氣：** 中性
    *   **邏輯 / 現況：** 資金流入但成分股擁擠，先觀望。

### 2. 大盤與資金流向
*   Fed 利率與美元走勢仍影響風險偏好。
"""

    signals = extract_episode_radar_signals(analysis)

    assert [topic.name for topic in signals.topics] == ["AI 伺服器", "消費電子", "高股息 ETF"]
    assert signals.topics[0].stance == "bullish"
    assert signals.topics[1].stance == "bearish"
    assert signals.topics[2].stance == "neutral"
    assert signals.topics[0].companies == ["台積電", "鴻海"]
    assert "半導體" in signals.industries
    assert "伺服器" in signals.industries
    assert "降息" in signals.macro_keywords
    assert "Fed" in signals.macro_keywords
    assert "利率" in signals.macro_keywords
    assert [company.name for company in signals.companies] == ["台積電", "鴻海", "大立光"]


def test_extract_episode_radar_signals_handles_description_label():
    analysis = """[description-fallback]
Transcription error: audio failed
* **【重電】**
  * **邏輯 / 現況：** 電網投資延續。
  * **涉及標的：**
    * [華城]：訂單能見度高。
"""

    signals = extract_episode_radar_signals(analysis)

    assert signals.topics[0].name == "重電"
    assert signals.topics[0].stance == "neutral"
    assert signals.companies[0].name == "華城"
