# Anthropic computer-use / MCP tool surfaces

Canonical: https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool
(`https://docs.claude.com/en/docs/build-with-claude/computer-use` redirects here).

`computer_toolset_20260801` is a nameless Anthropic-defined **client** toolset:
no beta header, 17 member tools (`screenshot`, `zoom`, `left_click`,
`right_click`, `middle_click`, `double_click`, `triple_click`,
`left_click_drag`, `mouse_move`, `left_mouse_down`, `left_mouse_up`,
`cursor_position`, `scroll`, `type`, `key`, `hold_key`, `wait`). Calls arrive as
`tool_use.name` with `toolset_name: "computer"` and no `input.action`; every
`tool_result` must echo `toolset_name`. Execute blocks in order and stop at the
first failure ("Not executed: an earlier computer action in this turn failed.").
Only text/image result content. Screenshots are in screenshot pixels and the API
does not downscale for you (high-res tier: 2576 px long edge / 4784 visual
tokens). `configs` can disable/defer_loading members; `allowed_callers:
["direct"]` only; cannot coexist with `computer_20251124` or a tool named
`computer`; not available in Managed Agents; ZDR eligible.

Legacy `computer_20251124` needs `anthropic-beta: computer-use-2025-11-24`, one
`computer` tool with `input.action` and display parameters; newer models
(Opus 5.5, Sonnet 5.5, Fable/Mythos 5.2, Haiku 5.5) reject the dated tool
with a 400.

MCP connector (beta `mcp-client-2025-11-20`):
`mcp_servers: [{type:"url", url, name, authorization_token}]` **plus**
`tools: [{type:"mcp_toolset", mcp_server_name:<name>}]`; each server referenced
by exactly one toolset. `mcp-client-2026-09-15` adds pinned tool lists.
ZDR not eligible; MCP tunnels are first-party Helm/Compose deployments for
private servers.

**Implication for us**: client-defined tools and these toolsets are just
declarations in `POST /v1/messages`, so they work through Aleph's `/anthropic`
only if the upstream model/endpoint understands them; local Aleph models will
not emit trained `computer_toolset_20260801` calls. Our own MCP tools
(`desktop.*`, `browser.*`) are therefore the contract; first-party toolsets are
reserved for the gated external frontier route.
