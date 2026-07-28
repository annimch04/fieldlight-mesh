# Fieldlight Mesh Runtime

Fieldlight Mesh includes a peer-facing macOS application and an operator CLI over the same local-first SIL runtime.

- Public implementation review: [Fieldlight Mesh: What Works, What Doesn't Yet, and What Comes Next](https://fieldlight.com/writing/fieldlight-mesh-what-works-what-doesnt-yet-and-what-comes-next/)
- Peer install: `docs/PEER_INSTALL_MACOS.md`
- Astra and peer acceptance test: `docs/MAC_ALPHA_RUNBOOK.md`
- Identity and signatures: `docs/IDENTITY_AND_SIGNATURES.md`
- Town Square signed public wall alpha: `docs/TOWN_SQUARE.md`
- Build the macOS app: `scripts/build_macos_app.sh`
- Mobile Edge Node technical profile: `docs/MOBILE_EDGE_NODE.md`
- Supra Phase 1 build runbook: `docs/SUPRA_PHASE1_RUNBOOK.md`
- Trusted Bridge Protocol: `docs/TRUSTED_BRIDGE_PROTOCOL.md`

Town Square posts are signed with local Ed25519 identities. Transport still sends plaintext YAML over TCP. Use it only on a trusted LAN or inside a trusted encrypted network such as Tailscale.

The Supra Mobile Edge Node Phase 1 runtime adds a local SQLite event store, bookmark API, VIOFO media-reference ingest, review-gated sync manifests, and a lightweight iPad cockpit served from the Raspberry Pi.

Trusted bridges let hosted or remote systems provide capability without becoming the source of authority. Local identity, grant scope, consent, revocation, and audit remain with the Fieldlight node.
