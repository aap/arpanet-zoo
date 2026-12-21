#!/bin/sh
# Oscar Vermeulen's virtual NCC panel (panel.py) on a BBN-NCC node of arpa:
#   cages/ncc/panel.sh [NODE]          (default bbn-ncc; NCC_PANEL_FULLSCREEN=0 for a window)
# It reads the node's panel.status, writes its panel.cmd (the switches) and
# shows its log Teletype from the node's terminal port, all from the node's
# env.sh (arpa gen writes it).  Needs Python's tkinter and a display.
set -u
CAGE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
NODE=${1:-bbn-ncc}
RUN=$(cd "$CAGE/../.." && ./arpa list --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["runtime"])')
ENV=$RUN/nodes/$NODE/env.sh
[ -f "$ENV" ] || { echo "panel.sh: no $ENV (arpa gen, or arpa up $NODE first)" >&2; exit 1; }
. "$ENV"
python3 -c 'import tkinter' 2>/dev/null || { echo "panel.sh: Python has no tkinter (Debian/Ubuntu: python3-tk)" >&2; exit 1; }
NCC_PANEL_STATUS=$ARPA_NODEDIR/panel.status NCC_PANEL_CMD=$ARPA_NODEDIR/panel.cmd \
NCC_PANEL_PRN_PORT=$ARPA_TTYPORT NCC_PANEL_FULLSCREEN=${NCC_PANEL_FULLSCREEN:-0} \
  exec python3 "$CAGE/panel.py"
