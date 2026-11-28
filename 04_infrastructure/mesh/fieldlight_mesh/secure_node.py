"""Explicit operational entry point for secure SIL; separate from the v1 CLI.

Configuration is local administration, never received from a peer. Message files
retain stable IDs for manual retry. This is not an automatic persistent outbox.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .identity import load_identity
from .routing import load_route_schema
from .secure_transport import SecureSILMeshServer, send_secure_message, tls_context
from .state import paths


def load_settings(path: Path) -> dict:
    settings = json.loads(path.read_text())
    home = Path(settings["identity_home"]).expanduser()
    identity = load_identity(home)
    if identity["node_id"] != settings["node_id"]:
        raise ValueError("configured node must match existing signing identity")
    peers = settings["peers"]
    if not isinstance(peers, dict) or not peers:
        raise ValueError("explicit peer enrollment is required")
    for uri, peer in peers.items():
        if not uri.startswith("mesh://") or not peer["public_key"]:
            raise ValueError("invalid peer identity")
        fingerprint = peer["certificate_sha256"]
        if len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint):
            raise ValueError("invalid enrolled certificate fingerprint")
        if not peer["server_hostname"] or not peer["host"] or not 0 < peer["port"] < 65536:
            raise ValueError("invalid peer endpoint")
    settings["identity_home"] = home
    settings["tls"] = {k: Path(settings["tls"][k]).expanduser() for k in ("cert", "key", "ca")}
    return settings


def serve(settings: dict) -> None:
    p = paths(settings["identity_home"])
    peers = settings["peers"]
    cfg = dict(node_id=settings["node_id"], node_short=settings["node_name"],
               routes=load_route_schema(p["routes"]), trusted_peers=set(peers),
               inbox_path=p["inbox"], routing_log_path=p["routing_log"],
               audit_log_path=p["audit_log"], socket_timeout=10)
    with SecureSILMeshServer(
        (settings["listen_host"], settings["listen_port"]), cfg,
        identity_home=settings["identity_home"],
        trusted_keys={uri: peer["public_key"] for uri, peer in peers.items()},
        peer_certificates={uri: peer["certificate_sha256"] for uri, peer in peers.items()},
        tls=tls_context(server=True, **settings["tls"]),
    ) as server:
        print(json.dumps({"state": "listening", "node_id": settings["node_id"],
                          "address": server.server_address, "profile": "secure-sil-v1"}), flush=True)
        server.serve_forever()


def send(settings: dict, message: dict) -> dict:
    peer = settings["peers"][message["to"]]
    return send_secure_message(
        host=peer["host"], port=peer["port"], server_hostname=peer["server_hostname"],
        message=message, identity_home=settings["identity_home"],
        trusted_keys={message["to"]: peer["public_key"]},
        recipient_certificate=peer["certificate_sha256"],
        tls=tls_context(server=False, **settings["tls"]),
    )


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    outbound = commands.add_parser("send")
    outbound.add_argument("message", type=Path, help="JSON SIL message with a retained stable msg_id")
    args = parser.parse_args()
    settings = load_settings(args.config)
    if args.command == "serve":
        serve(settings)
    else:
        reply = send(settings, json.loads(args.message.read_text()))
        print(json.dumps(reply, ensure_ascii=False))
        if reply["status"] not in (200, 202):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
