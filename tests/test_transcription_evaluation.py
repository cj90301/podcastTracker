import importlib.util
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "evaluate_transcription_models.py"
SPEC = importlib.util.spec_from_file_location("transcription_evaluation", SCRIPT)
evaluation = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = evaluation
SPEC.loader.exec_module(evaluation)


def test_changed_han_per_thousand_counts_opencc_edits():
    assert evaluation.changed_han_per_thousand("经济发展", "經濟發展") == 750.0
    assert evaluation.changed_han_per_thousand("ABC", "ABC") == 0.0


def test_score_checklist_supports_accepted_variants():
    score = evaluation.score_checklist(
        "台積電與 Apple 上漲 3%",
        ["台積電", {"label": "蘋果", "accepted": ["蘋果", "Apple"]}, "4%"],
    )
    assert score["correct"] == 2
    assert score["total"] == 3
    assert score["accuracy"] == 0.6667
    assert score["details"][1]["matched_text"] == "Apple"


def test_score_checklist_ignores_spacing_width_and_case():
    score = evaluation.score_checklist("GOOGLE 投入 １３０ 億歐元", ["Google", "130億歐元"])
    assert score["correct"] == 2


def test_model_slug_is_stable_for_repository_ids():
    assert evaluation.model_slug("SoybeanMilk/faster-whisper-Breeze-ASR-25") == "soybeanmilk-faster-whisper-breeze-asr-25"
