"""Tests for Week5 online RL training guardrails."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import sys

import pytest


MODULE_PATH = Path(__file__).parent.parent / "scripts" / "week5" / "online_rl_training_v1.py"
SPEC = importlib.util.spec_from_file_location("online_rl_training_v1", MODULE_PATH)
assert SPEC and SPEC.loader
online = importlib.util.module_from_spec(SPEC)
sys.modules["online_rl_training_v1"] = online
SPEC.loader.exec_module(online)


def test_dry_run_does_not_execute_trials(monkeypatch, tmp_path):
    monkeypatch.setattr(online, "REPLAY_BUFFER", tmp_path / "replay.csv")
    monkeypatch.setattr(online, "CHECKPOINT", tmp_path / "checkpoint.json")
    monkeypatch.setattr(online, "TRAINING_METRICS", tmp_path / "metrics.csv")
    monkeypatch.setattr(online, "CANDIDATES", tmp_path / "candidates.csv")
    monkeypatch.setattr(online, "REJECTIONS", tmp_path / "rejections.csv")
    monkeypatch.setattr(online, "ROUND_REPORT", tmp_path / "report.md")
    monkeypatch.setattr(online, "offline_rows", lambda: [])
    monkeypatch.setattr(online, "load_feedback_from_db", lambda: [])
    monkeypatch.setattr(online, "load_planned_trials_from_db", lambda: [])

    def fail_execute(*args, **kwargs):
        raise AssertionError("dry-run must not execute trials")

    monkeypatch.setattr(online, "execute_candidates", fail_execute)
    result = online.run_online_round(
        argparse.Namespace(candidate_limit=2, execute=False, max_execute=0, seconds=1, repeats=1)
    )

    assert result["dry_run"] is True
    assert (tmp_path / "checkpoint.json").exists()
    assert (tmp_path / "report.md").exists()


def test_rollback_verification_failure_stops_execution(monkeypatch):
    class FakeRunner:
        @staticmethod
        def connect():
            return FakeConnection()

        @staticmethod
        def setup_workload(conn):
            return None

        @staticmethod
        def execute_trial(conn, trial, seconds, repeats):
            return {
                "trial_id": trial["trial_id"],
                "parameter_name": trial["parameter_name"],
                "old_value": "95",
                "new_value": "92",
                "status": "success",
                "rollback_status": "success",
            }

        @staticmethod
        def get_parameter(conn, parameter_name):
            return {"value": "92"}

        @staticmethod
        def append_feedback(row):
            return None

        @staticmethod
        def update_trial_status(trial_id, status):
            return None

    class FakeConnection:
        def close(self):
            return None

    monkeypatch.setattr(online, "load_runner_module", lambda: FakeRunner)
    monkeypatch.setattr(
        online,
        "load_planned_trials_from_db",
        lambda: [
            {
                "trial_id": "trial_x",
                "parameter_name": "log_disk_utilization_limit_threshold",
                "old_value": "95",
                "new_value": "92",
                "safe_min": "91",
                "safe_max": "99",
                "risk_level": "LOW",
                "requires_approval": "0",
                "rollback_value": "95",
            }
        ],
    )

    with pytest.raises(RuntimeError, match="rollback verification failed"):
        online.execute_candidates(
            [
                {
                    "trial_id": "trial_x",
                    "parameter_name": "log_disk_utilization_limit_threshold",
                }
            ],
            max_execute=1,
            seconds=1,
            repeats=1,
        )
