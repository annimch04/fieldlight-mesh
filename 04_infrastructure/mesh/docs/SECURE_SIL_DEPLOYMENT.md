# Secure SIL deployment acceptance — 27 November 2026

The first secure direct profile is installed as separate user services on **Astra (macOS)** and **Lemur (Debian 13)**. Messages crossed the actual LAN using TLS 1.3 with mutual certificate verification, pinned transport certificates and enrolled Ed25519 signing identities. SSH was used to install and operate the test, not to carry the SIL messages.

Astra's existing signing identity was preserved. A new Ed25519 identity was initialized for Lemur's established node URI in its previously absent installed-state directory; historical GPG records and the original source checkout were not replaced. Transport private keys were generated on their respective machines. A locally held transport CA signed their certificate requests. This establishes a two-node enrollment under one operator, not a federated owner/agent credential system. Certificates expire after 90 days and require deliberate renewal and updated pins.

## Observed results

- A message in each direction returned a verified `202 message_received` with `storage: stored`.
- Each service was independently restarted. Retrying the same message returned `storage: duplicate`.
- The Lemur receiver was stopped. A new message failed to connect and remained in a local file. After the receiver restarted, manually resending that same file succeeded; another retry was a duplicate.
- Altering content while reusing an existing message ID returned a signed `409 message_id_conflict`.
- Astra retained one unique synthetic acceptance message; Lemur retained two. Original request signatures were verified again from each durable inbox.
- The existing Mella worker and Lemur conversation services remained active.
- **47 automated tests passed** on the Mac, including configuration identity checks and the operational sender.

The initial Lemur-to-Astra TLS handshake timed out because the modern Python runtime was not allowed by the Mac application firewall. After operator-authenticated admission of that runtime, the return path passed. The firewall remained enabled. There was no plaintext fallback.

## Operational boundary

The secure services bind each machine's current LAN address. Astra uses port 7751. Lemur uses the already allowed and unused port 4001; this is an explicit deployment choice, not libp2p transport. A future libp2p listener must use a different port or deliberately migrate this service. No router forwarding or public endpoint was created. Address changes require an explicit configuration update.

Astra runs through a LaunchAgent and Lemur through a systemd user unit. Installed source is a dated release copy, separate from the old Mesh checkout and existing Mella services. The Mac service uses the separately prepared TLS-capable Python environment. The services do not yet constitute a supported general installer or unattended encrypted-disk boot solution.

The private deployment receipt retains verified response bodies and precise test results in the owner's Fieldlight Mesh working home. A verified response body is not a retained raw signed-receipt envelope; portable sender-side receipt retention remains work for the outbox implementation.

## Still open

This test did not cut Wi-Fi, power off either computer, exercise automatic resend, test a third-node relay or connect independent external networks. It did not migrate Mella's live conversation from SSH to SIL, enable public Town Square, or close signed delegated authority and key-lifecycle requirements. These remain explicit [production delivery gates](PRODUCTION_NETWORK.md).
