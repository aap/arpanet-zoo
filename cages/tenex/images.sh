#!/bin/sh
# Ready-to-run disk images, so that nothing has to be installed first.
#   images.sh unpack FILE   put the packs of FILE (tenex-zoo-images.tar.xz) in
#                           place; then system-c/run.sh, sri-ai/run.sh and
#                           sumex/run.sh boot the systems.  Needs ./setup.sh.
#   images.sh pack [FILE]   make FILE from the installed systems.  They must
#                           be installed from the seeds and halted properly.
# The images hold what "run.sh install" leaves on the packs (and SUMEX's
# drums); the tapes are made again by the first run.sh.  The files are sparse:
# about 1 GB long, a few MB of data.
cd "$(dirname "$0")" || exit 1
SYSTEMS="system-c sri-ai sumex"
case "$1" in
pack)
    F=${2:-tenex-zoo-images.tar.xz}; L=
    for s in $SYSTEMS; do
        [ "$(cat $s/media/installed-mon 2>/dev/null)" = "$PWD/seed/$s" ] ||
            { echo "$s is not installed from seed/$s: left out"; continue; }
        for p in $(pgrep -x pdp10-ka; pgrep -x pdp10-ki); do
            [ "$(readlink /proc/$p/cwd)" = "$PWD/$s" ] && { echo "$s is running (pid $p)"; exit 1; }
        done
        L="$L $(ls $s/media/pack* $s/media/drum* $s/media/tenex-end 2>/dev/null | tr '\n' ' ')"
    done
    [ -n "$L" ] || { echo "nothing to pack"; exit 1; }
    tar -cSf - $L | xz -6 > "$F" || exit 1
    ls -l "$F" ;;
unpack)
    F=${2:?usage: images.sh unpack FILE}
    [ -x "${PDP10KA:-ext/ka10-simh/BIN/pdp10-ka}" ] || { echo "run ./setup.sh first"; exit 1; }
    xz -dc "$F" | tar -xSf - || exit 1
    for s in $SYSTEMS; do
        ls $s/media/pack0.* > /dev/null 2>&1 || continue
        # the packs hold the seed's monitor; the boot tape is made again
        echo "$PWD/seed/$s" > $s/media/installed-mon
        rm -f $s/media/boot-mon
        echo "$s: ready ($s/run.sh)"
    done ;;
*)  sed -n '2,10p' "$0"; exit 1 ;;
esac
