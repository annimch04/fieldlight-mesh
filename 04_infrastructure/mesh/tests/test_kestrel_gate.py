from __future__ import annotations

from pathlib import Path

import pytest

from fieldlight_mesh.kestrel_gate import (
    create_preflight_request,
    kestrel_gate_paths,
    list_preflight_events,
    preflight_to_sil_message,
    record_decision,
)


def test_low_risk_local_script_receives_warn_and_ask(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="codex",
        action_type="agent_script",
        command="pytest",
        resources=["tests/test_runtime.py"],
        created_at="2026-07-01T12:00:00Z",
    )
    assert event["risk_level"] == "low"
    assert event["recommendation"] == "warn_and_ask"
    assert event["decision_status"] == "pending"
    assert list_preflight_events(p.db)[0]["event_id"] == event["event_id"]


def test_unknown_actor_triggers_review(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="unknown-daemon",
        action_type="agent_script",
        command="python background.py",
    )
    assert event["risk_level"] == "high"
    assert "unknown_actor" in event["risk_flags"]


def test_network_action_and_package_change_are_flagged(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="terminal",
        action_type="package_change",
        command="pip install example-package",
        network=True,
    )
    assert event["risk_level"] == "medium"
    assert "network_access" in event["risk_flags"]
    assert "package_change" in event["risk_flags"]


def test_protected_path_requires_high_risk_review(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="cursor",
        action_type="file_mutation",
        command="edit",
        resources=["/Users/example/.ssh/config"],
    )
    assert event["risk_level"] == "high"
    assert "protected_path" in event["risk_flags"]


def test_denied_action_is_logged_and_blocks_by_decision(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="codex",
        action_type="network_access",
        command="curl https://example.invalid",
    )
    denied = record_decision(db_path=p.db, event_id=event["event_id"], decision="deny", note="not expected")
    assert denied["decision_status"] == "denied"
    assert denied["decision"] == "deny"
    assert list_preflight_events(p.db)[0]["note"] == "not expected"


def test_extraction_like_behavior_is_suspicious_incident_pattern(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(
        db_path=p.db,
        actor="unknown",
        action_type="network_access",
        command="scp archive.zip remote:/tmp/archive.zip",
        resources=["/Users/example/Documents/private"],
    )
    assert event["risk_level"] == "high"
    assert "extraction_like_behavior" in event["risk_flags"]
    assert "unknown_actor" in event["risk_flags"]


def test_mesh_compatible_export_works(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(db_path=p.db, actor="codex", action_type="agent_script", command="pytest")
    approved = record_decision(db_path=p.db, event_id=event["event_id"], decision="allow_once")
    msg = preflight_to_sil_message(approved)
    assert msg["message_type"] == "message"
    assert msg["intent"] == "kestrel_gate_preflight"
    assert msg["event"]["decision"] == "allow_once"


def test_rejects_unsupported_decision(tmp_path: Path):
    p = kestrel_gate_paths(tmp_path)
    event = create_preflight_request(db_path=p.db, actor="codex", action_type="agent_script")
    with pytest.raises(ValueError, match="unsupported"):
        record_decision(db_path=p.db, event_id=event["event_id"], decision="maybe")
