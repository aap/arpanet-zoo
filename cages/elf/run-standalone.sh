#!/bin/sh
# Run ELF-I on the simh PDP-11 without a network: the console is ELF's
# terminal.  ELF prints its herald and "#"; "?" lists the commands, "S" says
# "IMP IS DOWN." (there is no IMP).  Control-E stops the simulator, "q" at
# its sim> prompt leaves.
#
#   run-standalone.sh [-p PDP11] [-i IMAGE.lda] [-n] [-x]
#
#   -p  the simh pdp11 with the II device (patches/pdp11-ii.patch); default:
#       $PDP11, else the repository's run/ext/open-simh/BIN/pdp11
#   -i  the image; default: seed/elf.lda (prebuilt, from build.sh --seed);
#       elf-build/elf.lda after a build.sh of your own
#   -n  no idle detection (simh then burns a full core while ELF idles)
#   -x  write the simh command file to standard output and stop
#
# Without the II device ELF halts at once (its first access to the IMP
# interface traps).  On a network: README.md, "On the ARPANET".
set -eu
here=$(cd "$(dirname "$0")" && pwd)
pdp11=${PDP11:-$here/../../run/ext/open-simh/BIN/pdp11}
img=$here/seed/elf.lda
idle=idle
show=
while getopts p:i:nxh o; do
    case $o in
    p) pdp11=$OPTARG ;;
    i) img=$OPTARG ;;
    n) idle=noidle ;;
    x) show=1 ;;
    *) sed -n '2,19s/^# \{0,1\}//p' "$0"; exit 2 ;;
    esac
done
[ -f "$img" ] || { echo "run-standalone.sh: no image $img" >&2; exit 1; }
case $img in /*) ;; *) img=$(pwd)/$img ;; esac
ini=$(mktemp "${TMPDIR:-/tmp}/elf-XXXXXX.ini")
trap 'rm -f "$ini"' EXIT
cat > "$ini" <<EOF
; ELF-I, ISI VOICE configuration, stand-alone (cages/elf/run-standalone.sh)
set cpu 11/45
set cpu 64k
set cpu $idle
; the KW11-P is ELF's clock; the KW11-L line clock stays on as simh's
; calibrated timer (idle detection), ELF never enables its interrupt
set pclk enabled
; two more terminals at 176500 and 176510 (ELF's terminals 3 and 2)
set dli enabled
set dli lines=2
; the ISI IMP interface at 164000, not attached: "IMP IS DOWN."
set ii enabled
load $img
echo
echo ELF-I (ISI VOICE).  ^E then q leaves simh.  NUL (^@) is ELF's escape
echo character from a connection back to its "#".
echo
; ELF types its herald only after a first key: give it one
send after=2000000,"\r"
go
EOF
if [ -n "$show" ]; then cat "$ini"; exit 0; fi
[ -x "$pdp11" ] || { echo "run-standalone.sh: no simh pdp11 at $pdp11 (-p)" >&2; exit 1; }
"$pdp11" "$ini"
