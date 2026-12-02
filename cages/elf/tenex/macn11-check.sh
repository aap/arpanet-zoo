#!/bin/sh
# The authentic assembler as a cross-check: MACN11 (Raveling/Koda, ISI,
# V4.26T of Sept 1976, from the TENEX collection's pdp11/macn11.mac.426) is
# assembled with MACRO-10 on BBN TENEX 1.34 (tenex-zoo's System C), started,
# and assembles the 18 ELF modules, plus the original elftc.o11 (MACN11
# dialect: .sbhed, <15,12>).  Its packed .OBJ files come back by DUMPER tape
# and are linked with tools/link11.py; the image is compared word for word
# with build.sh's (macro11) image of the same sources.
#
#   macn11-check.sh [-w WORKDIR] [-z TENEX-ZOO] [-k PDP10-KA] [-m MACN11.MAC]
#
#   -w  work directory (default ./macn11-check)
#   -z  an installed tenex-zoo whose System C is HALTED (its packs are used:
#       a directory <ELF> is made on them); default $ARPA_EXT/tenex-zoo
#   -k  simh pdp10-ka; default $ARPA_EXT/ka10-simh/BIN/pdp10-ka
#   -m  MACN11 source; default the tenex-zoo's ext/tenex/pdp11/macn11.mac.426
# PORTOFFSET moves System C's terminal port (12347 + n) as for its run.sh.
# About 3 minutes.  Exit 0 when the images are identical.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
ext=${ARPA_EXT:-$repo/run/ext}
work=macn11-check
zoo=$ext/tenex-zoo
sim=$ext/ka10-simh/BIN/pdp10-ka
macn=
while getopts w:z:k:m:h o; do
    case $o in
    w) work=$OPTARG ;; z) zoo=$OPTARG ;; k) sim=$OPTARG ;; m) macn=$OPTARG ;;
    *) sed -n '2,20s/^# \{0,1\}//p' "$0"; exit 2 ;;
    esac
done
die() { echo "macn11-check.sh: $*" >&2; exit 1; }
zoo=$(cd "$zoo" && pwd) || die "no tenex-zoo"
C=$zoo/system-c T=$zoo/ext/tools
macn=${macn:-$zoo/ext/tenex/pdp11/macn11.mac.426}
[ -s $C/media/pack4.3330 ] || die "System C is not installed in $zoo"
[ -x "$sim" ] || die "no pdp10-ka at $sim"
[ -f "$macn" ] || die "no $macn"
for p in $(pgrep -x pdp10-ka || true); do
    [ "$(readlink /proc/$p/cwd)" = "$C" ] && die "a simulator (pid $p) has System C's packs open: halt it first"
done
mkdir -p "$work"; work=$(cd "$work" && pwd)
cd "$work"
rm -rf b tape media out obj build.log
step() { echo "== $*"; }

step "sources: build.sh with the seed's host table (b/)"
sh "$here/../build.sh" -t "$here/../seed/elftbl-hosts.m11" -o b ${ELFREPO:+-s "$ELFREPO"} > /dev/null

