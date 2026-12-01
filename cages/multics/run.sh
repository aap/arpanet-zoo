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
PIDFILE=$ARPA_NODEDIR/dps8.pid
export NCP

rm -f "$NCP"
: >> "$ARPA_NODEDIR/ncpd.log"
: >> "$ARPA_NODEDIR/fep.log"

# If an earlier run.sh was killed, its DPS8M child can still hold root.dsk
# and the HSLA/OPC ports.  Do not start a second one: stop the orphan first.
stop_dps() {
  [ -n "${DPS:-}" ] || return 0
  kill "$DPS" 2>/dev/null || true
  i=0
  while kill -0 "$DPS" 2>/dev/null && [ "$i" -lt 30 ]; do
    sleep 0.1
    i=$((i + 1))
  done
  if kill -0 "$DPS" 2>/dev/null; then
    kill -KILL "$DPS" 2>/dev/null || true
  fi
  wait "$DPS" 2>/dev/null || true
}
if [ -f "$PIDFILE" ]; then
  OLD=$(cat "$PIDFILE" 2>/dev/null || true)
  if [ -n "$OLD" ] && kill -0 "$OLD" 2>/dev/null; then
    echo "multics: stopping stale DPS8M pid $OLD from $PIDFILE" >&2
    kill "$OLD" 2>/dev/null || true
    sleep 1
    kill -0 "$OLD" 2>/dev/null && kill -KILL "$OLD" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
fi

# The simulator owns the node's console.  Run it in media/ so the boot ini's
# relative tape and disk names resolve; the node process itself stays in
# ARPA_NODEDIR for arpa's cwd check.  -t avoids the large persistent
# dps8m.state file; the disks are the state that matters here.
( cd "$MEDIA" && exec "$DPS8" -t MR12.8_boot.ini ) &
DPS=$!
echo "$DPS" > "$PIDFILE"

if ! python3 "$CAGE/wait-multics.py" "$ARPA_TTYPORT" 180; then
  echo "multics: no Multics salutation on 127.0.0.1:$ARPA_TTYPORT; FEP not started" >&2
  stop_dps
  rm -f "$PIDFILE"
  exit 1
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
# time, forks a fep-line child for it, and listens again.  Run two listeners:
# socket 23 (new TELNET) for arpa telnet and modern clients, and socket 1
# (old TELNET) for BBN-TENEX's User Telnet 3.5.  The shell loops below only
# re-arm a listener if it exits.
(
  while :; do
    "$LINUXNCP/apps/ncp-telnet" -s -- "$CAGE/fep-line.py" "$ARPA_HOSTOCT" \
      "$ARPA_TTYPORT" --no-init --select-first-line --max-simh-line "$MAXLINE" \
      >> "$ARPA_NODEDIR/fep.log" 2>&1
    sleep 0.2
  done
) &
FEP=$!
(
  while :; do
    "$LINUXNCP/apps/ncp-telnet" -so -- "$CAGE/fep-line.py" "$ARPA_HOSTOCT" \
      "$ARPA_TTYPORT" --no-init --select-first-line --max-simh-line "$MAXLINE" \
      >> "$ARPA_NODEDIR/fep-old.log" 2>&1
    sleep 0.2
  done
) &
FEP_OLD=$!

cleanup() {
  kill "$FEP" "$FEP_OLD" "$NCPD" 2>/dev/null || true
  wait "$FEP" "$FEP_OLD" "$NCPD" 2>/dev/null || true
  stop_dps
  rm -f "$NCP" "$PIDFILE"
}
trap 'cleanup; exit 0' INT TERM HUP

wait "$DPS"
rc=$?
cleanup
exit $rc
