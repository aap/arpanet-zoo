#!/bin/sh
# Build ELF-I, ISI VOICE configuration, from the SAIL copies in the ELF
# repository (github.com/pdp11/elf-operating-system), with Rhialto's macro11
# standing in for MACN11 and tools/link11.py for LNKX11.  README.md says what
# and why; modules.txt lists the modules, the copies used and the reasons;
# elf-src.diff holds every edit to the source.
#
#   build.sh [-s ELF-REPO] [-a MACRO11] [-t HOSTS.m11] [-o OUTDIR]
#   build.sh --check [-s ELF-REPO] [-a MACRO11]
#   build.sh --seed [-s ELF-REPO] [-a MACRO11]
#
#   --check rebuilds with the seed's host table (seed/elftbl-hosts.m11) into
#       a temporary directory and compares the image with seed/elf.lda: says
#       "identical" or lists the differing words (tools/ldadiff.py)
#   --seed  rebuilds the seed (seed/: elf.lda, elf.map, elf.sym, MANIFEST)
#       with the table in seed/elftbl-hosts.m11
#
#   -s  the ELF repository (or its files/ directory)
#       default: $ARPA_EXT/elf-operating-system, ARPA_EXT defaulting to the
#       repository's run/ext (what `arpa build` fetched)
#   -a  macro11: the program, or its source directory (built with make if
#       the program is not there yet); default: $ARPA_EXT/macro11
#   -t  a host table to assemble in place of the historical one (the $DFH
#       and $DFDIR lists as `arpa gen` writes them, run/gen/elftbl-hosts.m11);
#       default: the table of the source (ISI's, 1974)
#   -o  output directory, default ./elf-build
#
# Output (the same inputs give byte-identical files):
#   src.pristine/  the SAIL files converted to text (tools/sailtext.py)
#   src/           what was assembled: src.pristine + elf-src.diff (+ -t)
#   lst/X.lst      macro11 listing per object (the date line removed)
#   obj/X.obj      RT-11 object modules
#   elf.lda        the linked image, absolute loader format, start 007764
#   elf.map        link map: modules, addresses, globals with references
#   elf.sym        symbol file: address, name, module, g/l (tools/elfsym.py)
#   MANIFEST       sources, versions, sha256 of everything, reasons
#   build.log      what the assembler and the linker said
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mode=build
case ${1:-} in
--check) mode=check; shift ;;
--seed) mode=seed; shift ;;
esac
repo=$(cd "$here/../.." && pwd)
ext=${ARPA_EXT:-$repo/run/ext}
elf=$ext/elf-operating-system
m11=$ext/macro11
table=
out=elf-build
while getopts s:a:t:o:h o; do
    case $o in
    s) elf=$OPTARG ;;
    a) m11=$OPTARG ;;
    t) table=$OPTARG ;;
    o) out=$OPTARG ;;
    *) sed -n '2,41s/^# \{0,1\}//p' "$0"; exit 2 ;;
    esac
done
die() { echo "build.sh: $*" >&2; exit 1; }
if [ $mode != build ]; then
    [ -z "$table" ] || die "--$mode uses the seed's table, not -t"
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/elf-build.XXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    sh "$0" -s "$elf" -a "$m11" -t "$here/seed/elftbl-hosts.m11" -o "$tmp/b" > "$tmp/out" 2>&1 \
        || { cat "$tmp/out"; die "build failed"; }
    if [ $mode = seed ]; then
        for f in elf.lda elf.map elf.sym MANIFEST; do cp "$tmp/b/$f" "$here/seed/$f"; done
        echo "seed written: $here/seed"
        exit 0
    fi
    if python3 "$here/tools/ldadiff.py" "$here/seed/elf.lda" "$tmp/b/elf.lda" "$here/seed/elf.sym"; then
        echo "identical: the build gives seed/elf.lda word for word ($(sha256sum "$tmp/b/elf.lda" | cut -c1-16))"
        exit 0
    fi
    exit 1
fi
[ -d "$elf/files" ] && elf=$elf/files
[ -f "$elf/olfasm.run[tmp,tvr]119" ] || die "$elf: not the ELF repository's files/ (no olfasm.run[tmp,tvr]119)"
if [ -d "$m11" ]; then
    [ -x "$m11/macro11" ] || (cd "$m11" && make macro11 >/dev/null) || die "make macro11 in $m11 failed"
    m11=$m11/macro11
