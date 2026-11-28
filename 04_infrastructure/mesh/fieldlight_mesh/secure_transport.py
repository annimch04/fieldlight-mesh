"""Explicit TLS 1.3 + signed-envelope SIL profile; never falls back to plaintext.

This first profile admits messages and pings, not delegated execution or relaying.
Existing v1 CLI/app listeners are separate and are not upgraded by importing this.
"""

from __future__ import annotations

import socket
import socketserver
import ssl
import threading
import hashlib
import hmac
from pathlib import Path
from typing import Any, Mapping

from .envelope import canonical, decode_envelope, message_digest, sign_envelope, verify_envelope
from .frame import read_frame, write_frame
from .handler import handle_inbound_sil
from .identity import load_identity
from .sil import ensure_msg_id


def tls_context(*, server: bool, cert: Path, key: Path, ca: Path) -> ssl.SSLContext:
    if not ssl.HAS_TLSv1_3:
        raise RuntimeError("secure SIL needs a Python/OpenSSL runtime with TLS 1.3 support")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cafile=str(ca))
    context.load_cert_chain(certfile=str(cert), keyfile=str(key))
    return context


def _check_context(context: ssl.SSLContext, *, server: bool) -> None:
    expected = ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT
    if (context.protocol != expected or context.verify_mode != ssl.CERT_REQUIRED
            or context.minimum_version < ssl.TLSVersion.TLSv1_3
            or (not server and not context.check_hostname)):
        raise ValueError("secure SIL requires TLS 1.3, certificate verification and client hostname checking")


def _check_peer_certificate(channel: ssl.SSLSocket, expected: str | None) -> None:
    actual = hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest()
    if not expected or not hmac.compare_digest(actual, expected):
        raise ValueError("TLS certificate does not match enrolled participant")


class _SecureHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        cfg = server.cfg
        self.request.settimeout(float(cfg.get("socket_timeout", 10.0)))
        try:
            with server.tls.wrap_socket(self.request, server_side=True) as channel:
                with channel.makefile("rb") as reader, channel.makefile("wb") as writer:
                    envelope = decode_envelope(read_frame(reader))
                    message = verify_envelope(envelope, trusted_keys=server.trusted_keys,
                                              recipient=cfg["node_id"])
                    _check_peer_certificate(channel, server.peer_certificates.get(message["from"]))
                    # Admission is explicit. Future effectful operations need their own replay/grant ledger.
                    if message["message_type"] not in {"message", "ping"}:
                        response = {"message_type": "response", "from": cfg["node_id"],
                                    "to": message["from"], "in_reply_to": message["msg_id"],
                                    "status": 501, "intent": "secure_profile_unsupported_type"}
                    else:
                        response = handle_inbound_sil(
                            message, routes=cfg["routes"], node_id=cfg["node_id"],
                            node_short=cfg["node_short"], trusted_peers=cfg.get("trusted_peers"),
                            routing_log_path=cfg["routing_log_path"], audit_log_path=cfg.get("audit_log_path"),
                            log_writes=cfg.get("log_writes", True), inbox_path=cfg.get("inbox_path"),
                            authentication_evidence=envelope,
                        )
                    response["request_digest"] = message_digest(message)
                    ensure_msg_id(response)
                    write_frame(writer, canonical(sign_envelope(server.identity_home, response)))
        except (OSError, ValueError, EOFError, RecursionError):
            # Unauthenticated/malformed connections get no application receipt or content reflection.
            return


class SecureSILMeshServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], cfg: dict[str, Any], *, identity_home: Path,
                 trusted_keys: Mapping[str, str], peer_certificates: Mapping[str, str],
                 tls: ssl.SSLContext, max_connections: int = 16):
        _check_context(tls, server=True)
        if load_identity(identity_home)["node_id"] != cfg["node_id"]:
            raise ValueError("server node does not match signing identity")
        if max_connections < 1:
            raise ValueError("max_connections must be positive")
        self.cfg = dict(cfg)
        self.identity_home = identity_home
        self.trusted_keys = dict(trusted_keys)
        self.peer_certificates = dict(peer_certificates)
        self.tls = tls
        self.slots = threading.BoundedSemaphore(max_connections)
        super().__init__(addr, _SecureHandler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def send_secure_message(*, host: str, port: int, server_hostname: str,
                        message: dict[str, Any], identity_home: Path,
                        trusted_keys: Mapping[str, str], recipient_certificate: str, tls: ssl.SSLContext,
                        timeout: float = 10.0) -> dict[str, Any]:
    _check_context(tls, server=False)
    # A stable ID must be supplied and retained by the outbox/caller for retries.
    envelope = sign_envelope(identity_home, message)
    if not trusted_keys.get(message["to"]):
        raise ValueError("recipient has no enrolled key")
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with tls.wrap_socket(sock, server_hostname=server_hostname) as channel:
            # Verify the enrolled recipient before disclosing the private message.
            _check_peer_certificate(channel, recipient_certificate)
            channel.settimeout(timeout)
            with channel.makefile("wb") as writer, channel.makefile("rb") as reader:
                write_frame(writer, canonical(envelope))
                reply = verify_envelope(decode_envelope(read_frame(reader)),
                                        trusted_keys=trusted_keys, recipient=message["from"])
    if (reply.get("message_type") != "response" or reply.get("from") != message["to"]
            or reply.get("in_reply_to") != message["msg_id"]
            or reply.get("request_digest") != message_digest(message)):
        raise ValueError("signed response does not match this request")
    return reply
