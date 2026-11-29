#!/bin/sh
# media/files.do for the install: types <SYSTEM>4-CONFIG.CMD (from
# 4-config.cmd) and <SYSTEM>HSTNAM.TXT (the net's host table,
# ../userland/hosts.txt, with UTAH-20 as TOPS20 instead of the DEC that
# TENEX's host table loader needs) into the system with COPY TTY:, each
# file as one send ending with ^Z.  The first COPY follows the ^ECREATEs.
cd "$(dirname "$0")" || exit 1
if [ -n "$HSTNAM" ]; then tr -d '\r' < "$HSTNAM" > media/hstnam.txt || exit 1
else tr -d '\r' < ../userland/hosts.txt | sed '/^304,UTAH-20,/s/,DEC,/,TOPS20,/' > media/hstnam.txt || exit 1; fi
printf 'TIMEZONE 7\nHOST %s\n' "${HOSTNUM:-304}" > media/4-config.cmd
{
w='$$\r\n$'
for f in media/4-config.cmd:4-CONFIG.CMD media/hstnam.txt:HSTNAM.TXT; do
    printf 'expect "%s" send after=5M "COPY TTY: PS:<SYSTEM>%s\\r"; continue\n' "$w" "${f#*:}"
    printf 'expect "=> <SYSTEM>%s" send "' "${f#*:}"
    while IFS= read -r l; do printf '%s\\r' "$l"; done < ${f%%:*}
    printf '\\032"; continue\n'
    w='^Z'
done
} > media/files.do
