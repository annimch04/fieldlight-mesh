"""Kestrel Gate preflight runtime primitives.

Kestrel Gate is the user-protective preflight layer for agent and script
actions. Phase 1 is intentionally local-first: every request is recorded in a
SQLite audit store before a human decision is attached.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_NODE_ID = "mesh://fieldlight.anni.kestrel"
DEFAULT_DECISION_MODE = "warn_and_ask"
DEFAULT_SYNC_TARGET = "mesh://fieldlight.anni.lemur"
EVENT_TYPE = "kestrel_gate.preflight"

ACTION_TYPES = {
    "agent_script",
    "script",
    "agent_call",
    "file_mutation",
    "repo_mutation",
    "network_access",
    "package_change",
    "public_export",
    "sync",
}

DECISIONS = {"allow", "deny", "allow_once", "allow_with_scope"}

KNOWN_ACTORS = {
    "human",
    "anni",
    "anni_mchenry",
    "codex",
    "cursor",
    "terminal",
    "fieldlight_mesh",
    "kestrel",
}

PROTECTED_PATH_MARKERS = (
    ".ssh",
    ".gnupg",
    "identity",
    "private",
    "vault/private",
    "memory/",
    "logs/private",
    "credentials",
    "secrets",
)

NETWORK_COMMAND_MARKERS = ("curl", "wget", "nc ", "netcat", "ssh ", "scp ", "rsync", "tailscale", "http://", "https://")
PACKAGE_COMMAND_MARKERS = ("pip install", "npm install", "pnpm install", "yarn add", "brew install", "cargo install")
EXTRACTION_COMMAND_MARKERS = ("scp ", "rsync", "curl -t", "curl --upload-file", "tar ", "zip ", "7z ", "gpg --export")


@dataclass(frozen=True)
class KestrelGatePaths:
    root: Path
    db: Path


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_kestrel_gate_root(home: Path) -> Path:
    return home / "kestrel_gate"


def kestrel_gate_paths(root: Path) -> KestrelGatePaths:
    root = root.expanduser()
    return KestrelGatePaths(root=root, db=root / "kestrel_gate.sqlite3")


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_store(db_path: Path) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS preflight_events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                node_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                actor TEXT NOT NULL,
                action_type TEXT NOT NULL,
                command TEXT,
                resources_json TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                risk_flags_json TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                decision_status TEXT NOT NULL,
                decision TEXT,
                decided_at TEXT,
                decided_by TEXT,
                decision_scope TEXT,
                note TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_preflight_created_at ON preflight_events(created_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_preflight_status ON preflight_events(decision_status)")


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _load_json(value: str) -> Any:
    return json.loads(value)


def normalize_resources(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(part).strip() for part in value if str(part).strip()]
    return [str(value).strip()]


def classify_risk(
    *,
    action_type: str,
    actor: str,
    command: str = "",
    resources: list[str] | None = None,
    network: bool = False,
    public_export: bool = False,
    package_change: bool = False,
) -> dict[str, Any]:
    action = str(action_type or "").strip()
    actor_value = str(actor or "").strip()
    command_l = command.lower()
    resources = resources or []
    flags: list[str] = []

    if action not in ACTION_TYPES:
        flags.append("unknown_action_type")
    if not actor_value or actor_value.lower() not in KNOWN_ACTORS:
        flags.append("unknown_actor")
    if network or action in {"network_access", "sync"} or any(marker in command_l for marker in NETWORK_COMMAND_MARKERS):
        flags.append("network_access")
    if public_export or action == "public_export":
        flags.append("public_export")
    if package_change or action == "package_change" or any(marker in command_l for marker in PACKAGE_COMMAND_MARKERS):
        flags.append("package_change")
    if action in {"file_mutation", "repo_mutation"}:
        flags.append(action)
    if any(marker in str(resource).lower() for resource in resources for marker in PROTECTED_PATH_MARKERS):
        flags.append("protected_path")
    if any(marker in command_l for marker in EXTRACTION_COMMAND_MARKERS):
        flags.append("extraction_like_behavior")

    high = {"protected_path", "public_export", "extraction_like_behavior", "unknown_actor"}
    medium = {"network_access", "package_change", "repo_mutation", "file_mutation", "unknown_action_type"}
    if high.intersection(flags):
        risk_level = "high"
    elif medium.intersection(flags):
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "risk_level": risk_level,
        "risk_flags": flags,
        "recommendation": DEFAULT_DECISION_MODE,
    }


def validate_preflight_event(event: dict[str, Any]) -> None:
    missing = [k for k in ("event_id", "event_type", "node_id", "created_at", "actor", "action_type") if not event.get(k)]
    if missing:
        raise ValueError(f"missing Kestrel Gate event fields: {missing}")
    if event["event_type"] != EVENT_TYPE:
        raise ValueError(f"unsupported Kestrel Gate event_type: {event['event_type']}")
    if not str(event["node_id"]).startswith("mesh://"):
        raise ValueError("node_id must be a mesh:// URI")
    if event.get("decision") and event["decision"] not in DECISIONS:
        raise ValueError(f"unsupported Kestrel Gate decision: {event['decision']}")


def _event_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    payload = _load_json(row["payload_json"])
    payload["resources"] = _load_json(row["resources_json"])
    payload["risk_flags"] = _load_json(row["risk_flags_json"])
    payload["decision_status"] = row["decision_status"]
    payload["decision"] = row["decision"]
    payload["decided_at"] = row["decided_at"]
    payload["decided_by"] = row["decided_by"]
    payload["decision_scope"] = row["decision_scope"]
    return payload


def store_preflight_event(db_path: Path, event: dict[str, Any]) -> dict[str, Any]:
    validate_preflight_event(event)
    initialize_store(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO preflight_events (
                event_id, event_type, node_id, created_at, actor, action_type, command,
                resources_json, risk_level, risk_flags_json, recommendation,
                decision_status, decision, decided_at, decided_by, decision_scope, note, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["event_id"],
                event["event_type"],
                event["node_id"],
                event["created_at"],
                event["actor"],
                event["action_type"],
                event.get("command", ""),
                _json(event.get("resources", [])),
                event["risk_level"],
                _json(event.get("risk_flags", [])),
                event["recommendation"],
                event.get("decision_status", "pending"),
                event.get("decision"),
                event.get("decided_at"),
                event.get("decided_by"),
                event.get("decision_scope"),
                event.get("note", ""),
                _json(event),
            ),
        )
    return event


def create_preflight_request(
    *,
    db_path: Path,
    node_id: str = DEFAULT_NODE_ID,
    actor: str,
    action_type: str,
    command: str = "",
    resources: list[str] | None = None,
    note: str = "",
    network: bool = False,
    public_export: bool = False,
    package_change: bool = False,
    created_at: str | None = None,
) -> dict[str, Any]:
    resource_list = normalize_resources(resources)
    risk = classify_risk(
        action_type=action_type,
        actor=actor,
        command=command,
        resources=resource_list,
        network=network,
        public_export=public_export,
        package_change=package_change,
    )
    event = {
        "event_id": f"kestrel-{uuid.uuid4().hex[:12]}",
        "event_type": EVENT_TYPE,
        "node_id": node_id,
        "created_at": created_at or utc_now(),
        "actor": actor,
        "action_type": action_type,
        "command": command,
        "resources": resource_list,
        "risk_level": risk["risk_level"],
        "risk_flags": risk["risk_flags"],
        "recommendation": risk["recommendation"],
        "decision_status": "pending",
        "decision": None,
        "decided_at": None,
        "decided_by": None,
        "decision_scope": None,
        "note": note,
        "custody": "local_audit",
        "consent_scope": "review-required",
    }
    return store_preflight_event(db_path, event)


def get_preflight_event(db_path: Path, event_id: str) -> dict[str, Any] | None:
    initialize_store(db_path)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM preflight_events WHERE event_id = ?", (event_id,)).fetchone()
    return _event_row_to_dict(row) if row else None


def list_preflight_events(db_path: Path, *, limit: int = 50) -> list[dict[str, Any]]:
    initialize_store(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM preflight_events ORDER BY created_at DESC LIMIT ?", (int(limit),)).fetchall()
    return [_event_row_to_dict(row) for row in rows]


def record_decision(
    *,
    db_path: Path,
    event_id: str,
    decision: str,
    decided_by: str = "human",
    decision_scope: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    if decision not in DECISIONS:
        raise ValueError(f"unsupported Kestrel Gate decision: {decision}")
    event = get_preflight_event(db_path, event_id)
    if event is None:
        raise FileNotFoundError(f"Kestrel Gate preflight event not found: {event_id}")
    event["decision"] = decision
    event["decision_status"] = "approved" if decision.startswith("allow") else "denied"
    event["decided_at"] = utc_now()
    event["decided_by"] = decided_by
    event["decision_scope"] = decision_scope
    if note is not None:
        event["note"] = note
    return store_preflight_event(db_path, event)


def preflight_to_sil_message(
    event: dict[str, Any],
    *,
    from_node: str | None = None,
    to: str = DEFAULT_SYNC_TARGET,
) -> dict[str, Any]:
    validate_preflight_event(event)
    return {
        "message_type": "message",
        "from": from_node or str(event["node_id"]),
        "to": to,
        "intent": "kestrel_gate_preflight",
        "event_type": EVENT_TYPE,
        "event": event,
    }
