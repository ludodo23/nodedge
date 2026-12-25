# Remote execution decision for M5

**Decision for #39 — no-go for a remote backend in this release.** There is no network listener. The local process backend assumes both endpoints and their installed plugins are trusted. Its Python multiprocessing transport serializes Python objects and must never be exposed to a network client.

## Threats and requirements for reconsideration

| Exposure | Required control before a prototype |
|---|---|
| A stolen session issues commands or reads another user's data | Mutually authenticated TLS endpoints, short-lived caller credentials and server-side authorization per run, action and artifact |
| A project requests unauthorized code or server paths | Data-only versioned schema, strict size and type checks, server-approved plugin inventory and opaque artifact IDs |
| Retries reorder lifecycle commands or duplicate a run | Authenticated run ownership, command IDs, monotonic sequence numbers, idempotent retries and explicit state reconciliation |
| Slow clients, abandoned workers and large jobs exhaust resources | Per-tenant limits on CPU, memory, storage, time and queue depth, cancellation deadlines and expiring leases |
| Worker code can access host files or secrets | Low-privilege isolated execution, restricted filesystem and network access, no inherited client credentials |
| Telemetry or results leak across tenants | Encrypted transport and storage, scoped downloads, retention limits, redacted logs and audited access |

A future service may use a typed RPC protocol over TLS with separately authorized artifact storage. It needs a deployment owner, identity provider, data classification and isolation policy. Before enabling network access, test authorization failures, replayed commands, cancellation during disconnect, bounded resource use and tenant isolation. A local worker process alone does not meet those requirements.