fi
[ -x "$m11" ] || die "$m11: no macro11"
[ -z "$table" ] || [ -f "$table" ] || die "$table: no such host table"
for t in python3 patch sha256sum; do command -v $t >/dev/null || die "needs $t"; done
case $table in ''|/*) ;; *) table=$(pwd)/$table ;; esac
case $m11 in /*) ;; *) m11=$(pwd)/$m11 ;; esac
case $elf in /*) ;; *) elf=$(pwd)/$elf ;; esac
tools=$here/tools
mkdir -p "$out"
out=$(cd "$out" && pwd)
cd "$out"
rm -rf src.pristine src lst obj elf.lda elf.map elf.sym MANIFEST build.log
mkdir src.pristine src lst obj
mods() { command grep -v '^#' "$here/modules.txt" | command grep .; }

# 1. SAIL text -> plain text
mods | while read obj mac mod file why; do
    python3 "$tools/sailtext.py" "$elf/$file" "src.pristine/$mod.m11"
done
cp src.pristine/*.m11 src/
# 2. the edits (each with its reason in the diff's header)
patch -s -p0 -i "$here/elf-src.diff" || die "elf-src.diff does not apply"
rm -f src/*.orig
[ -z "$table" ] || python3 "$tools/elftbl.py" src/elftbl.m11 "$table"

# 3. assemble: object = [voimac +] module, as olfasm.run[tmp,tvr]119.  -e LC:
# no folding to upper case, MACN11's default at ISI
msgs=0
: > build.log
for o in $(mods | awk '$1 != "-" {print $1}'); do
    set -- $(mods | awk -v o=$o '$1 == o {print $2, $3}')
    if [ "$1" = - ]; then in="$2.m11"; else in="$1.m11 $2.m11"; fi
    (cd src && "$m11" -rt11 -e LC -o ../obj/$o.obj -l ../lst/$o.lst $in) > lst/$o.err 2>&1 || true
    # the listing's page header carries the date and time of the run
    sed -E 's/  [A-Z][a-z]+day [0-9]{1,2}-[A-Z][a-z]{2}-[0-9]{4} [0-9]{2}:[0-9]{2}$//' lst/$o.lst > lst/$o.tmp
    mv lst/$o.tmp lst/$o.lst
    n=$(command grep -c . lst/$o.err || true)
    msgs=$((msgs + n))
    printf '%-7s %-22s %d messages\n' $o "$in" $n >> build.log
    cat lst/$o.err >> build.log
    rm lst/$o.err
done

# 4. link, as olflin.run[tmp,tvr]119: OLF,OLF<VOIDIS,...,VOIRK/B:4000/U/E
objs=$(mods | awk '$1 != "-" {printf "obj/%s.obj ", $1}')
if python3 "$tools/link11.py" -b 4000 -o elf.lda -m elf.map -y elf.sym -l lst $objs >> build.log 2>&1; then
    linked=1
else
    linked=0
fi

# 5. the manifest
sum() { sha256sum "$1" | cut -c1-64; }
{
    echo "# ELF-I, ISI VOICE configuration: build manifest (cages/elf/build.sh)"
    if git -C "$elf" rev-parse HEAD >/dev/null 2>&1; then
        echo "elf-operating-system: commit $(git -C "$elf" rev-parse HEAD)"
    else
        echo "elf-operating-system: not a git checkout"
    fi
    echo "macro11: $("$m11" -h 2>&1 | sed -n 's/^ *Version //p' | head -1)"
    echo "macro11 options: -rt11 -e LC"
    echo "linker: tools/link11.py $(sum "$tools/link11.py")"
    echo "converter: tools/sailtext.py $(sum "$tools/sailtext.py")"
    echo "edits: elf-src.diff $(sum "$here/elf-src.diff")"
    if [ -n "$table" ]; then
        echo "host table: $(basename "$table") $(sum "$table") (in place of the historical one, tools/elftbl.py)"
    else
        echo "host table: historical (elftbl.o11[tmp,tvr]119 as it is)"
    fi
    echo
    echo "# object module SAIL-file sha256(SAIL-file) sha256(converted) sha256(assembled) edited why"
    mods | while read obj mac mod file why; do
        if cmp -s src.pristine/$mod.m11 src/$mod.m11; then ed=no; else ed=yes; fi
        echo "$obj $mod $file $(sum "$elf/$file") $(sum src.pristine/$mod.m11) $(sum src/$mod.m11) $ed $why"
    done
    echo
    echo "# outputs"
    for f in elf.lda elf.map elf.sym obj/*.obj lst/*.lst; do
        [ -f "$f" ] && echo "$(sum "$f") $f"
    done
    echo
    echo "assembler messages: $msgs"
} > MANIFEST
tail -1 build.log
echo "assembler messages: $msgs; output in $out"
[ $linked = 1 ] || die "link failed (build.log)"
[ $msgs = 0 ] || die "$msgs assembler messages (build.log)"
exit 0
