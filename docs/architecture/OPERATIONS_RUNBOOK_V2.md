# Operations runbook V2

Use configured SSH aliases from Windows only as a transport/control terminal.
Every connection must begin with hostname, whoami, and pwd; verify the user and
Tailscale identity against RUNTIME_HOST_MAP_V2.md. Linux hostnames may differ
from SSH aliases.

S13 (sergey@100.113.185.90) is the canonical Linux development and compute
host. Project inspection, source edits, Git operations, Python, regression
tests, dataset processing, CUDA training, and historical simulation run on
S13. Canonical source is /home/sergey/projects/traiding_pilot. Windows is
transport/control only.

S7 (wanga@100.80.226.124) is the market-data authority and is read-only for
research. Historical data flows through S7 to S13; do not collect historical
data directly from exchanges onto S13 or alter S7 data/services.

Training restrictions in the historical dataset-only WIP applied to that WIP.
Training requires a separately authorized and registered research WIP. Do not
open OOS or locked 2021 RUN2 data unless an explicit WIP authorizes it. Preserve
frozen models and historical results. Do not modify deployed services or run
live trading. Respect the shared-host MemoryHigh=10G and MemoryMax=12G limits
and monitor RSS.
