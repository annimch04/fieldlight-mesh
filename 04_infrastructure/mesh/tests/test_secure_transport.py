from __future__ import annotations

import socketserver
import socket
import sqlite3
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from fieldlight_mesh.envelope import canonical, decode_envelope, sign_envelope, verify_envelope
from fieldlight_mesh.identity import initialize_identity
from fieldlight_mesh.inbox import list_messages, record_message
from fieldlight_mesh.routing import load_route_schema
from fieldlight_mesh.secure_transport import SecureSILMeshServer, send_secure_message, tls_context
from fieldlight_mesh.state import initialize, paths


@pytest.fixture
def nodes(tmp_path):
    result = {}
    for name in ("a", "b", "impostor"):
        home = tmp_path / name
        uri = "mesh://test." + name
        initialize(home, node_id=uri, node_name=name, port=0)
        identity = initialize_identity(home, node_id=uri, label=name)
        result[name] = {"home": home, "uri": uri, "key": identity["public_key"]}
    return result


def message(nodes, sender="a", receiver="b", mid="first"):
    return {"message_type": "message", "from": nodes[sender]["uri"],
            "to": nodes[receiver]["uri"], "msg_id": mid, "body": "Hello, fellow participant"}


def verify(nodes, envelope, **kwargs):
    return verify_envelope(envelope, trusted_keys={nodes["a"]["uri"]: nodes["a"]["key"]},
                           recipient=nodes["b"]["uri"], now=1000, **kwargs)


def test_envelope_authenticates_content_and_detaches_mutable_input(nodes):
    msg = message(nodes)
    signed = sign_envelope(nodes["a"]["home"], msg, now=1000)
    msg["body"] = "local mutation"
    assert verify(nodes, signed)["body"] == "Hello, fellow participant"


@pytest.mark.parametrize("field,value", [("body", "tampered"), ("msg_id", "other"),
                                         ("to", "mesh://elsewhere"), ("from", "mesh://test.impostor")])
def test_tampering_rejected(nodes, field, value):
    signed = sign_envelope(nodes["a"]["home"], message(nodes), now=1000)
    signed["payload"]["message"][field] = value
    with pytest.raises(ValueError):
        verify(nodes, signed)


def test_claimed_sender_cannot_select_their_own_key(nodes):
    signed = sign_envelope(nodes["impostor"]["home"], message(nodes, sender="impostor"), now=1000)
    signed["payload"]["message"]["from"] = nodes["a"]["uri"]
    with pytest.raises(ValueError, match="signature"):
        verify(nodes, signed)
    with pytest.raises(ValueError, match="signing identity"):
        sign_envelope(nodes["impostor"]["home"], message(nodes))


@pytest.mark.parametrize("issued", [500, 1100])
def test_expired_and_future_messages_rejected(nodes, issued):
    signed = sign_envelope(nodes["a"]["home"], message(nodes), now=issued, lifetime=300)
    with pytest.raises(ValueError, match="expired or issued"):
        verify(nodes, signed)


def test_no_enrollment_from_packet_and_removed_key_denied(nodes):
    signed = sign_envelope(nodes["a"]["home"], message(nodes), now=1000)
    with pytest.raises(ValueError, match="enrolled"):
        verify_envelope(signed, trusted_keys={}, recipient=nodes["b"]["uri"], now=1000)


def test_ambiguous_encoding_rejected(nodes):
    with pytest.raises(ValueError, match="duplicate"):
        decode_envelope(b'{"payload": {}, "payload": {}}')
    with pytest.raises(ValueError, match="JSON"):
        canonical({"number": float("nan")})
    with pytest.raises(ValueError, match="JSON"):
        canonical({"number": 2**64})
    msg = message(nodes)
    del msg["msg_id"]
    with pytest.raises(ValueError, match="stable msg_id"):
        sign_envelope(nodes["a"]["home"], msg)


