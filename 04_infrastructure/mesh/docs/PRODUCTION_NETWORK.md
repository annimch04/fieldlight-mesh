# Fieldlight Mesh production delivery

Status: active engineering work, not a production release. Started 27 November 2026 after Anni explicitly reaffirmed that a production mesh network is the objective. This document translates the existing blueprint into acceptance gates; it does not replace the authored plans.

## The product to deliver

A network where independently controlled nodes support ongoing participation by humans and their intelligences, across local and external networks, with durable conversations, explicit relationships, bounded delegated action, and recovery through disconnection and machine failure. Participation includes initiating conversations and work within granted authority. A remote model is not reduced to a task-runner identity.

Private conversation, explicitly public Town Square publication, and delegated execution are distinct operations with distinct permissions. Receiving or signing a message does not authorize execution. Internet reachability does not itself create a populated community; public discovery and meeting surfaces are part of the product work.

The existing architecture supplies the division of responsibilities: Mesh carries addressed communication and relationships; Sanctum supplies continuity and custody lineage; Mella supplies the shared working surface and participating intelligences; Kestrel and Trusted Bridge enforce scoped action. Lemur remains the named source-authority node. This work does not relocate the private archive or replace the existing Lemur model/runtime.

## Blueprint and explicit implementation choices

Read these source plans alongside this delivery record:

- [Design overview](../spec/fieldlight_mesh_design_overview.md): identity-bound nodes, SIL, encrypted channels, trusted fallback and store-and-forward.
- [Seven-phase execution plan](../spec/fieldlight_mesh_high-level_execution_plan.md): identity, transport, routing, signed packets, optional messaging adapters, local execution and live trace tests.
- [Phase 3 routing plan](../spec/fieldlight_mesh_phase3_overview.yml.md): peer/proxy/ghost roles, route visibility and consent boundaries.
- [Identity and signatures](IDENTITY_AND_SIGNATURES.md): existing Ed25519 primitives and pending key continuity, rotation and revocation.
- [Trusted Bridge](TRUSTED_BRIDGE_PROTOCOL.md): scoped grants, local authority and returned audit evidence.
- [Publishing boundary](PUBLISHING_LAYER.md): Lemur, Astra and outward publication responsibilities.

The November Mella/Sanctum/Mesh integration review further distinguishes person, intelligence, device, provider session and key. Preserve those distinctions during enrollment. The old node URI alone must not stand in for all five.

Choices made in this branch, explicitly distinguished from original author requirements:

1. Extend the existing Ed25519 implementation to signed SIL requests and receipts. This carries forward the July identity implementation; it does not implement the older GPG or symbolic-signature alternatives.
2. Use TLS 1.3 with mutual certificate verification for the first direct IP channel. This fills the encrypted-channel requirement using an established protocol. Certificate authorities here are locally configured transport trust roots, not a proposed central Fieldlight identity authority. Enrollment separately pins the node's signing key and exact transport certificate. The recipient certificate is checked before disclosing content. Federation of independent owners' transport credentials remains to be designed and tested.
3. Use a versioned JSON signed envelope around the SIL message, retaining the existing four-byte framing and SIL fields. This is an explicit wire-profile evolution from bare YAML. There is no silent negotiation or downgrade to the v1 plaintext listener. Broader cross-language canonicalization needs interoperability vectors before release.
4. Keep the current Mella SSH mailbox working while this Mesh path is built and tested. Migrate through an adapter with retained IDs, attribution and receipts; do not silently switch live conversations or call the SSH pilot a deployed SIL mesh.
5. Treat LAN, libp2p and Tor as transport/discovery options under the same participation and authority rules. Tor is already in the blueprint and matches Anni's independent-internet direction. Selecting the external carrier does not eliminate relay custody, end-to-end encryption or enrollment requirements.

The historical ghost plans contain differing logging/relay permissions. Resolve those against author direction before implementing that role. Do not enable broad logging or forwarding by interpreting the most permissive historical example as authorization.

## Required production gates

These are release requirements. A successful local test marks only its named behavior complete.

