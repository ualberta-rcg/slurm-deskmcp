# Grok Bot — design spec, not a dependency

Sources: https://docs.grok.com/grok-bot/overview ,
https://grok.com/news/introducing-grok-bot , https://grok.com/marketplace
(verified 2026-12-12).

Closed product (announced 2026-08-11, beta). "An agent with access to a real
computer in the cloud": one Firecracker microVM per user running Debian in the
US, with browser/filesystem/terminal. All bots share the VM but each has its own
X display. A "computer preview" offers **"Take control"** for SSO, passkeys and
CAPTCHAs. Skills/routines are learned by "Teach a task" (~10-min capture).

Architecture choices worth copying:

- **Connector/MCP-first over clicking**; MCP stdio/HTTP/SSE + OAuth 2.1.
- Auto Review approvals, network allowlists, Vault credential injection,
  audit logs. "A Bot has no account or credentials of its own"; "every action
  traces back to you".
- "Only your own messages count as instructions" reduces but does not
  eliminate prompt injection.
- Inference hooks are **policy verdicts only** — cannot route to a customer
  model. Deployment docs: no self-managed/on-prem, "custom images and
  customer-hosted machines aren't offered", "no image for you to pin or
  supply"; US-only data residency at top tier. X Subscription
  Premium/Super/Ultra, weekly usage pool, 7-day trial; 94 marketplace bots.

Why unusable here: research data cannot leave the cluster, no custom images,
US-only residency, no open-source license. Use the docs as the checklist for
our own job-based implementation (per-agent display, takeover, skills capture,
approval gates, allowlists, audit trail).
