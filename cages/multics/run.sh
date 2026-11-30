#!/bin/sh
# The Multics node's processes.  DPS8M is the foreground system; ncpd and the
# FEP listener are background services.  Nothing is started until Multics has
# reached its salutation, so a visitor never lands in a booting machine.
set -u

CAGE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
MEDIA=${MULTICS_MEDIA:-$ARPA_NODEDIR/media}
DPS8=${DPS8:-$ARPA_EXT/dps8m/src/dps8/dps8}
LINUXNCP=${LINUXNCP:-$ARPA_EXT/linux-ncp}
MAXLINE=${MULTICS_MAX_LINE:-7}
NCP=$ARPA_NODEDIR/ncp.sock
export NCP

rm -f "$NCP"
: >> "$ARPA_NODEDIR/ncpd.log"
: >> "$ARPA_NODEDIR/fep.log"

# The simulator owns the node's console.  Run it in media/ so the boot ini's
# relative tape and disk names resolve; the node process itself stays in
# ARPA_NODEDIR for arpa's cwd check.  -t avoids the large persistent
# dps8m.state file; the disks are the state that matters here.
( cd "$MEDIA" && exec "$DPS8" -t MR12.8_boot.ini ) &
DPS=$!

if ! python3 "$CAGE/wait-multics.py" "$ARPA_TTYPORT" 180; then
  echo "multics: no Multics salutation on 127.0.0.1:$ARPA_TTYPORT; FEP not started" >&2
  wait "$DPS"
  exit $?
fi

"$LINUXNCP/src/ncpd" "${ARPA_IMPHOST:-127.0.0.1}" "$ARPA_IMPPORT" "$ARPA_HOSTPORT" \
  2>> "$ARPA_NODEDIR/ncpd.log" &
NCPD=$!

i=0
while [ ! -S "$NCP" ] && [ "$i" -lt 100 ]; do
  sleep 0.1
  i=$((i + 1))
done
if [ ! -S "$NCP" ]; then
  echo "multics: ncpd did not create $NCP" >&2
fi

# The ncp-telnet server is long-lived: it accepts one NCP connection at a
# time, forks a fep-line child for it, and listens again.  The shell loop
# below only re-arms the listener if it exits.
(
  while :; do
    "$LINUXNCP/apps/ncp-telnet" -s -- "$CAGE/fep-line.py" "$ARPA_HOSTOCT" \
      "$ARPA_TTYPORT" --no-init --select-first-line --max-simh-line "$MAXLINE" \
      >> "$ARPA_NODEDIR/fep.log" 2>&1
    sleep 0.2
  done
) &
FEP=$!

cleanup() {
  kill "$FEP" "$NCPD" 2>/dev/null || true
  wait "$FEP" "$NCPD" 2>/dev/null || true
  rm -f "$NCP"
}
trap 'cleanup; exit 0' INT TERM HUP

wait "$DPS"
rc=$?
cleanup
exit $rc
