# Reference catalog — agent desktop system

**The gather artifact.** Everything we found that is relevant, including projects
we deliberately did *not* clone. Verified 2026-12-12 from primary docs, GitHub
REST metadata, PyPI, and read-only local inspection. Stars/pushed_at come from
the GitHub API; a blank cell means that fact was not verified this session.
"Clone" means actually vendored into `third_party/` (pinned in
`third_party/CLONES.md`); "gather" means cited here (and often in
`references/`) as prior art or an API contract; "local" means already present
on Vulcan under `/scratch/rahimk/repos/` or `/project/aip-rahimk/`.

Rule of thumb from the landscape: **no project wires computer use into a Slurm
job or an OOD batch-connect desktop.** That is the gap this system fills.

For v2's adopt/adapt/reject decisions (verified vs gather-only, with one-line
file mappings), see `references/competitor-patterns.md`; the staged-sidecar view
is `mcp/sidecars.md`. Those extend these rows rather than repeating them.

## 1. Desktop / computer-use control (the core)

| Project | URL | License / status | Why / what we'd reuse | Clone | Verified notes / risks |
|---|---|---|---|---|---|
| agent-sh/computer-use-linux | https://github.com/agent-sh/computer-use-linux | MIT; Rust; ~1025★; pushed 2026-12-09 | **Best fit.** MCP stdio + HTTP `/mcp`, AT-SPI accessibility trees, X11 xdotool/XTEST + EWMH (`wmctrl`/`xprop`), generic X11/XFCE, `doctor`, opt-in shell flag, Selkies container guide, Claude Code plugin/skill | **yes** | `git ls-remote` HEAD `6a1dc07cf4db`. Stdio: `computer-use-linux mcp` (only argument); HTTP: `computer-use-linux mcp --listen 127.0.0.1:5200` with `COMPUTER_USE_LINUX_MCP_TOKEN_FILE`; `doctor \| jq .readiness`; `COMPUTER_USE_LINUX_SCREENSHOT_BACKEND=x11`; `COMPUTER_USE_LINUX_ENABLE_SHELL=0`. Release binaries `v0.7.67` + `.sha256`, `cargo install computer-use-linux`, or `npm install -g @avifen/computer-use-linux`; `./install.sh` needs apt/sudo/systemd -> don't use |
| hrrrsn/mcp-vnc | https://github.com/hrrrsn/mcp-vnc | MIT; ~63★ | 6 RFB tools via `VNC_HOST/PORT/PASSWORD` -> zero-change prototype against an Xvnc display | **yes** | HEAD `1681419a0a04`; exact 6 tool names UNVERIFIED until `tools/list` |
| BryantVanOrden/OpenAgentFleet | https://github.com/BryantVanOrden/OpenAgentFleet | MIT; Go/React; ~2★; pushed 2026-09-25 | Best UX template: Xvfb + AT-SPI + x11vnc + noVNC + `agentd`, WebP frame + a11y tree + Set-of-Marks, SKILL.md learning, takeover / ask-a-human | **yes** (template) | HEAD `961d7a0666cd`; small/young project, read as patterns |
| Sweet-and-Fizzy/ood-api | https://github.com/Sweet-and-Fizzy/ood-api | MIT; OOD 4.2.5 + Slurm | Job-side plumbing solved: `/api/v1` + `/mcp` + stdio in user's PUN/uid, `ood://context` from `/etc/ood/config/agents.d/`, jobs/files/sessions/modules/quotas | **yes** (reference) | HEAD `ba0b1d27b8d7`; explicitly **"no graphical desktop or VNC control"**. No `slurmrestd` on Vulcan, so REST job submission path needs adaptation |
| MONTBRAIN/vadgr-computer-use | https://github.com/MONTBRAIN/vadgr-computer-use | Apache-2.0; v0.7.8 | 33 tiered tools: Chrome MV3 DOM + AT-SPI + pixels, X11 `mss` + XTEST — good tiering reference | gather | Needs `pkexec install-deps` (privileged) -> unsuitable as-is |
| anthropic computer-use-demo | https://github.com/anthropics/claude-quickstarts/tree/main/computer-use-demo | quickstart | X11 + VNC container recipe: ports 5900/6080/8080/8501, Xvfb/Mutter/Tint2, `loop.py`, `computer_use_demo/tools`, `computer_toolset_20260801` | gather (recipe) | `ghcr.io/anthropics/anthropic-quickstarts:computer-use-demo-latest`; single-session, no MCP; weakly separated services, Docker-specific `-p`/`-v`/`-e` |
| bytebot-ai/bytebot | https://github.com/bytebot-ai/bytebot | Apache-2.0; 11,091★; **archived** 2025-09-12 | Containerized agent desktop prior art | gather | Archived, do not build on |
| trycua/cua | https://github.com/trycua/cua | FSL-1.1-MIT on app binaries; 35,531★ | Large CUA ecosystem | gather | No VNC/X11/Slurm support; license is not permissive OSS |
| xlang-ai/OpenCUA | https://github.com/xlang-ai/OpenCUA | MIT | Open computer-use models 7B/32B/72B for local grounding; 72B scores 45.0 OSWorld-Verified @100 steps | gather | Candidate for a later local VLM on a GPU shard; weights via proxy UNVERIFIED |
| UI-TARS-desktop | https://github.com/TARS-AI/UI-TARS-desktop | archived | Earlier agent-desktop UI | gather | Archived |
| OSC ondemand / ood_core | https://github.com/OSC/ondemand | OOD 4.2.0 | `ood_core/vnc.rb` template: TurboVNC/Xvnc, one-time VNC passwords + view-only `spassword`, `connection.yml`, websockify `--heartbeat=30`, noVNC 1.3.0, password in URL fragment | gather | **No documented co-control/takeover primitive**; never include `view.html.erb` for VNC apps; zero MCP hits upstream; PR #5646 "add some policy language for AI agents" merged 2026-08-04 |
| Grok Bot (xAI) | https://docs.grok.com/grok-bot/overview , https://grok.com/news/introducing-grok-bot , https://grok.com/marketplace | Closed, announced 2026-08-11, beta | **Design spec**: per-user Firecracker microVM (Debian, US), one X display per bot, "computer preview" + "Take control" for SSO/passkeys/CAPTCHAs, skills/routines via "Teach a task" capture, connector/MCP-first over clicking, MCP stdio/HTTP/SSE + OAuth 2.1, Auto Review approvals, network allowlists, Vault credential injection, audit logs, "A Bot has no account or credentials of its own", "every action traces back to you" | gather (docs) | No self-managed/on-prem, "custom images and customer-hosted machines aren't offered", US-only residency; 94 marketplace bots; inference hooks are policy verdicts only (cannot route to customer model); "Only your own messages count as instructions" reduces but does not eliminate prompt injection |