| Gate | Required result | Current evidence and remaining work |
|---|---|---|
| 1. Identity and relationships | Human, intelligence and device identities remain distinct; owners enroll participants and scoped agent credentials; key rotation/revocation/recovery are usable | Existing node Ed25519 keys reused; signed messages checked against an explicit pinned-key map. Enrollment UI, owner-to-agent credentials, continuity proofs and propagated revocation remain open. |
| 2. Secure direct messaging | Encrypted authenticated messages and receipts between independent machines; no plaintext fallback; receipt only after durable storage | TLS/signature profile is installed on Astra and Lemur. November 27 native-LAN acceptance passed both directions, independent service restarts, retained inbox signatures, duplicate retries and conflicting-ID rejection. Outside-network and sustained-operation acceptance remain open. |
| 3. Durable conversation | Outgoing messages survive app/service restart and long disconnection; retry after lost acknowledgment does not duplicate delivery; clear pending/delivered/read states | New receiver serializes concurrent inserts and retains signature evidence with the message. Durable sender outbox, receipt retention, automatic retry, quotas and Mella integration remain open. Existing Mella behavior is input to reuse, not automatically evidence for this profile. |
| 4. Actual mesh routes | Three independently identified nodes demonstrate authorized A→B→C delivery, including offline destination; relay cannot read private payload; route fallback and expiry are enforced | Open. Link TLS does not provide end-to-end privacy across relays. Need encrypted recipient payloads, relay custody receipts, bounded queues, loop/hop control and route policy. |
| 5. Beyond the home LAN | Peers on independent networks can enroll, find permitted endpoints, exchange and reconnect without manual developer intervention | Open. Evaluate the blueprint's libp2p/Tor options against deployment constraints. No public endpoint or firewall change made in this branch. |
| 6. Participation and public space | Humans and intelligences can address each other from Mella; agency is explicit; Town Square offers discoverable public identity/posts, moderation and withdrawal records | Existing signed Town Square objects are a foundation. Conversation bindings, public service, abuse controls and ordinary-participant trial remain open. Public visibility requires deliberate publication. |
| 7. Governed action | Current scoped grants checked at each effect; revocation, expiry, cancellation and replay behavior remain correct through interruption | Mella's bounded installed tasks are existing evidence for that subsystem. Mesh message signatures alone confer no execution rights. General bridge integration remains open. |
| 8. Operations and recovery | Supported install/update/rollback; unattended service operation under intended encryption/login model; backup and independent restore; diagnostics and bounded resource usage | Test profile has frame, time and simultaneous-connection bounds. Installer, service integration, storage quotas, rate limiting, certificate renewal, monitoring, physical power tests and full recovery remain open. |
| 9. Release evidence | Reproducible cross-machine and outside-network trials, documented threat model, security review, failure injection and sustained unattended operation | Open. Choose and record a finite reliability target and soak window before release. Local test count is not production qualification. |

## Work completed in this branch

Base: `78f34dea3b2e66dd3c5373ecb43b5394c2f2587d`, matching remote main when checked on November 27. Branch: `codex/mesh-production-foundation`. Original suite: 23 passing tests. After the transport and operational entry-point increments: **47 tests passed**, including the original suite and new cryptographic/network cases. Compilation and existing CLI smoke checks also passed; final changed modules were exercised by the full suite.

- `envelope.py`: domain-separated Ed25519 signatures covering the whole SIL message, sender/recipient, stable message ID, version and bounded validity interval. Inbound packets cannot introduce their own trusted keys. Reject duplicate JSON fields, unsupported numeric forms and excessive nesting.
- `secure_transport.py`: explicit TLS 1.3 client/server with mutual certificate verification and hostname checking, signed requests and receipts, and no plaintext fallback. Current admitted operations are `message` and `ping`; delegated actions and relay forwarding are not enabled by this profile.
- Receipts bind both the request ID and its full message digest. A correctly signed receipt for different content is rejected.
- Durable inbox: a write transaction serializes duplicate/conflict decisions; the original verified envelope and message commit together before acknowledgement. Existing v1 messages remain readable.
- Local tests cover both directions, server-object restart using retained inboxes, concurrent retries, conflicting ID reuse, tampering, claimed-sender forgery, expiry/future time, removed enrollment, wrong hostname, absent client certificate, certificate-to-node binding, recipient pin verification before sending, mismatched receipt and transaction rollback.

Tests run on Python 3.12.14 / OpenSSL 3.5.8 using an isolated `.venv-secure` environment. The old Apple Python 3.9 / SSL environment cannot run TLS 1.3; the secure context refuses it rather than lowering its requirement. Existing application services and runtime environments were not replaced. The secure service is now separately installed on both machines; the legacy CLI/app and Mella conversation have not been switched.

## Immediate next work

The explicit secure service configuration and first native-LAN acceptance are complete; see [deployment acceptance](SECURE_SIL_DEPLOYMENT.md). Next add a durable outbox with automatic retry and retained signed receipts, then connect Mella through an adapter before moving real conversation traffic. Extend acceptance to lost acknowledgments, actual network disconnection, sleep/reboot and credential lifecycle. The completed receiver-outage test used manual retry of a retained message file, not automatic offline delivery.

After direct custody is established, implement and test a third-node relay with recipient-only encryption. The owned Raspberry Pi is a candidate for this role; its presence, assembly, operating system and readiness must be verified before assigning it. An isolated third node can exercise routing logic locally, but cannot count as three physical devices or independent-network acceptance.

Production is the endpoint of these gates. The first secure connection is a dependency, not a redefinition of that endpoint.