step "tape for <ELF>"
mkdir -p tape/elf media
crlf() { python3 -I -c 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read().replace(b"\0",b"").replace(b"\r\n",b"\n").replace(b"\n", b"\r\n"))'; }
crlf < "$macn" > tape/elf/MACN11.MAC
for f in b/src/*.m11; do crlf < $f > tape/elf/$(basename $f .m11 | tr a-z A-Z).M11; done
crlf < b/src.pristine/elftc.m11 > tape/elf/ELFTCO.M11
mods=$(command grep -v '^#' "$here/../modules.txt" | awk '$1 != "-" {print $1 ":" $2 ":" $3}')
ESC=$(printf '\033')
{   # RUNFIL types this at an EXEC; ^^B waits for input and types ^C.
    # MACN11 is STARTed after LOADER: RUN of a SAVEd MACN11.SAV stops in its
    # first PMAP (unmapping page 777: "JSYS ERROR: Unassigned JFN")
    echo MACRO; echo 'MACN11_MACN11'; printf '\036B\n'; echo RESET
    echo LOADER; echo "MACN11$ESC"
    echo START
    for m in $mods; do
        o=$(echo $m | cut -d: -f1 | tr a-z A-Z); mac=$(echo $m | cut -d: -f2); s=$(echo $m | cut -d: -f3 | tr a-z A-Z)
        if [ "$mac" = - ]; then echo "$o.OBJ,$o.LST<$s.M11"; else echo "$o.OBJ,$o.LST<VOIMAC.M11,$s.M11"; fi
    done
    echo 'VOITCO.OBJ,VOITCO.LST<VOIMAC.M11,ELFTCO.M11'
    printf '\036B\n'; echo RESET
} | crlf > tape/elf/BUILD.CMD
( cd tape && $T/mini-dumper -c0f ../media/src.dmp elf/* > /dev/null )
$T/cat36 -Wtape -Xtape7 media/src.dmp > media/src.tap < /dev/null
rm -f media/src.dmp

step "System C: MACRO, LOADER, MACN11 (console: $work/build.log)"
O=${PORTOFFSET:-0}
MON=$(cat $C/media/installed-mon 2>/dev/null || echo $zoo/seed/system-c)
[ -e "$MON/tenex.sav" ] || MON=$zoo/seed/system-c
BOOTDIR=$MON SYSTAPE=media/boot.dta USERTAPE=media/userland.tap
DCPORT=$((12347 + O)) DBUGSW=1 CTYNL='\r\n'
SRCTAPE=$work/media/src.tap OUTTAPE=$work/media/out.tap LOG=$work/build.log
export MON BOOTDIR SYSTAPE USERTAPE DCPORT DBUGSW CTYNL SRCTAPE OUTTAPE LOG
(
    cd $C
    [ -e $SYSTAPE ] && [ -e $USERTAPE ] && [ "$(cat media/boot-mon 2>/dev/null)" = "$MON" ] || ./mkmedia.sh > /dev/null
    : > media/net.do; : > media/debug.do
    # something must hold terminal line 0 (run.sh)
    setsid sh -c "sleep 3; tail -f /dev/null | nc 127.0.0.1 $DCPORT > /dev/null 2>&1" &
    H=$!
    trap 'pkill -s $H 2>/dev/null || true; kill $H 2>/dev/null || true' EXIT
    timeout 1200 nice "$sim" "$here/macn11.do" < /dev/null > "$work/sim.out" 2>&1 || true
)
tr -d '\r' < build.log | command grep -aq 'HALT TENEX\.' || die "the run did not end with HALT TENEX (build.log)"
tr -d '\r' < build.log | command grep -a 'Errors detected' | sort | uniq -c

step "objects back: DUMPER tape -> packed .OBJ -> PDP-11 bytes"
mkdir out obj
$T/cat36 -Wtape7 -Xtape media/out.tap > out.dmp
( cd out && $T/mini-dumper -x -Woct -f ../out.dmp > ../out.list 2>&1 )
rm -f out.dmp
for f in out/elf/*.obj.1; do
    python3 -I -c '
import sys
out = bytearray()
for l in open(sys.argv[1]):
    if l.strip():
        w = int(l, 8)
        for h in (w >> 18, w & 0o777777):     # one PDP-11 word right-adjusted in each halfword
            out += bytes([h & 255, (h >> 8) & 255])
open(sys.argv[2], "wb").write(bytes(out))' $f obj/$(basename $f .obj.1).obj
done

step "link (tools/link11.py) and compare with build.sh's image"
objs=$(for m in $mods; do printf 'obj/%s.obj ' ${m%%:*}; done)
python3 "$here/../tools/link11.py" -b 4000 -o macn11.lda -m macn11.map $objs
python3 "$here/../tools/link11.py" -b 4000 -o macn11-elftc-orig.lda $(echo $objs | sed 's|obj/voitc.obj|obj/voitco.obj|') > /dev/null
ok=1
for l in macn11.lda macn11-elftc-orig.lda; do
    if python3 "$here/../tools/ldadiff.py" b/elf.lda $l b/elf.sym > $l.diff; then
        echo "$l: identical to build.sh's elf.lda, word for word"
    else
        ok=; echo "$l: differs ($(tail -1 $l.diff); $l.diff)"
    fi
done
[ -n "$ok" ]