## 2. Browser automation

| Project | URL | License / status | Why / what we'd reuse | Clone | Verified notes / risks |
|---|---|---|---|---|---|
| microsoft/playwright-mcp | https://github.com/microsoft/playwright-mcp | Apache-2.0; TS; 40,950★; pushed 2026-12-11 | Headed by default (ideal for Xvfb), `--cdp-endpoint` attaches to our Chrome, `--port` for HTTP `/mcp`, `--config` with `browser`/`capabilities`/`snapshot` | **yes** | HEAD `0b105c561e98`; stdio by default at `http://localhost:8931/mcp` with `--port`; `--no-sandbox`, `--executable-path`, `--user-data-dir`, `--isolated`; Docker image is headless-only -> build/pull our own |
| vercel-labs/agent-browser | https://github.com/vercel-labs/agent-browser | Apache-2.0; Rust; 56,165★; pushed 2026-12-12 | CDP daemon + CLI, `snapshot -i` returns `@e1` refs, `agent-browser mcp` stdio server, `agent-browser skills get core` version-matched skills; #2 skill on skills.sh | gather (alt) | Installs Chrome for Testing, headless by default; no verified headful/`--remote-debugging-port` flag in README |
| ChromeDevTools/chrome-devtools-mcp | https://github.com/ChromeDevTools/chrome-devtools-mcp | Apache-2.0; TS; 63,481★; pushed 2026-12-11 | npx MCP server, `--headless`, `--isolated`, `--slim`; separate guide for connecting to a running Chrome | gather | Exposes all browser content to MCP clients; `--browserUrl`/`--autoConnect` only in linked config guides |
| browser-use/browser-use | https://github.com/browser-use/browser-use | MIT; Python; 123,308★; pushed 2026-12-12 | Publishes a driver for the Claude browser toolset; stealth browser infrastructure | gather | Big dependency; driver pattern worth copying |
| Chrome remote debugging | https://chromedevtools.github.io/devtools-protocol/ , https://developer.chrome.com/docs/devtools/remote-debugging | spec / docs | `http://127.0.0.1:9222/json/version`, CDP endpoint for Playwright/agent-browser | gather | Official desktop launch flags UNVERIFIED; Android-focused docs only. Practical recipe: `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1 --user-data-dir=$SLURM_TMPDIR/chrome-profile`, loopback only |
| Anthropic browser-use SDK | https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk | beta docs | Driver subclass (`BetaAbstractBrowserToolset20260801`), SDK runs the loop, `url_policy`, file policy, `confirm` approval callable, egress-policy hooks, request interception | gather | Example CDP driver at `anthropics/claude-quickstarts/tree/main/browser-toolset`; toolset guides in `anthropic-sdk-python` (`computer-toolset.md`, `browser-toolset.md`) |