@pytest.fixture
def certificates(tmp_path):
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test local authority")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    ca_path = tmp_path / "ca.pem"
    ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    result = {"ca": ca_path}
    for name in ("a", "b", "impostor"):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cert = (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
                .issuer_name(ca_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH,
                                                     ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
                .sign(ca_key, hashes.SHA256()))
        cert_path, key_path = tmp_path / (name + ".crt"), tmp_path / (name + ".key")
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                               serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        key_path.chmod(0o600)
        result[name] = {"cert": cert_path, "key": key_path, "ca": ca_path}
        result[name + "_fingerprint"] = cert.fingerprint(hashes.SHA256()).hex()
    return result


@contextmanager
def running(nodes, certificates, name="b", handler=None):
    node = nodes[name]
    p = paths(node["home"])
    allowed = {nodes["a"]["uri"]: nodes["a"]["key"], nodes["b"]["uri"]: nodes["b"]["key"]}
    cfg = {"routes": load_route_schema(p["routes"]), "node_id": node["uri"], "node_short": name,
           "trusted_peers": set(allowed), "routing_log_path": p["routing_log"],
           "inbox_path": p["inbox"], "log_writes": False, "socket_timeout": 2}
    server = SecureSILMeshServer(("127.0.0.1", 0), cfg, identity_home=node["home"],
                                peer_certificates={nodes[n]["uri"]: certificates[n + "_fingerprint"] for n in ("a", "b")},
                                trusted_keys=allowed, tls=tls_context(server=True, **certificates[name]))
    if handler:
        server.RequestHandlerClass = handler
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def send(nodes, certificates, server, msg=None, sender="a", receiver="b", **overrides):
    kwargs = dict(host="127.0.0.1", port=server.server_address[1], server_hostname="localhost",
                  message=msg or message(nodes, sender=sender, receiver=receiver),
                  identity_home=nodes[sender]["home"],
                  trusted_keys={nodes[receiver]["uri"]: nodes[receiver]["key"]},
                  recipient_certificate=certificates[receiver + "_fingerprint"],
                  tls=tls_context(server=False, **certificates[sender]), timeout=3)
    kwargs.update(overrides)
    return send_secure_message(**kwargs)


def test_encrypted_bidirectional_delivery_and_restart_dedup(nodes, certificates):
    for sender, receiver in (("a", "b"), ("b", "a")):
        for attempt in range(2):
            with running(nodes, certificates, name=receiver) as server:
                reply = send(nodes, certificates, server, sender=sender, receiver=receiver)
                assert reply["status"] == 202
                assert reply["storage"] == ("stored" if attempt == 0 else "duplicate")
                db = paths(nodes[receiver]["home"])["inbox"]
                assert len(list_messages(db)) == 1
                with sqlite3.connect(db) as conn:
                    raw = conn.execute("SELECT envelope FROM message_evidence").fetchone()[0]
                original = verify_envelope(decode_envelope(raw.encode()),
                                           trusted_keys={nodes[sender]["uri"]: nodes[sender]["key"]},
                                           recipient=nodes[receiver]["uri"])
                assert original == message(nodes, sender=sender, receiver=receiver)


def test_concurrent_duplicate_receipts_and_conflict(nodes, certificates):
    with running(nodes, certificates) as server:
        with ThreadPoolExecutor(max_workers=6) as pool:
            replies = list(pool.map(lambda _: send(nodes, certificates, server), range(6)))
        assert [r["storage"] for r in replies].count("stored") == 1
        assert [r["storage"] for r in replies].count("duplicate") == 5
        altered = message(nodes)
        altered["body"] = "different content"
        assert send(nodes, certificates, server, altered)["status"] == 409


def test_valid_tls_client_is_not_automatically_enrolled(nodes, certificates):
    with running(nodes, certificates) as server:
        with pytest.raises((EOFError, OSError)):
            send(nodes, certificates, server, sender="impostor")
        assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_tls_hostname_check_and_missing_client_certificate(nodes, certificates):
    with running(nodes, certificates) as server:
        with pytest.raises(ssl.SSLCertVerificationError):
            send(nodes, certificates, server, server_hostname="wrong.example")
        anonymous = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        anonymous.minimum_version = ssl.TLSVersion.TLSv1_3
        anonymous.load_verify_locations(cafile=str(certificates["ca"]))
        with pytest.raises((OSError, EOFError)):
            send(nodes, certificates, server, tls=anonymous)
        assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_secure_client_refuses_disabled_certificate_checks(nodes, certificates):
    context = tls_context(server=False, **certificates["a"])
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with pytest.raises(ValueError, match="certificate verification"):
        send_secure_message(host="127.0.0.1", port=1, server_hostname="localhost",
                            message=message(nodes), identity_home=nodes["a"]["home"],
                            trusted_keys={}, recipient_certificate="", tls=context)


def test_secure_profile_rejects_unsupported_actions(nodes, certificates):
    msg = message(nodes)
    msg["message_type"] = "query"
    with running(nodes, certificates) as server:
        assert send(nodes, certificates, server, msg)["status"] == 501
    assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_signed_receipt_must_bind_exact_request(nodes, certificates):
    from fieldlight_mesh.frame import read_frame, write_frame

    class WrongReceipt(socketserver.BaseRequestHandler):
        def handle(self):
            with self.server.tls.wrap_socket(self.request, server_side=True) as channel:
                with channel.makefile("rb") as reader, channel.makefile("wb") as writer:
                    read_frame(reader)
                    reply = {"message_type": "response", "from": nodes["b"]["uri"],
                             "to": nodes["a"]["uri"], "msg_id": "receipt", "in_reply_to": "first",
                             "status": 202, "request_digest": "wrong content"}
                    write_frame(writer, canonical(sign_envelope(nodes["b"]["home"], reply)))

    with running(nodes, certificates, handler=WrongReceipt) as server:
        with pytest.raises(ValueError, match="does not match"):
            send(nodes, certificates, server)


def test_evidence_and_message_commit_atomically(nodes):
    db = paths(nodes["b"]["home"])["inbox"]
    with pytest.raises(TypeError):
        record_message(db, message(nodes), evidence={"bad": object()})
    assert list_messages(db) == []


def test_authenticated_retry_adds_evidence_to_legacy_message(nodes, certificates):
    db = paths(nodes["b"]["home"])["inbox"]
    assert record_message(db, message(nodes)) == "stored"
    with running(nodes, certificates) as server:
        assert send(nodes, certificates, server)["storage"] == "duplicate"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM message_evidence").fetchone()[0] == 1


def test_tampered_packet_over_tls_has_no_receipt_or_storage(nodes, certificates):
    from fieldlight_mesh.frame import read_frame, write_frame
    envelope = sign_envelope(nodes["a"]["home"], message(nodes))
    envelope["payload"]["message"]["body"] = "changed on the wire"
    with running(nodes, certificates) as server:
        context = tls_context(server=False, **certificates["a"])
        with socket.create_connection(server.server_address, timeout=3) as sock:
            with context.wrap_socket(sock, server_hostname="localhost") as channel:
                with channel.makefile("wb") as writer, channel.makefile("rb") as reader:
                    write_frame(writer, canonical(envelope))
                    with pytest.raises((EOFError, OSError)):
                        read_frame(reader)
        assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_wrong_enrolled_server_key_rejects_receipt(nodes, certificates):
    with running(nodes, certificates) as server:
        with pytest.raises(ValueError, match="signature"):
            send(nodes, certificates, server,
                 trusted_keys={nodes["b"]["uri"]: nodes["impostor"]["key"]})
        # Delivery may already have happened. Failed receipt verification is not proof of non-delivery.
        assert len(list_messages(paths(nodes["b"]["home"])["inbox"])) == 1


def test_recipient_certificate_pinned_before_message_disclosure(nodes, certificates):
    with running(nodes, certificates) as server:
        with pytest.raises(ValueError, match="enrolled participant"):
            send(nodes, certificates, server, recipient_certificate=certificates["impostor_fingerprint"])
        assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_sender_certificate_bound_to_signed_identity(nodes, certificates):
    with running(nodes, certificates) as server:
        with pytest.raises((EOFError, OSError)):
            send(nodes, certificates, server, tls=tls_context(server=False, **certificates["impostor"]))
        assert list_messages(paths(nodes["b"]["home"])["inbox"]) == []


def test_operational_configuration_and_sender(nodes, certificates, tmp_path):
    import json
    from fieldlight_mesh.secure_node import load_settings, send as send_from_settings
    with running(nodes, certificates) as server:
        config = {
            "node_id": nodes["a"]["uri"], "node_name": "a",
            "identity_home": str(nodes["a"]["home"]),
            "listen_host": "127.0.0.1", "listen_port": 0,
            "tls": {k: str(v) for k, v in certificates["a"].items()},
            "peers": {nodes["b"]["uri"]: {
                "host": "127.0.0.1", "port": server.server_address[1],
                "server_hostname": "localhost", "public_key": nodes["b"]["key"],
                "certificate_sha256": certificates["b_fingerprint"],
            }},
        }
        path = tmp_path / "secure.json"
        path.write_text(json.dumps(config))
        assert send_from_settings(load_settings(path), message(nodes))["storage"] == "stored"
        assert send_from_settings(load_settings(path), message(nodes))["storage"] == "duplicate"
        config["node_id"] = nodes["b"]["uri"]
        path.write_text(json.dumps(config))
        with pytest.raises(ValueError, match="signing identity"):
            load_settings(path)
        config["node_id"] = nodes["a"]["uri"]
        config["peers"][nodes["b"]["uri"]]["certificate_sha256"] = ""
        path.write_text(json.dumps(config))
        with pytest.raises(ValueError, match="fingerprint"):
            load_settings(path)
