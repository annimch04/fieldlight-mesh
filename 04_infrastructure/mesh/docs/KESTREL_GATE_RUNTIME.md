# Kestrel Gate Runtime

Status: Phase 1 runtime scaffold

Kestrel Gate is the preflight security layer for Fieldlight agent and script activity.

It does not replace mesh routing, Consent Gate, or Sanctum authority. It sits before them and asks whether a proposed action should be allowed to touch the system at all.

## Role

Kestrel Gate protects the user before delegated power becomes action.

## Trusted Bridge Preflight

Trusted bridge actions should pass through Kestrel Gate before they expose memory, touch files, call networks, mutate repositories, sync data, or publish artifacts.

Kestrel Gate does not make hosted systems authoritative. It evaluates whether a scoped local grant should be allowed to become action.

For Phase 1, trusted bridge actions should default to `warn + ask` unless the local grant explicitly permits the action class.

See `TRUSTED_BRIDGE_PROTOCOL.md`.

Phase 1 focuses on:

- agent/script execution
- repo or file mutation by tools
- network-touching commands
- dependency/package changes
- public export or sync actions

This is not a full antivirus, EDR, or all-system monitor. It is a local-first preflight and audit layer for the work surfaces where agentic action happens first.

## Runtime Flow

1. A tool, agent, script, or human creates a preflight request.
2. Kestrel Gate records the request in a local SQLite audit store.
3. The request receives risk flags and a `warn_and_ask` recommendation.
4. A human decision is attached: `allow`, `deny`, `allow_once`, or `allow_with_scope`.
5. The event can be exported as a mesh-compatible SIL message for trusted sync or review.

## Storage

By default the CLI stores Kestrel Gate state under:

```text
<FIELDLIGHT_HOME>/kestrel_gate/kestrel_gate.sqlite3
```

The store is local-first. It is an audit record for delegated action, not surveillance of the person.

## CLI

Initialize the local audit store:

```bash
fieldlight-mesh kestrel-gate init
```

Create a preflight request:

```bash
fieldlight-mesh kestrel-gate preflight \
  --actor codex \
  --action-type agent_script \
  --command "pytest" \
  --resources tests/test_runtime.py
```

Record a decision:

```bash
fieldlight-mesh kestrel-gate decision kestrel-example-id \
  --decision allow_once \
  --decided-by human
```

Export as a mesh-compatible message:

```bash
fieldlight-mesh kestrel-gate preflight \
  --actor cursor \
  --action-type file_mutation \
  --resources docs/private-plan.md \
  --as-message
```

## Risk Flags

The initial classifier is intentionally simple and inspectable.

It can flag:

- unknown actor
- unknown action type
- network access
- package changes
- repo or file mutation
- protected paths
- public export
- extraction-like behavior

These rules are expected to evolve through private incident analysis and field testing.

## Breach Log Use

Raw breach logs must not be committed to the public repo.

The correct workflow is:

1. Analyze private logs locally.
2. Identify unknown incoming connections and behavior patterns.
3. Map touched resources and possible extraction behavior.
4. Redact sensitive details.
5. Convert findings into generic rules, synthetic examples, and tests.

Kestrel Gate learns from incidents as structure, not as exposed evidence.

## macOS Companion

The future macOS companion should be a user-facing surface over the same core:

- menu bar status
- approve/deny prompts
- recent preflight events
- trusted tool list
- Codex/Cursor/terminal adapters
- local notification flow

The macOS surface should not become a second source of truth. The local Kestrel Gate store remains canonical for Phase 1.