## 3. Multi-model / agent harnesses / swarm

| Project | URL | License / status | Why / what we'd reuse | Clone | Verified notes / risks |
|---|---|---|---|---|---|
| ualberta-rcg/aleph | /scratch/rahimk/repos/aleph ; https://github.com/ualberta-rcg/aleph | local | `/v1` OpenAI-compatible, `/anthropic` Anthropic-compatible, `GET /v1/models?all=true`, science/vision endpoints; `gateway/app/gateway.py:1507` (`_model_entry`) is the capability registry spec | local | 193 cards; 16 tools-capable; `TYK_KEY` in `~/.aleph_tyk.env` = password; PoC/no SLA, scale-to-zero 503 |
| ualberta-rcg/deepthought | /scratch/rahimk/repos/deepthought | MIT; local | Permission-gated, Slurm/host-aware harness; OpenAI- AND Anthropic-compatible inference, workspace tools, skills, context management, resident sessions; automatic Aleph key discovery | local | MCP appears only in `deepthought-cli/docs/ROADMAP.md` (not implemented) |
| ualberta-rcg/drac-agent-skills | /scratch/rahimk/repos/drac-agent-skills | MIT; local | 3 core Alliance skills (CVMFS/Lmod, Lua auto-routed Slurm, docs) + 10 community science skills; login-node guardrails; backend templates | local | Install via `gh skill install ualberta-rcg/drac-agent-skills`; `skills/alliance-docs-rag/SKILL.md` wraps the docs RAG API |
| Alliance docs RAG API | https://docs-api.vulcan.alliancecan.ca/query | service | `POST {"question": ..., "top_n": 5}` -> `content`, `source`, `similarity`; credential-free on-cluster knowledge tool | adopt as MCP tool | Similarity > ~0.68 usually useful; see `/home/rahimk/.claude/skills.bak/alliance-docs/SKILL.md` |
| anthropics/claude-agent-sdk-python | https://github.com/anthropics/claude-agent-sdk-python | MIT; Python; 8,780★; pushed 2026-12-11 | Claude Code as a library: built-in tools, hooks, subagents, permissions, sessions, skills, plugins; MCP stdio/http/sse or in-process SDK servers | gather | Governed by Anthropic Commercial Terms, not OSS-license-free; `ANTHROPIC_BASE_URL` gateway caveats for tool search (`ENABLE_TOOL_SEARCH`), directly relevant to Aleph |
| openai/openai-agents-python | https://github.com/openai/openai-agents-python | MIT; 31,168★; pushed 2026-12-12 | Provider-neutral path for Aleph `/v1`: `AsyncOpenAI(base_url=...)`, `OpenAIChatCompletionsModel`, `set_default_openai_api("chat_completions")`, `MCPServerStdio/Sse/StreamableHttp`, tool filters + approvals + automatic MCP tracing | gather (candidate) | `set_tracing_disabled()` avoids 401s without an OpenAI platform key; `LitellmModel`, `MultiProvider` available |
| langchain-ai/langgraph | https://github.com/langchain-ai/langgraph | MIT; Python; 46,231★; pushed 2026-12-12 | Durable stateful graph orchestration; best fit for later swarm routing / checkpointed science workflows | gather | Docs https://docs.langchain.com/oss/python/langgraph/ |
| langchain-ai/langchain-mcp-adapters | https://github.com/langchain-ai/langchain-mcp-adapters | MIT; 3,637★; **archived** pushed 2026-09-16 | MCP adapter pattern | gather | Use maintained docs https://docs.langchain.com/oss/python/langchain/mcp instead |
| microsoft/agent-framework | https://github.com/microsoft/agent-framework | MIT; Python + .NET; 310★; pushed 2026-12-12 | Successor to AutoGen/Semantic Kernel for orchestration & deployment | gather | Very active, small community |
| microsoft/autogen | https://github.com/microsoft/autogen | CC-BY-4.0; 61,989★; **archived** 2026-11-12 | Multi-agent prior art | gather | Cite, do not build on |
| crewAIInc/crewAI | https://github.com/crewAIInc/crewAI | MIT; 61,785★ | Role-playing agent "crews" | gather | Custom-endpoint + MCP support not verified this session |
| camel-ai/camel | https://github.com/camel-ai/camel | Apache-2.0; 18,111★; pushed 2026-12-10 | Multi-agent scaling, large research codebase | gather | Custom-endpoint + MCP support not verified |
| Claude Agent SDK / MCP connector / tool runner | https://code.claude.com/docs/en/agent-sdk/overview , https://code.claude.com/docs/en/agent-sdk/mcp , https://platform.claude.com/docs/en/agents-and-tools/mcp-connector , https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-runner | first-party docs | `mcp_servers: [{type:url,...}]` + `tools: [{type:mcp_toolset,...}]` (beta `mcp-client-2025-11-20`), tool allowlisting/defer_loading, subagents, dynamic workflows | gather | MCP connector ZDR **not** eligible; server-side features a proxy cannot emulate; `mcp-client-2026-09-15` adds pinned tool lists |
| Anthropic computer-use tool | https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool | first-party docs | `computer_toolset_20260801` (nameless client toolset, no beta header, 17 member tools; `tool_result` must echo `toolset_name`; stop at first failed action), legacy `computer_20251124` | gather | Not available in Managed Agents; ZDR eligible; local Aleph models won't emit these calls; newer models 400 on the dated tool |
| MCP spec | https://modelcontextprotocol.io/docs/getting-started/intro | open standard | Host/client/server roles, tools/resources/prompts, stdio + Streamable HTTP, OAuth 2.1 in spec | gather | Site version 2026-07-28 |
| skills.sh | https://skills.sh | ecosystem | `npx skills add <owner/repo>`, packs `https://skills.sh/p/<id>`, `DISABLE_TELEMETRY=1`, security audits at `/audits`; #1 `find-skills`, #2 `agent-browser` | gather | "we cannot guarantee the quality or security of every skill listed"; no confirmed computer-use/MCP/HPC skill page; CLI flags/install paths UNVERIFIED |

