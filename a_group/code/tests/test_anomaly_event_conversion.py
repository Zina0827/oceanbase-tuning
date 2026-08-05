import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "a_group" / "code" / "scripts"))

from convert_a3_to_b1_b2_event import build_event


def test_convert_a3_to_b1_b2_event_contract(tmp_path):
    event_path = tmp_path / "anomaly_event.json"
    event = build_event(
        REPO_ROOT / "a_group/results/week4/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv",
        REPO_ROOT / "a_group/results/week4/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv",
        event_path,
        top_k=3,
    )

    assert event_path.exists()
    loaded = json.loads(event_path.read_text(encoding="utf-8"))
    assert loaded == event
    assert loaded["status"] == "ready_for_b1_b2"
    assert loaded["consumer"] == "B1_B2_anomaly_robust_tuning"
    assert loaded["root_cause_metrics"]
    assert len(loaded["root_cause_metrics"]) == 3
    assert {"anomaly_id", "timestamp", "anomaly_type", "severity", "affected_scope"}.issubset(loaded)
