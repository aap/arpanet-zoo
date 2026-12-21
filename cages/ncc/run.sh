#!/bin/sh
# BBN-NCC, run by the ncc cage in the node's window:
#   - the converter (converter.py, converter.log, converter.json) between IMP
#     5's host interface 0 (ARPA_IMPHOST:ARPA_IMPPORT, from ARPA_HOSTPORT) and
#     the simulator (NCC_SIM_PORT, from NCC_CONVERTER_PORT), in the background;
#   - the H316 with NCC 52 (ncc.simh, written by cage.py), in the foreground:
#     the window is the NCC's console Teletype (^E for sim>).
# Both are recorded as "PID STARTTIME WHAT" in procs.  The converter is
# stopped when the simulator ends (TERM, KILL after 3 s); if this script is
# told to end (a lost window) both are.  What a run that died left (kill -9
# of this script) is stopped at the next start: same pid AND same start time,
# never a process that merely got a recorded pid since.
set -u
CAGE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$ARPA_NODEDIR" || exit 1
PROCS=$ARPA_NODEDIR/procs

starttime() {
  sed 's/.*) //' "/proc/$1/stat" 2>/dev/null | cut -d' ' -f20
}
same() {
  [ -n "$1" ] && [ -n "$2" ] && [ "$(starttime "$1")" = "$2" ]
}
stop_procs() {
  [ -f "$PROCS" ] || return 0
  while read -r pid st what; do
    same "$pid" "$st" && kill -TERM "$pid" 2>/dev/null
  done < "$PROCS"
  i=0
  while [ "$i" -lt 30 ]; do
    alive=0
    while read -r pid st what; do
      same "$pid" "$st" && alive=1
    done < "$PROCS"
    [ "$alive" = 0 ] && break
    sleep 0.1
    i=$((i + 1))
  done
  while read -r pid st what; do
    if same "$pid" "$st"; then
      echo "ncc: $what (pid $pid) did not end: SIGKILL" >&2
      kill -KILL "$pid" 2>/dev/null
    fi
  done < "$PROCS"
  rm -f "$PROCS"
}
if [ -f "$PROCS" ]; then
  while read -r pid st what; do
    same "$pid" "$st" && echo "ncc: stopping $what (pid $pid), left by an earlier run" >&2
  done < "$PROCS"
  stop_procs
fi

: >> converter.log
setsid python3 -I "$CAGE/converter.py" \
  --imp-bind "$ARPA_HOSTPORT" --imp-peer "${ARPA_IMPHOST:-127.0.0.1}:$ARPA_IMPPORT" \
  --ncc-bind "127.0.0.1:$NCC_CONVERTER_PORT" --ncc-peer "127.0.0.1:$NCC_SIM_PORT" \
  --state "$ARPA_NODEDIR/converter.json" ${NCC_CONVERTER_OPTIONS:-} \
  >> converter.log 2>&1 < /dev/null &
echo "$! $(starttime $!) converter" >> "$PROCS"
trap 'stop_procs; exit 1' TERM HUP
trap '' INT                     # control-C in the window is the simulator's business

echo "ncc: converter running (IMP $ARPA_IMP at ${ARPA_IMPHOST:-127.0.0.1}:$ARPA_IMPPORT); the H316 starts NCC 52 (^E for sim>)"
exec 3<&0
"$H316" ncc.simh <&3 &
S=$!
echo "$S $(starttime $S) h316" >> "$PROCS"
rc=0
while :; do
  wait "$S"
  rc=$?
  kill -0 "$S" 2>/dev/null || break
done
exec 3<&-
stop_procs
echo "ncc: the simulator has ended (status $rc); the converter stopped"
exit 0
