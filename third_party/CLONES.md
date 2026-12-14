# Pinned clones

Only the v1 shortlist lives here, each as a **shallow, HTTPS clone** made by
`jobs/clone_refs.sbatch` (job 2980919, 2026-12-12, 37 s, COMPLETED). All eight
clones succeeded through the compute-node Squid proxy. HEADs below are pinned
from that job's `OK` lines; ~400 MiB total. Everything else is gather-only in
`REFERENCES.md`.

| Directory | Upstream | License | HEAD (pinned) | Why |
|---|---|---|---|---|
| computer-use-linux | agent-sh/computer-use-linux | MIT (`LICENSE`) | `6a1dc07cf4db7671fa40188cdd768ef6c5967b2d` | desktop MCP sidecar (not installed yet) |
| mcp-vnc | hrrrsn/mcp-vnc | MIT (`LICENSE`) | `1681419a0a04051cf9d167d763d374c1c6111f81` | zero-change RFB prototype |
| playwright-mcp | microsoft/playwright-mcp | Apache-2.0 (`LICENSE`) | `0b105c561e9838fb4532d98804ac7da85c4bf345` | browser CDP sidecar |
| OpenAgentFleet | BryantVanOrden/OpenAgentFleet | MIT (`LICENSE`) | `961d7a0666cd1798202c77436c50e66d3fdf1879` | UX/takeover template |
| ood-api | Sweet-and-Fizzy/ood-api | MIT (`LICENSE`) | `ba0b1d27b8d715371624c0e347c17478f6b2fe88` | job-side OOD plumbing reference |
| OSWorld | xlang-ai/OSWorld | Apache-2.0 (`LICENSE`) | `10f830d8af0557c72c4a43b7a8a9e49fce09e3cd` | task/eval schema only |
| semantic-conventions-genai | open-telemetry/semantic-conventions-genai | Apache-2.0 (`LICENSE`) | `203e363943bd35b0f1d32cc9ba8bc17bb64b181d` | trace schema |
| claude-quickstarts | anthropics/claude-quickstarts | MIT (`LICENSE`) | `e8af19b80b483eb805b54e1559a3498a32006535` | computer-use-demo recipe |

Rule: never modify these clones in place; adapter code goes into `mcp/`,
`desktop/`, `agent/` and `router/` in the project. Do not commit any `.env`,
token, or key material from a clone.