## 4. Science, benchmarks, provenance

| Project | URL | License / status | Why / what we'd reuse | Clone | Verified notes / risks |
|---|---|---|---|---|---|
| xlang-ai/OSWorld (+ OSWorld-Verified) | https://github.com/xlang-ai/OSWorld , http://osworld-v1.xlang.ai/ | Apache-2.0; Python; 3,298★; pushed 2026-12-11 | Task/eval schema: 369 tasks (361 clean), 134 execution-based evaluators, config-driven initial state + post-processing, `run_multienv.py`; leaderboard ablates Screenshot / A11y tree / Screenshot+A11y tree / Set-of-Mark | **yes** (schema only) | HEAD `10f830d8af05`; human 72.36% vs best 12.24%; OSWorld-Verified fixed examples + AWS eval under 1h; site content CC-BY-SA-4.0; **do not use its VMware/VirtualBox/Docker harness** |
| OSU-NLP-Group/ScienceAgentBench | https://github.com/OSU-NLP-Group/ScienceAgentBench | MIT; 192★; pushed 2026-11-16 | ICLR'25 data-driven scientific discovery tasks for language agents — science-side eval complement | gather | https://osu-nlp-group.github.io/ScienceAgentBench |
| SakanaAI/AI-Scientist | https://github.com/SakanaAI/AI-Scientist | NOASSERTION; 15,117★; pushed 2026-12-09 | Autonomous idea/experiment/paper loop prior art | gather | License ambiguity -> cite only |
| ur-whitelab/chemcrow-public | https://github.com/ur-whitelab/chemcrow-public | MIT; 973★; dormant (2024-12-19) | Chemistry tool-augmentation pattern | gather | Dormant |
| ServiceNow/BrowserGym + WorkArena | https://github.com/ServiceNow/BrowserGym , https://github.com/ServiceNow/WorkArena | NOASSERTION; 1,463★ / 283★ | Gym-style web task envs and knowledge-work task suites; task schema/eval design | gather | Unclear license |
| open-telemetry/semantic-conventions-genai | https://github.com/open-telemetry/semantic-conventions-genai | Apache-2.0; 607★; pushed 2026-12-12 | Live GenAI span conventions (the `opentelemetry.io` and `semantic-conventions` pages are relocation stubs) | **yes** (schema) | Span per tool call + token usage + session/job ID; exact span names/attributes UNVERIFIED |
| Arize-ai/openinference | https://github.com/Arize-ai/openinference | Apache-2.0; 1,361★ | OTel instrumentation for AI observability | gather | http://openinf.dev/ |
| example-using-agenticai / PROCESS.md | /scratch/rahimk/repos/example-using-agenticai/naca-papers/PROCESS.md | local | **Provenance contract**: per-paper dir contract, "keep every failed run's log", job-id -> outcome -> what-changed, self-contained sbatch, `sbatch --wait` with no polling, 3 independent physics bars, Lessen 1950 known-answer case | local/adopt | Orr–Sommerfeld α=1, R=5772.22 -> c = 0.26471842+0i; `scipy-stack/2026b` needs `StdEnv/2026` |
| autonomous-researcher-v1 | /project/aip-rahimk/autonomous-researcher-v1/{STATUS,NOTES}.md | local | Science consumer: AI Computational Peer Review of 1950–80 NTRS/NACA papers, physics-gated review (baseline-match gate, residual convergence, mesh refinement, conservation), CVMFS solvers `openfoam/v2406`, `su2/8.4.0`, `gmsh/4.13.1`, `paraview/5.13.1` | local | No calculix/fenics/elmer -> Apptainer image needed later; 5–10 paper pilot before scaling |
| autonomous-manufacturing INFRASTRUCTURE.md | /project/aip-rahimk/autonomous-manufacturing/INFRASTRUCTURE.md | local | P0 Linux build/services VM for Apptainer image builds (Elmer, CalculiX, FreeCAD, build123d) and agent orchestration endpoint | local | `/project` canonical code, `$SCRATCH` run I/O only |
| Appverse catalog | (local/cluster app catalog) | site config | Supports `app_type: batch-connect-VNC` and an `mcp` implementation tag with automated Claude Code review plugin | gather | Post-v1 upstream target |

