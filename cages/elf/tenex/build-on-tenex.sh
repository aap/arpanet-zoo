#!/bin/sh
# ELF built entirely on TENEX with the original tools, as ISI did it: on BBN
# TENEX 1.34 (tenex-zoo's System C) MACRO 53A assembles MACN11 (V4.26T, from
# the TENEX collection's pdp11/macn11.mac.426) and DEC's PDP-11 linker
# LNKX11 (lnkx11.mac + lnkxex.mac, V022, from PDP-10/11-tools, published by
# Lars Brinkhoff), LOADER 57 loads them and SSAVE saves them; MACN11
# assembles the 18 ELF objects as olfasm.run does; then ELF's own link
# command file olflin.run[tmp,tvr]119, verbatim, is given to RUNFIL: it runs
# LNKX11.SAV (under PA1050) and links OLF.LDA and OLF.MAP.  Everything comes
# back by DUMPER tape and is compared: the image word for word with
# seed/elf.lda (tools/ldadiff.py), LNKX11's map with seed/elf.map
# (tools/lnkxmap.py), the REL files with 11-tools' 1982 lnkx11.rel and
# lnkxex.rel, the high segment with its 1972 lnkx11.shr (pdp10cmp.py).
#
#   build-on-tenex.sh [-w WORKDIR] [-z TENEX-ZOO] [-k PDP10-KA] [-m MACN11.MAC]
#                     [-t 11-TOOLS] [-y]
#
#   -w  work directory (default ./build-on-tenex)
#   -z  an installed tenex-zoo whose System C is HALTED (its packs are used:
#       a directory <ELF> is made, or emptied, on them); default
#       $ARPA_EXT/tenex-zoo
#   -k  simh pdp10-ka; default $ARPA_EXT/ka10-simh/BIN/pdp10-ka
#   -m  MACN11 source; default the tenex-zoo's ext/tenex/pdp11/macn11.mac.426
#   -t  a checkout of github.com/PDP-10/11-tools (its files/ directory is
#       used); default $ARPA_EXT/11-tools (`arpa build 11-tools`)
#   -y  also MACY11 (DEC's MACRO-11 for the PDP-10, 11-tools' macy11.mac):
#       built, assembles the 18 objects (and the original elftc, which has
#       MACN11's .sbhed) as Yxxx, linked by LNKX11 as YLF.LDA
# PORTOFFSET moves System C's terminal port (12347 + n) as for its run.sh.
# The sources are build.sh's (with the seed's host table), so the image
# must equal seed/elf.lda.  About two minutes.  Exit 0 when the
# TENEX image is identical to the seed.
#
# Output in WORKDIR: olf.lda (PDP-11 bytes), olf.map, lst/*.lst (MACN11's
# listings), build.log (the console: MACRO, LOADER, MACN11, LNKX11),
# tools.log (the MACRO and LOADER part of it), elf/ (every file of <ELF>,
# as mini-dumper extracted it), checks.log; with -y ylf.lda, ylf.map.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
elfdir=$(cd "$here/.." && pwd)
repo=$(cd "$here/../../.." && pwd)
ext=${ARPA_EXT:-$repo/run/ext}
work=build-on-tenex
zoo=$ext/tenex-zoo
sim=$ext/ka10-simh/BIN/pdp10-ka
macn=
tools=$ext/11-tools
macy=
while getopts w:z:k:m:t:yh o; do
    case $o in
    w) work=$OPTARG ;; z) zoo=$OPTARG ;; k) sim=$OPTARG ;; m) macn=$OPTARG ;;
    t) tools=$OPTARG ;; y) macy=1 ;;
    *) sed -n '2,40s/^# \{0,1\}//p' "$0"; exit 2 ;;
    esac
done
die() { echo "build-on-tenex.sh: $*" >&2; exit 1; }
zoo=$(cd "$zoo" && pwd) || die "no tenex-zoo"
C=$zoo/system-c T=$zoo/ext/tools
macn=${macn:-$zoo/ext/tenex/pdp11/macn11.mac.426}
F=$tools/files
[ -d "$F" ] || F=$tools
[ -s $C/media/pack4.3330 ] || die "System C is not installed in $zoo"
[ -x "$sim" ] || die "no pdp10-ka at $sim"
[ -f "$macn" ] || die "no $macn"
for f in lnkx11.mac lnkxex.mac; do [ -f "$F/$f" ] || die "no $f in $F (-t: the 11-tools checkout)"; done
[ -z "$macy" ] || [ -f "$F/macy11.mac" ] || die "no macy11.mac in $F"
for p in $(pgrep -x pdp10-ka || true); do
    [ "$(readlink /proc/$p/cwd)" = "$C" ] && die "a simulator (pid $p) has System C's packs open: halt it first"
