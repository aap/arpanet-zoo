#!/bin/sh
# tests/external-fake.sh: an external host without a second machine.  SRI-AI
# (TENEX, tenex-zoo's sri-ai) is made external at 127.0.0.1 and booted by hand,
# outside arpa, in a tmux server of this script's own: "the real machine" on
# this computer.  Then: arpa status sees it up from IMP 2, TELNET from the
# Linux NCP host logs in, the "machine" halts and leaves its simulator, arpa
# status sees it down.  At the end SRI-AI's override is as it was before.
#
#   tests/external-fake.sh        (with IMP 2, the IMPs to LINUX and LINUX up;
#                                  SRI-AI installed, not running)
#
# It changes network.local.json (arpa external) and restarts IMP 2 twice;
# SRI-AI's packs are booted (the zoo's copy).  PASS/FAIL lines.
set -u
R=$(cd "$(dirname "$0")/.." && pwd)
A="$R/arpa"
RUN=$("$A" list --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["runtime"])')
W=$RUN/tmp/external-fake; mkdir -p "$W"
T="tmux -S $W/tmux.sock"
fails=0
check() { if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1${3:+: $3}"; fails=$((fails + 1)); fi; }
state() { "$A" status --json sri-ai | python3 -c 'import json,sys; h=json.load(sys.stdin)["hosts"][0]; print(h["state"], h.get("external"), h.get("imp_sees_ready"))'; }
waitstate() {   # STATE SECONDS
    n=0; while [ $n -lt "$2" ]; do [ "$(state | cut -d' ' -f1)" = "$1" ] && return 0; sleep 3; n=$((n + 3)); done; return 1
}

before=$(python3 -c 'import json,sys
try: d = json.load(open(sys.argv[1]))
except OSError: d = {}
print(json.dumps([h for h in d.get("hosts", []) if h.get("name", "").upper() == "SRI-AI"]))' "$R/network.local.json")
if "$A" status sri-ai | tail -1 | grep -q 'pid alive'; then echo "SRI-AI runs here: arpa down sri-ai first"; exit 2; fi

out=$("$A" external sri-ai 127.0.0.1 --json); check external-loopback $?
line=$(echo "$out" | python3 -c 'import json,sys; print(json.load(sys.stdin)["simh"])')
link=$(echo "$line" | sed 's/^at -u imp //')
echo "the machine's line: $line"
"$A" down imp2 > /dev/null; "$A" up imp2 > /dev/null

# "the real machine": tenex-zoo's run.sh, by hand, its own tmux server
ZOO=$RUN/ext/tenex-zoo
$T new-session -d -s fake -x 132 -y 40 \
    "cd '$ZOO/sri-ai' && exec env DCPORT=17999 IMPLINK='$link' PDP10KA='$RUN/ext/ka10-simh/BIN/pdp10-ka' ./run.sh net"
$T pipe-pane -t fake "cat > '$W/console.log'"
waitstate up 150; check machine-up-seen-by-imp $? "$(state)"
"$A" status sri-ai | tail -1
for i in 1 2 3; do "$A" test linux-telnet-sri-ai > "$W/telnet.log" 2>&1 && break; sleep 10; done
grep -q '^PASS linux-telnet-sri-ai' "$W/telnet.log"; check telnet-to-the-machine $? "$(tail -1 "$W/telnet.log")"

# halt "the machine" as its operator would, and leave its simulator
key() { $T send-keys -t fake "$@"; }
tl() { tail -c 3000 "$W/console.log" | tr -d '\r\000\177' | tail -n 4; }
w() { n=0; while [ $n -lt "$2" ]; do tl | grep -Eq -- "$1" && return 0; sleep 1; n=$((n + 1)); done; return 1; }
for i in 1 2 3; do key C-c; w '@ *$' 6 && break; done
key -l 'LOGIN OPERATOR OPERATOR 1'; key Enter; w '@ *$' 60
key -l 'ENABLE OPERATOR'; key Enter; w '! *$' 10
key -l 'QUIT'; key Enter; w '^\. *$' 15; sleep 1
key -l 'H.'; w 'HALT TENEX' 20; sleep 3
for i in 1 2; do key 'C-\'; w 'sim> *$' 6 && break; done
key -l q; key Enter
n=0; while $T has-session -t fake 2>/dev/null && [ $n -lt 20 ]; do sleep 1; n=$((n + 1)); done
$T has-session -t fake 2>/dev/null; [ $? != 0 ]; check machine-halted-and-left $?
waitstate down 30; check machine-down-seen-by-imp $? "$(state)"

# as it was
"$A" external sri-ai --remove > /dev/null
if [ "$before" != "[]" ]; then
    python3 - "$R/network.local.json" "$before" <<'EOF'
import json, os, sys, tempfile
p = sys.argv[1]
d = json.load(open(p)) if os.path.exists(p) else {}
d.setdefault('hosts', []).extend(json.loads(sys.argv[2]))
fd, t = tempfile.mkstemp(dir=os.path.dirname(p)); os.write(fd, (json.dumps(d, indent=1) + '\n').encode()); os.close(fd)
os.replace(t, p)
EOF
    "$A" gen > /dev/null
fi
"$A" down imp2 > /dev/null; "$A" up imp2 > /dev/null
echo "$fails failed"
[ $fails = 0 ]