## 5. Containers / streaming

| Project | URL | License / status | Why / what we'd reuse | Clone | Verified notes / risks |
|---|---|---|---|---|---|
| Apptainer Docker/OCI docs | https://apptainer.org/docs/user/main/docker_and_oci.html | docs | `docker://` pulls build cached SIF; `--userns`, `--net/--ipc/--uts/--contain`, `--compat`, `--writable-tmpfs` | gather (checklist) | Dockerfile `USER` ignored; **no flag overrides `ENTRYPOINT`** (use `apptainer exec`); s6/systemd init conflicts with Apptainer shim; SIF read-only, `--writable-tmpfs` only safe parallel-write mode |
| linuxserver/docker-webtop | https://github.com/linuxserver/docker-webtop | GPL-3.0; 4,540★; pushed 2026-12-08 | Dockerfile fragments for Ubuntu/Alpine/Arch webtops with popular DEs | gather | s6-overlay/root init is the main Apptainer porting risk (inference) |
| selkies-project/selkies | https://github.com/selkies-project/selkies | MPL-2.0; Rust; 2,765★; pushed 2026-12-12 | Closest HPC-oriented web remote desktop streaming platform ("Kubernetes, or Cloud/HPC") | gather | Multi-service/Kubernetes oriented; `computer-use-linux` has a Selkies setup reference (`skills/computer-use-linux/references/selkies-setup.md`, `PELORUS=true`, `PIXELFLUX_CU`) |
| kasmtech/KasmVNC | https://github.com/kasmtech/KasmVNC | GPL-2.0; C++; 5,420★; pushed 2026-12-10 | Modern web VNC server/client; noVNC alternative | gather | GPL obligations if vendored |
| /cvmfs/containers.computecanada.ca | (CVMFS) | Alliance CVMFS | Pre-built Apptainer images | — | Empty on the login node; UNVERIFIED on compute (Phase 0 check) |