done
mkdir -p "$work"; work=$(cd "$work" && pwd)
cd "$work"
rm -rf b tape media elf oct lst build.log tools.log checks.log sim.out ./*.lda ./*.map ./*.diff
step() { echo "== $*"; }

step "sources: build.sh with the seed's host table (b/)"
sh "$elfdir/build.sh" -t "$elfdir/seed/elftbl-hosts.m11" -o b ${ELFREPO:+-s "$ELFREPO"} > /dev/null
elfsrc=${ELFREPO:-$ext/elf-operating-system}
[ -d "$elfsrc/files" ] && elfsrc=$elfsrc/files
olflin="$elfsrc/olflin.run[tmp,tvr]119"
[ -f "$olflin" ] || die "no olflin.run[tmp,tvr]119 in the ELF repository"

step "tape for <ELF>"
mkdir -p tape/elf media
crlf() { python3 -I -c 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read().replace(b"\0",b"").replace(b"\r\n",b"\n").replace(b"\n", b"\r\n"))'; }
crlf < "$macn" > tape/elf/MACN11.MAC
crlf < "$F/lnkx11.mac" > tape/elf/LNKX11.MAC
crlf < "$F/lnkxex.mac" > tape/elf/LNKXEX.MAC
crlf < "$here/jobdat.mac" > tape/elf/JOBDAT.MAC
if [ -n "$macy" ]; then
    crlf < "$F/macy11.mac" > tape/elf/MACY11.MAC
    crlf < "$here/jobda2.mac" > tape/elf/JOBDA2.MAC
fi
for f in b/src/*.m11; do crlf < $f > tape/elf/$(basename $f .m11 | tr a-z A-Z).M11; done
crlf < b/src.pristine/elftc.m11 > tape/elf/ELFTCO.M11
crlf < "$olflin" > tape/elf/OLFLIN.RUN     # ELF's own link command file, as it is
mods=$(command grep -v '^#' "$elfdir/modules.txt" | awk '$1 != "-" {print $1 ":" $2 ":" $3}')
ESC=$(printf '\033')
asm() {     # asm PREFIX: one MACN11/MACY11 command line per object (olfasm.run)
    for m in $mods; do
        o=$(echo $m | cut -d: -f1 | tr a-z A-Z); mac=$(echo $m | cut -d: -f2); s=$(echo $m | cut -d: -f3 | tr a-z A-Z)
        [ "$1" = VOI ] || o=$1$(echo $o | cut -c4-)
        if [ "$mac" = - ]; then echo "$o.OBJ,$o.LST<$s.M11"; else echo "$o.OBJ,$o.LST<VOIMAC.M11,$s.M11"; fi
    done
}
{   # RUNFIL types this at an EXEC of its own; ^^B waits for input and
    # types ^C.  SSAVE takes PAGES (SAVE takes addresses: SAVE 0 777 is page
    # 0 only, which is why a SAVEd MACN11.SAV failed in its first PMAP) and
    # wants an empty line to confirm.
    echo MACRO
    echo 'MACN11_MACN11'; echo 'LNKX11_LNKX11'; echo 'LNKXEX_LNKXEX'; echo 'JOBDAT_JOBDAT'
    [ -z "$macy" ] || { echo 'MACY11_MACY11'; echo 'JOBDA2_JOBDA2'; }
    printf '\036B\n'; echo RESET
    echo LOADER; echo "MACN11$ESC"; echo 'SSAVE 0 777 MACN11.SAV'; echo
    echo RESET
    echo LOADER; echo "LNKXEX,LNKX11,JOBDAT$ESC"; echo 'SSAVE 0 777 LNKX11.SAV'; echo
    if [ -n "$macy" ]; then
        echo RESET; echo LOADER; echo "MACY11,JOBDAT,JOBDA2$ESC"; echo 'SSAVE 0 777 MACY11.SAV'; echo
    fi
    echo RESET
    echo 'MACN11.SAV'; asm VOI; printf '\036B\n'; echo RESET
    if [ -n "$macy" ]; then
        echo 'MACY11.SAV'; asm Y; echo 'YTCO.OBJ,YTCO.LST<VOIMAC.M11,ELFTCO.M11'; printf '\036B\n'; echo RESET
        echo 'LNKX11.SAV'
        y=$(asm Y | sed 's/\..*//' | tr '\n' ' ')
        echo "YLF,YLF<$(echo $y | cut -d' ' -f1-8 | tr ' ' ,)"
        echo "$(echo $y | cut -d' ' -f9- | tr ' ' ,)"
        echo '/B:4000/U/E'; printf '\036B\n'; echo RESET
    fi
    # the link: ELF's olflin.run, verbatim (LNKX11.SAV, three lines of
    # command, the last /B:4000/U/E)
    tr -d '\r' < tape/elf/OLFLIN.RUN
    printf '\036B\n'; echo RESET
} | crlf > tape/elf/BUILD.CMD
( cd tape && $T/mini-dumper -c0f ../media/src.dmp elf/* > /dev/null )
$T/cat36 -Wtape -Xtape7 media/src.dmp > media/src.tap < /dev/null
rm -f media/src.dmp

step "System C: MACRO, LOADER, SSAVE, MACN11, LNKX11 (console: $work/build.log)"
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
    timeout 1800 nice "$sim" "$here/build-on-tenex.do" < /dev/null > "$work/sim.out" 2>&1 || true
)
tr -d '\r' < build.log > build.txt
command grep -aq 'HALT TENEX\.' build.txt || die "the run did not end with HALT TENEX (build.log)"
# the tools' part of the log: from MACRO to the start of MACN11
sed -n '/^@MACRO/,/^@MACN11.SAV/p' build.txt > tools.log
command grep -a 'ERROR\|UNDEFINED\|CANNOT\|?' tools.log | command grep -av 'NO ERRORS DETECTED' && die "MACRO or LOADER complained (tools.log)" || true
echo "   $(command grep -ac 'NO ERRORS DETECTED' tools.log) assemblies without errors; $(command grep -ac 'SSAVE' tools.log) SSAVEs"
command grep -a 'Errors detected' build.txt | sort | uniq -c | sed 's/^/   MACN11:/'
[ -z "$macy" ] || command grep -a 'ERRORS DETECTED: ' build.txt | sort | uniq -c | sed 's/^/   MACY11:/'
sed -n '/^@LNKX11.SAV/,/CORE USED/p' build.txt | sed 's/^/   /'

step "out: DUMPER tape -> <ELF>"
$T/cat36 -Wtape7 -Xtape media/out.tap > out.dmp
mkdir elf oct lst
( cd elf && $T/mini-dumper -x -f ../out.dmp > /dev/null 2>&1 )
( cd oct && $T/mini-dumper -x -Woct -f ../out.dmp > /dev/null 2>&1 )
rm -f out.dmp
packed() {  # packed PDP-11 file: one PDP-11 word right-adjusted in each halfword
    python3 -I -c '
import sys
out = bytearray()
for l in open(sys.argv[1]):
    if l.strip():
        w = int(l, 8)
        for h in (w >> 18, w & 0o777777):
            out += bytes([h & 255, (h >> 8) & 255])
open(sys.argv[2], "wb").write(bytes(out))' "$1" "$2"
}
newest() { ls "$1".* 2>/dev/null | sort -t. -k3n | tail -1; }
packed $(newest oct/elf/olf.lda) olf.lda
tr -d '\r' < $(newest elf/elf/olf.map) > olf.map
for f in elf/elf/voi*.lst.1; do tr -d '\r' < $f > lst/$(basename $f .1); done
if [ -n "$macy" ]; then
    packed $(newest oct/elf/ylf.lda) ylf.lda
    tr -d '\r' < $(newest elf/elf/ylf.map) > ylf.map
fi

step "compare"
ok=1
{
    echo "-- the image: LNKX11's OLF.LDA against seed/elf.lda (tools/ldadiff.py)"
    if python3 "$elfdir/tools/ldadiff.py" "$elfdir/seed/elf.lda" olf.lda "$elfdir/seed/elf.sym"; then
        echo "identical, word for word, start address included"
    else ok=; fi
    echo "-- the map: LNKX11's OLF.MAP against seed/elf.map (tools/lnkxmap.py)"
    python3 "$elfdir/tools/lnkxmap.py" olf.map "$elfdir/seed/elf.map" || ok=
    echo "-- block structure (LNKX11: header block, one block per TXT record, 6 NULs after each)"
    python3 -I -c '
import sys
for f in sys.argv[1:]:
    d = open(f, "rb").read(); i = n = pad = 0
    while i < len(d):
        if d[i] != 1: pad += 1; i += 1; continue
        c = d[i+2] | d[i+3] << 8; n += 1; i += c + 1
    print("%-40s %6d bytes %4d blocks %5d padding bytes" % (f, len(d), n, pad))' "$elfdir/seed/elf.lda" olf.lda
    echo "-- LNKX11's REL files against 11-tools' (TOPS-20, 1982)"
    for m in lnkx11 lnkxex; do
        printf '%s.rel: ' $m; python3 -I "$here/pdp10cmp.py" rel $(newest elf/elf/$m.rel) "$F/$m.rel" | head -1
    done
    echo "-- LNKX11.SAV's high segment against 11-tools' lnkx11.shr (TOPS-10, 1972)"
    python3 -I "$here/pdp10cmp.py" shr $(newest elf/elf/lnkx11.sav) "$F/lnkx11.shr" | command grep -v '^          ' || true
    if [ -n "$macy" ]; then
        echo "-- MACY11's objects, linked by LNKX11 (YLF.LDA), against OLF.LDA"
        cmp olf.lda ylf.lda && echo "byte for byte identical" || python3 "$elfdir/tools/ldadiff.py" olf.lda ylf.lda "$elfdir/seed/elf.sym" | tail -3 || true
        echo "-- MACY11 on the original elftc (MACN11's .sbhed):"
        sed -n '/^\*YTCO/,/ERRORS DETECTED/p' build.txt | head -20
    fi
} > checks.log 2>&1
cat checks.log
[ -n "$ok" ]
