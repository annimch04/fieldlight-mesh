# Secure SIL direct profile

Status: development API and explicitly configured services deployed on Astra and Lemur, November 27 2026. Native-LAN acceptance is recorded in [the deployment report](SECURE_SIL_DEPLOYMENT.md). This is not a production network. The v1 CLI and Mac app still use their existing plaintext transport. This module does not automatically upgrade them.

## Wire contract

An explicitly configured TLS 1.3 endpoint accepts one four-byte length-prefixed JSON envelope and returns one framed signed envelope. Mutual TLS validates configured transport credentials; an independent local node-ID→Ed25519-public-key map verifies authorship. Client hostname verification and locally enrolled TLS certificate fingerprints are required. The client checks the recipient certificate before sending message content; the receiver binds the sender certificate to the signed node identity before dispatch. No embedded signing key, discovered name or transport certificate implicitly enrolls a participant.

An envelope has exactly `payload` and `signature`. The signed payload has exactly `version: 1`, integer UTC epoch `issued_at`, integer `expires_at`, and `message`. The message retains SIL's `message_type`, `from`, `to`, `msg_id`, and operation fields. Signature input is the UTF-8 canonical payload prefixed by `fieldlight.sil.envelope/1` and a NUL byte. Canonical encoding sorts keys, uses compact separators, preserves Unicode and permits only null, strings, booleans, integers within ±(2^53−1), lists and string-keyed mappings. Maximum nesting is 32; floats and duplicate wire keys are rejected. This is a Python-tested profile, not a claim of completed cross-language interoperability.

Validity lasts at most 24 hours (default five minutes); future issuance permits at most 60 seconds of clock skew. Expired envelopes are rejected. An outbox can re-envelope the same immutable message with the same stable ID for a later retry. Reusing that ID with changed content is a conflict. Expiry is not a general replay defense: ordinary message duplication is handled by the retained inbox. No effectful message type is admitted here. IDs currently share one inbox namespace; per-sender ID namespaces remain a hardening item before external enrollment.

The signed response includes `in_reply_to` and `request_digest`, the SHA-256 of the canonical original message. The caller verifies signature, exact sender and destination, response type, correlation and digest. The first authenticated message and its original envelope commit in one SQLite transaction. A duplicate returns a fresh signed receipt without replacing the original evidence. A caller must retain the stable message ID; this API has no automatic persistent outbox yet.

## Development entry points

`tls_context(server=..., cert=..., key=..., ca=...)` loads explicit PEM credential paths. `SecureSILMeshServer` takes the existing SIL handler configuration, an existing `identity_home`, explicitly enrolled `trusted_keys` and `peer_certificates` maps and the server TLS context. `send_secure_message` takes that sender's identity home, enrolled recipient key and certificate fingerprint, client TLS context, hostname, network address and message with a stable ID. Provisioning these credentials is not an exposed user enrollment flow yet. Do not put production keys or real private messages in fixtures.

The server handles at most 16 simultaneous connections by default, with socket timeouts and the existing four-MiB frame limit. Invalid authentication or framing closes the connection without an application receipt. Authenticated but unsupported operations get a signed 501 response. Logs and inbox content remain local and are not encrypted at rest by this profile.

Trust maps are snapshots at server construction; restarting with a removed key rejects new messages from it. This is not online revocation propagation. TLS credentials and node signing keys are separate and both require lifecycle/recovery work. The current admission policy binds the exact TLS certificate fingerprint and signing key to a node URI. It does not yet represent the richer human/intelligence/device delegation relationships. Certificate renewal needs a deliberate enrollment update; never auto-trust a changed certificate.

TLS encrypts this direct link. A relay would terminate that link and could inspect plaintext, so this profile must not be represented as private multi-hop delivery. End-to-end recipient encryption is a required next layer before relay use.

## Installed service entry point

`python -m fieldlight_mesh.secure_node --config /absolute/path/node.json serve` starts only the secure profile. `send /absolute/path/message.json` uses the enrolled peer endpoint and requires a retained stable message ID. The configuration names an existing identity home, explicit listen address/port, TLS certificate/key/CA files, and a `peers` map with each URI's `public_key`, `certificate_sha256`, `host`, `port`, and `server_hostname`. Changing a trust map requires service restart. There is no discovery-driven enrollment or automatic resend. Do not confuse this entry point with the legacy CLI.

## Reproduce local checks

Use Python with `ssl.HAS_TLSv1_3` true and the project's development dependencies installed. From `04_infrastructure/mesh`:

```sh
python -m pytest -q
```

On the inspected Mac, `.venv-secure/bin/python -m pytest -q` uses the separately prepared Python 3.12 environment. Tests generate temporary test-only credentials, use loopback sockets, and retain inboxes across server reconstruction. No live identities, running nodes, external endpoints or firewall settings are changed.

Implementation references: [Python SSLContext](https://docs.python.org/3/library/ssl.html#ssl.SSLContext) and [cryptography Ed25519](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/). The [production delivery gates](PRODUCTION_NETWORK.md) govern what remains before a network release.