## 6. Local OOD / cluster substrate (read-only, never modified in v1)

| File | What it proves |
|---|---|
| /var/www/ood/apps/sys/desktop_expert/submit.yml.erb | `batch_connect: template: "vnc"`, websockify_cmd CVMFS path, native `-N 1 -n num_cores --time`, optional `--gres`/`--mem` |
| /var/www/ood/apps/sys/desktop_expert/template/script.sh.erb | ERB-inlines `/var/www/ood/apps/templates/desktops/<context.desktop>.sh`, `xhost +SI:localuser:$USER` |
| /var/www/ood/apps/sys/desktop_expert/template/before.sh.erb | `sudo /usr/local/bin/create-ice.sh "$(id -u)"`, `XDG_RUNTIME_DIR=/tmp/xdg-runtime-$(id -u)`, VirtualGL `libvglfaker-nodl.so` + `VGL_DISPLAY=egl`, else software rendering |
| /var/www/ood/apps/sys/desktop_expert/form.yml.erb | `min_cores=8`, `min_mem_gb=16`, gnome/mate/xfce, imports `job_params`/`form_params_env`, `memtask_checkbox: "1"` |
| /var/www/ood/apps/templates/desktops/xfce.sh | Chrome patch (`env -u LD_PRELOAD`, `--no-sandbox --disable-gpu-sandbox --disable-gpu`, `--proxy-server`), `helpers.rc` `WebBrowser=google-chrome`, `xdg-mime`, dbus, `xfce4-session &`, `OOD_APP_LAUNCH`, `wait` |
| /var/www/ood/apps/templates/job_params | `bc_num_hours` max 8 ("Maximum walltime for interactive sessions is 8 hours"), `advanced_options`, GPU/mem form fields |
| /etc/ood/config/apps/dashboard/initializers/paice_gpu_info.rb | `gpu_sharing_available false`, `slices_per_gpu nil`, `softmig_slices=4 effective_tier=4 gres_has_shard=1` -> OOD forms cannot request shards |
| /etc/ood/config/ondemand.d/ondemand.yml | UofA branding, pinned `sys/desktop_expert`, help menu with Aleph/Open WebUI/RagFlow, `module_file_dir: /ood/modules` |
| /etc/ood/config/clusters.d/vulcan.yml | Slurm adapter, `copy_environment: false`, `submit.host_allowlist` |
| /home/rahimk/.claude/skills.bak/alliance-{slurm,cvmfs,docs}/SKILL.md | Lua auto-routing, fractional/MIG GRES, prolog-injected proxy and `SLURM_TMPDIR`, CVMFS wheelhouse/`apptainer exec --nv`, docs RAG `POST /query` usage |

## Explicitly unverified / inferential

1. Whether Aleph `/anthropic` forwards `computer_toolset_20260801`, `mcp_toolset`, beta headers or ZDR semantics; full Claude Code feature parity through the gateway.
2. Custom OpenAI-compatible endpoint + MCP support details for LangGraph, Agent Framework, CrewAI, CAMEL and Claude Agent SDK gateway behavior.
3. Desktop `--remote-debugging-port` launch flags, `--user-data-dir` isolation guidance and `webSocketDebuggerUrl` from official Chrome docs; `chrome-devtools-mcp` `--browserUrl`/`--autoConnect`.
4. Exact OTel GenAI span names/attributes/stability; contents of `semantic-conventions-genai`.
5. Rootless/privileged requirements of linuxserver webtop, Selkies and KasmVNC under Apptainer; whether any single image ships XFCE + Xvfb/Xvnc + noVNC + Chrome + xdotool + AT-SPI together (none verified).
6. The 6 exact `mcp-vnc` tool names; `computer-use-linux` release-binary availability through the Squid proxy.
7. Fractional GPU request syntax (`gpu:l40s.2:1` vs `--gres=gpu:l40s:<2|3|4>:1`) and whether any external API host is on the Squid allowlist.
8. Agent Laboratory canonical repo/license; TTU/Purdue `/etc/agents.d` claims from a pasted third-party chat (not verified).
