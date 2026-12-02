#!/bin/sh
# MIT-MULTICS, run by the multics cage in the node's window:
#   - DPS8M with Multics MR12.8 (boot.ini, written by cage.py at each start):
#     the window is its operator's console (ESC, then a command at M->);
#   - linux-ncp's ncpd, the ARPANET host (ncpd.log);
#   - fep.py, the TELNET front end that carries each visitor to a terminal
#     line of Multics (fep.log, fep.json).
# Environment: arpa's node environment, and DPS8 (the simulator), NCPD (ncpd),
# MULTICS_LINES, MULTICS_IDLE, MULTICS_HINT (cage.py).
set -u
CAGE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$ARPA_NODEDIR" || exit 1
umask 077
PROCS=$ARPA_NODEDIR/procs
NCP=$ARPA_NODEDIR/ncp.sock
export NCP

# Every background process of the node is written to $PROCS as "PID
# STARTTIME WHAT" (after the pr1-reviewed run.sh of PR #1).  After a crash of
# this script (kill -9, a lost window) its DPS8M can still hold root.dsk and
# the terminal port, its ncpd the IMP's port: the next start stops exactly
# those -- same pid AND same start time (/proc/PID/stat field 22), never a
# process that merely got a recorded pid since.
starttime() {
  sed 's/.*) //' "/proc/$1/stat" 2>/dev/null | cut -d' ' -f20
}
remember() {
  echo "$1 $(starttime "$1") $2" >> "$PROCS"
}
same() {
  [ -n "$1" ] && [ -n "$2" ] && [ "$(starttime "$1")" = "$2" ]
}
# stop the recorded processes whose WHAT matches $1 (a pattern): TERM, and
# KILL after $2 tenths of a second (DPS8M takes TERM as "stop to sim>")
stop_procs() {
  [ -f "$PROCS" ] || return 0
  while read -r pid st what; do
    case $what in $1) same "$pid" "$st" && kill -TERM "$pid" 2>/dev/null ;; esac
  done < "$PROCS"
  i=0
  while [ "$i" -lt "$2" ]; do
    alive=0
    while read -r pid st what; do
      case $what in $1) same "$pid" "$st" && alive=1 ;; esac
    done < "$PROCS"
    [ "$alive" = 0 ] && return 0
    sleep 0.1
    i=$((i + 1))
  done
  while read -r pid st what; do
    case $what in $1)
      if same "$pid" "$st"; then
        echo "multics: $what (pid $pid) did not end: SIGKILL" >&2
        kill -KILL "$pid" 2>/dev/null
      fi ;;
    esac
  done < "$PROCS"
}
if [ -f "$PROCS" ]; then
  while read -r pid st what; do
    same "$pid" "$st" && echo "multics: stopping $what (pid $pid), left by an earlier run" >&2
  done < "$PROCS"
  stop_procs 'fep*' 80
  stop_procs 'ncpd*' 30
  stop_procs 'dps8*' 50
  rm -f "$PROCS"
fi
rm -f "$NCP" client.* fep.json

cleanup() {
  trap '' INT TERM HUP
  stop_procs 'fep*' 80        # it hangs up the lines and closes the connections
  stop_procs 'ncpd*' 30
  stop_procs 'dps8*' 50       # only after a crash or a lost window: Multics was not shut down
  rm -f "$PROCS" "$NCP"
}

: >> ncpd.log
echo "$(date '+%Y-%m-%d %H:%M:%S') ncpd starting (IMP $ARPA_IMP at UDP $ARPA_IMPPORT, here $ARPA_HOSTPORT)" >> ncpd.log
setsid "$NCPD" "${ARPA_IMPHOST:-127.0.0.1}" "$ARPA_IMPPORT" "$ARPA_HOSTPORT" 2>> ncpd.log < /dev/null &
remember $! ncpd
setsid python3 -I "$CAGE/fep.py" --hsla "$ARPA_TTYPORT" --dir "$ARPA_NODEDIR" \
  --lines "${MULTICS_LINES:-6}" --idle "${MULTICS_IDLE:-30}" --hint "${MULTICS_HINT:-enter Guest}" \
  >> fep.log 2>&1 < /dev/null &
remember $! fep
trap 'cleanup; exit 1' TERM HUP
trap '' INT                     # control-C in the window is DPS8M's business

echo "multics: ncpd and the front end are running; DPS8M boots Multics (ESC gets the console's M->; ^E the sim> prompt)"
# DPS8M reads the window's terminal (a background job's stdin would be /dev/null)
exec 3<&0
"$DPS8" -t boot.ini <&3 &
remember $! dps8
D=$!
rc=0
while :; do
  wait "$D"
  rc=$?
  kill -0 "$D" 2>/dev/null || break
done
exec 3<&-
cleanup
echo "multics: DPS8M has ended (status $rc); ncpd and the front end stopped"
exit 0
