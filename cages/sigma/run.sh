#!/bin/sh
# The Sigma node's processes.  SIMH is the foreground system; the console
# bridge, ncpd and the FEP listener are background services.  SIMH waits for
# the console telnet connection before it boots, so the bridge is started
# first; the FEP starts only after the console bridge has CP-V at its prompt.
set -u

CAGE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
MEDIA=${SIGMA_MEDIA:-$ARPA_NODEDIR/media}
SIM=${SIGMA_SIM:-$ARPA_EXT/open-simh/BIN/sigma}
LINUXNCP=${LINUXNCP:-$ARPA_EXT/linux-ncp}
MAXLINE=${SIGMA_MAX_LINE:-7}
NCP=$ARPA_NODEDIR/ncp.sock
export NCP

rm -f "$NCP" "$ARPA_NODEDIR/sigma.ready" "$ARPA_NODEDIR/console.sock"
: >> "$ARPA_NODEDIR/ncpd.log"
: >> "$ARPA_NODEDIR/fep.log"
: > "$ARPA_NODEDIR/simh.log"
: > "$ARPA_NODEDIR/console.log"

# SIMH opens the console telnet port and waits for a connection before boot.
# A previous node may still be closing its ports; retry once after a short
# pause rather than leaving a booted simulator without a console.
start_simh() {
  : > "$ARPA_NODEDIR/simh.log"
  "$SIM" "$MEDIA/f00rad.simh" >> "$ARPA_NODEDIR/simh.log" 2>&1 &
  SIM_PID=$!
  sleep 1
  ! grep -q "bind error\|Can't open network port" "$ARPA_NODEDIR/simh.log"
}
if ! start_simh; then
  kill "$SIM_PID" 2>/dev/null || true
  wait "$SIM_PID" 2>/dev/null || true
  sleep 2
  if ! start_simh; then
    echo "sigma: SIMH could not bind its ports (see $ARPA_NODEDIR/simh.log)" >&2
    kill "$SIM_PID" 2>/dev/null || true
    wait "$SIM_PID" 2>/dev/null || true
    exit 1
  fi
fi

python3 "$CAGE/sigma-console.py" --port "$ARPA_CONSOLEPORT" \
  --ready "$ARPA_NODEDIR/sigma.ready" --log "$ARPA_NODEDIR/console.log" \
  --control "$ARPA_NODEDIR/console.sock" --simh-pid "$SIM_PID" \
  --date "${SIGMA_CPV_DATE:-06/13/86}" &
CONSOLE_PID=$!

i=0
while [ ! -f "$ARPA_NODEDIR/sigma.ready" ] && [ "$i" -lt 600 ]; do
  if ! kill -0 "$CONSOLE_PID" 2>/dev/null; then
    echo "sigma: console bridge exited before CP-V was ready" >&2
    kill "$SIM_PID" 2>/dev/null || true
    wait "$SIM_PID" 2>/dev/null || true
    exit 1
  fi
  sleep 0.3
  i=$((i + 1))
done
if [ ! -f "$ARPA_NODEDIR/sigma.ready" ]; then
  echo "sigma: CP-V did not reach ready on console port $ARPA_CONSOLEPORT" >&2
  kill "$CONSOLE_PID" "$SIM_PID" 2>/dev/null || true
  wait "$CONSOLE_PID" "$SIM_PID" 2>/dev/null || true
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
  echo "sigma: ncpd did not create $NCP" >&2
fi

# The ncp-telnet server is long-lived: it accepts one NCP connection at a
# time, forks a fep-line child for it, and listens again.  The shell loop
# below only re-arms the listener if it exits.
(
  while :; do
    "$LINUXNCP/apps/ncp-telnet" -s -- "$CAGE/fep-line.py" "$ARPA_HOSTOCT" \
      "$ARPA_TTYPORT" --no-init --send-break --max-simh-line "$MAXLINE" \
      >> "$ARPA_NODEDIR/fep.log" 2>&1
    sleep 0.2
  done
) &
FEP=$!

cleanup() {
  kill "$FEP" "$NCPD" "$CONSOLE_PID" "$SIM_PID" 2>/dev/null || true
  wait "$FEP" "$NCPD" "$CONSOLE_PID" "$SIM_PID" 2>/dev/null || true
  rm -f "$NCP" "$ARPA_NODEDIR/sigma.ready" "$ARPA_NODEDIR/console.sock"
}
trap 'cleanup; exit 0' INT TERM HUP

wait "$SIM_PID"
rc=$?
cleanup
exit $rc
