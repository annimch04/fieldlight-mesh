# Trusted Bridge Protocol

Status: protocol draft 0.1  
Created: July 2026

Fieldlight Mesh treats a trusted bridge as an external capability provider authorized to act under local authority.

A trusted bridge may be powerful.

It is not sovereign.

The local node remains the source of identity, memory, consent, grant scope, revocation, and audit state.

## Why This Exists

Fieldlight Mesh already supports local identity, message routing, ingress validation, Kestrel Gate preflight, and local-first governance.

The trusted bridge protocol names the missing runtime relationship:

> hosted AI systems can act outward on behalf of a local node without becoming the authority over that node.

This is the constitutional inversion.

The cloud model is not the brain.

The cloud model is the ambassador.

The public constitutional argument for this relationship is Fieldlight Institute Publication No. 02, [Local Authority, External Capability: Why Local AI Doesn't Mean Anti-Cloud](https://fieldlight.com/writing/local-authority-external-capability-why-local-ai-doesnt-mean-anti-cloud/).

## Definition

A trusted bridge is a remote or hosted execution environment that receives a scoped delegation grant from a local Fieldlight authority and performs work on behalf of that authority.

Examples:

- Codex acting in a GitHub repository
- ChatGPT receiving selected memory/context for analysis
- OpenAI-hosted models performing reasoning or drafting
- a collaborator-hosted model such as a safe-hosted Qwen instance
- a remote service allowed to call an external API or publish a result

A trusted bridge differs from a peer node.

A peer node participates in the mesh as another identity-bearing node.

A trusted bridge acts as delegated capability for a local authority.

## Authority Path

```text
Human
  |
Local Fieldlight authority / Sanctum
  |
Signed trusted bridge grant
  |
Kestrel Gate preflight
  |
Trusted bridge execution environment
  |
Result + audit trace returns to local record
```

## Design Rule

Authority remains local.

Capability may be delegated outward.

Every trusted bridge action should be able to answer:

- Who authorized this?
- Which local node issued the grant?
- Which bridge received the grant?
- What resources were in scope?
- What resources were forbidden?
- What tools were permitted?
- What memory/context was exposed?
- What left the local system?
- What changed?
- What audit trace returned?

## Relationship To Existing Mesh Layers

### Identity And Signatures

Local identity proves the node and signs the grant.

Bridge identity proves the external delegate named in the grant.

The grant is invalid if either identity cannot be verified.

### Kestrel Gate

Kestrel Gate evaluates the proposed bridge action before execution.

For Phase 1, trusted bridge actions should be treated as high-visibility preflight requests because they may touch network, external services, repo mutation, publication, or memory exposure.

### Consent Gate

Consent Gate proves intentional invocation.

A trusted bridge grant should reference consent state where available, but the grant is the authority object that scopes the bridge.

### Ingress Contract

SIL ingress validates received messages.

Trusted bridge grants describe locally initiated external delegation. If a bridge returns a SIL message, the normal ingress rules still apply.

### Digital Self Architecture

The bridge may receive only the projection of the digital self that the local grant permits.

The private self does not become platform context by default.

## Trusted Bridge Grant

A trusted bridge grant is a signed, scoped authority object.

It should include:

- `grant_id`
- `grant_type`
- `grantor`
- `granting_node`
- `bridge`
- `purpose`
- `scope`
- `permissions`
- `prohibitions`
- `memory_exposure`
- `network_policy`
- `retention_policy`
- `expires_at` or `expires_on_condition`
- `revocation`
- `audit_requirements`
- `signature`

See `config/trusted_bridge_grant.schema.yml`.

## Permission Classes

Suggested bridge permission classes:

- `read_context`
- `summarize`
- `draft`
- `edit_files`
- `run_tests`
- `inspect_repo`
- `commit_changes`
- `push_changes`
- `call_remote_api`
- `publish_public_artifact`
- `access_selected_memory`
- `export_scrubbed_context`

Permissions should be granted explicitly.

No permission should be inferred from tool availability alone.

## Prohibitions

Suggested default prohibitions:

- no access to private memory unless explicitly scoped
- no publication without explicit publication permission
- no credential access
- no financial action
- no hidden retention
- no expansion of authority
- no reuse of context outside the grant
- no silent third-party forwarding

## Audit Event

A bridge action should return or generate a local audit event containing:

```yaml
event_type: trusted_bridge_action
grant_id: flgrant-example
bridge_id: bridge://openai/codex
local_node: mesh://fieldlight.anni.lemur
action: inspect_repo
result: completed
resources_touched:
  - docs/TRUSTED_BRIDGE_PROTOCOL.md
network_touched: true
memory_exposed: none
publication_state: not_published
audit_returned_at: 2026-07-06T00:00:00Z
```

## Phase 1 Implementation Stance

Phase 1 should stay conservative:

- document grant shape
- add examples
- route bridge actions through Kestrel Gate preflight where possible
- log bridge audit events locally
- do not expose raw private memory
- do not treat hosted model sessions as durable authority

Runtime enforcement can come after the grant schema stabilizes.
