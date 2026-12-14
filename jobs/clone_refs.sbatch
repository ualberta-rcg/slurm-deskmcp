#!/bin/bash
# One short job for the actual clones (network/disk I/O off the login node).
# Shallow, HTTPS-only, pinned commits recorded in third_party/CLONES.md.
#SBATCH --job-name=adesk-clones
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/rahimk/agent-desktop/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/agent-desktop/logs/%x_%j.err

set +x
umask 077
DEST=/project/aip-rahimk/agent-desktop-ood/third_party
mkdir -p "$DEST"
cd "$DEST" || exit 1

# name | repo
REPOS="
computer-use-linux|agent-sh/computer-use-linux
mcp-vnc|hrrrsn/mcp-vnc
playwright-mcp|microsoft/playwright-mcp
OpenAgentFleet|BryantVanOrden/OpenAgentFleet
ood-api|Sweet-and-Fizzy/ood-api
OSWorld|xlang-ai/OSWorld
semantic-conventions-genai|open-telemetry/semantic-conventions-genai
claude-quickstarts|anthropics/claude-quickstarts
"

echo "proxy=${https_proxy:-UNSET}  (HTTPS git URLs only)"
printf '%s\n' "$REPOS" | while IFS='|' read -r name repo; do
  [ -z "$name" ] && continue
  if [ -d "$name/.git" ]; then
    echo "SKIP $name (already cloned) $(git -C "$name" rev-parse HEAD 2>/dev/null)"
    continue
  fi
  if timeout 180 git clone --depth 1 "https://github.com/$repo.git" "$name" >/dev/null 2>&1; then
    head=$(git -C "$name" rev-parse HEAD)
    lic=$(ls "$name"/LICENSE* "$name"/COPYING* 2>/dev/null | head -1)
    echo "OK $name $repo $head license=${lic:-NONE}"
  else
    echo "FAIL $name $repo (network/proxy/whitelist?)"
  fi
done

echo "--- tree sizes ---"
du -sh "$DEST"/* 2>/dev/null | head -20
