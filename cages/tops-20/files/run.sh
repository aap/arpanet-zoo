#!/bin/sh
# UTAH-20: TOPS-20AN Release 4 (DEC's TOPS-20AN V4 installation tape BB-5254D,
# "TOPS-20AN Monitor 4(3247)") on a KL10 model B with an RP06, a TU45, the
# front end's terminal lines and an AN20 IMP interface (IMP 4, host 3 =
# 304 octal = 196).
#   run.sh install   fresh RP06 from the tapes; ends with a shutdown
#   run.sh           boot from the RP06; the operator's console is here
#   run.sh nettest   with net: boot, FTP, mail and TELNET with PEER (a TENEX;
#                    BBN-TENEX), console in LOG; ends with a shutdown (nettest.sh)
# "net" as a further argument connects the AN20 to IMP 4 (../net/imp.sh 4).
# DEC's files are not part of this repository: TAPES=dir (default ./tapes)
# must hold BB-5254D-BM.tap, mtboot.exb and boot.exb for the install
# (tapes/README.md); a boot needs only boot.exb, from TAPES or, on a
# system unpacked from a release image (arpa images fetch), media/boot.exb.
# PORTOFFSET=n moves the TCP and UDP ports.  Terminal lines: telnet
# localhost 12349+n.  SIM=file runs another build of the KL10 simulator.
# arpanet-zoo gives TTYPORT=port, ANLINK=local:host:remote (the AN20's UDP
# link), HSTNAM=file (the host table) and HOSTNUM=octal (the own address).
# Stop: log in as OPERATOR (password OPERATOR), ENABLE, ^ECEASE +0:0:1,
# wait for "Shutdown complete", then ^\ (twice if needed) and quit.
cd "$(dirname "$0")" || exit 1
NET=; MODE=
for a in "$@"; do case "$a" in net) NET=1;; *) MODE=$a;; esac; done
SIM=${SIM:-../ext/ka10-simh/BIN/pdp10-kl}
[ -x "$SIM" ] || { echo "KL10 simulator not built: run ../setup.sh"; exit 1; }
TAPES=$(cd "${TAPES:-tapes}" 2>/dev/null && pwd) || TAPES=
if [ "$MODE" = install ]; then
    [ -n "$TAPES" ] || { echo "no TAPES directory (tapes/README.md)"; exit 1; }
    for f in BB-5254D-BM.tap mtboot.exb boot.exb; do
        [ -s "$TAPES/$f" ] || { echo "missing $TAPES/$f (tapes/README.md)"; exit 1; }
    done
fi
# BOOT (loads <SYSTEM>MONITR.EXE from the RP06): DEC's file, from TAPES or the image's copy
if [ -n "$TAPES" ] && [ -s "$TAPES/boot.exb" ]; then BOOTEXB=$TAPES/boot.exb
elif [ -s media/boot.exb ]; then BOOTEXB=$PWD/media/boot.exb
elif [ "$MODE" != install ]; then echo "no boot.exb in ${TAPES:-tapes} or media (tapes/README.md)"; exit 1
fi
O=${PORTOFFSET:-0}
TTYPORT=${TTYPORT:-$((12349+O))}
export TAPES TTYPORT BOOTEXB
mkdir -p media
# UTAH-20 is host 3 on IMP 4: the IMP's host interface 4 listens on
# 26051+n and sends to 26052+n (../net/imp.sh).
if [ -n "$NET" ]; then
    printf 'attach an %s\n' ${ANLINK:-$((26052+O)):localhost:$((26051+O))} > media/net.do
else
    : > media/net.do
fi
[ -e media/debug.do ] || : > media/debug.do
case "$MODE" in
    install) ./mkfiles.sh || exit 1
             : > media/ps.rp06; : > printer.txt
             $SIM install.do && touch media/installed ;;
    "")      [ -e media/installed ] || { echo "not installed: run.sh install"; exit 1; }
             $SIM boot.do ;;
    nettest) [ -e media/installed ] || { echo "not installed: run.sh install"; exit 1; }
             PEER=${PEER:-BBN-TENEX} LOG=${LOG:-$PWD/nettest.log} WAITMAIL=${WAITMAIL:-1500M}
             export PEER LOG WAITMAIL
             $SIM nettest.do ;;
    *)       echo "run.sh [install|nettest] [net]"; exit 1 ;;
esac
