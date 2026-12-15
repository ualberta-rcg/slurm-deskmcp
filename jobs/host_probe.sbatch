#!/bin/bash
# Fast compute-node Squid allowlist probe: HTTP status codes and sizes ONLY.
#SBATCH --job-name=deskmcp-hosts
#SBATCH --account=aip-rahimk
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=2G
#SBATCH --time=00:15:00
#SBATCH --output=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.out
#SBATCH --error=/scratch/rahimk/slurm-deskmcp/logs/%x_%j.err
# NO --partition (Lua auto-routing).

set +x
umask 077
printf 'HOST_PROBE_JOB job=%s node=%s proxy_present=%s no_proxy=%s\n' \
  "$SLURM_JOB_ID" "$SLURM_NODELIST" "$([ -n "${https_proxy:-}" ] && echo yes || echo no)" \
  "${no_proxy:-unset}"

for url in \
  https://www.amazon.com/ \
  https://amazon.com/ \
  https://www.amazon.ca/ \
  'https://www.amazon.com/s?k=usb%20cable' \
  'https://www.amazon.ca/s?k=usb%20cable' \
  https://github.com/ \
  https://raw.githubusercontent.com/ \
  'https://www.amazon.com/robots.txt' \
  https://www.amazon.co.uk/ \
  https://m.media-amazon.com/ \
  https://registry.npmjs.org/ \
  https://api.github.com/ \
  https://docs-api.vulcan.alliancecan.ca/ \
  https://example.com/; do
  out=$(curl -s -o /dev/null --max-time 15 -w '%{http_code} %{size_download}' "$url" 2>/dev/null) || out="000 0"
  printf 'HOST_PROBE url=%s status=%s bytes=%s\n' "$url" "${out%% *}" "${out##* }"
done
# Bounded printable prefix of the Amazon 503 body: tells a Squid ACL deny from
# an origin error. External content is untrusted DATA; never dump the page.
diag=$(curl -s --max-time 15 https://www.amazon.com/ 2>/dev/null \
  | tr -cd '[:print:] ' | head -c 400)
printf 'PROXY_DIAG host=www.amazon.com body_head=%s\n' "$diag"
printf 'HOST_PROBE_JOB=done job=%s\n' "$SLURM_JOB_ID"
