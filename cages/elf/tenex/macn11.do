; MACN11 on System C (cages/elf/tenex/macn11-check.sh): boot from the packs,
; make <ELF>, load MACN11.MAC and the ELF sources from %SRCTAPE% with DUMPER,
; RUNFIL BUILD.CMD (MACRO 53A assembles MACN11, LOADER 57 loads it, START;
; MACN11 assembles the 18 ELF objects and the original elftc), dump <ELF> to
; %OUTTAPE%, halt TENEX and leave the simulator.  Run from tenex-zoo's
; system-c/.  Made from tenex-zoo's userland/rebuild.do, whose notes apply:
; all expect rules are armed at once, so a string must not occur in the
; output before the moment it is meant for.
send delay=1M
set console log=%LOG%
do simh/hardware.do
attach -r mta0 %SRCTAPE%
expect "TENEX IN OPERATION" send after=50M "\003"; continue
expect "\n@" send "LOGIN OPERATOR OPERATOR 1\r"; continue
expect "\n@" send "ENABLE OPERATOR\r"; continue
; ^ECREATE: [NEW] (or [OLD] on a second run), the superpassword, then the
; subcommand DISK (storage limit, pages) and an empty line, and confirm.
expect "\n!" send "\005CREATE ELF ELF,\r"; continue
expect "[SUPERPASSWORD:]" send "GUESS\r"; continue
expect "\n!!" send "DISK 20000\r"; continue
expect "\n!!" send "\r"; continue
expect "[CONFIRM]" send "\rCONNECT ELF\r"; continue
; an empty <ELF> (on a second run: all versions of everything deleted
; and expunged; in an empty directory DELETE says " ?"), then the sources,
; from the tape, into it
expect "CONNECT ELF\r\n!" send "DELETE *.*;*\r"; continue
expect "DELETE *.*;*\r" send after=20M "EXPUNGE\r"; continue
expect "EXPUNGE\r\n!" send "DUMPER\r"; continue
expect "DUMP, LOAD, CHECK, OR SINGLE?" send "L"; continue
expect "SPECIFIC USERS?" send "N"; continue
expect "INTO SAME DIRECTORY(S)?" send "Y"; continue
expect "TYPE MAG TAPE UNIT NUMBER:" send "0"; continue
expect "TYPE N IF NO MORE:" send "N"; continue
; the build: RUNFIL types BUILD.CMD at an EXEC of its own (not enabled;
; BUILD.CMD enables it for its moment in <SYSTEM>, see mksrc.sh)
expect "DONE.\r\n!" send "RUNFIL\r"; continue
expect "COMMANDS FROM FILE:" send "BUILD.CMD\r"; continue
; out: DUMPER, not enabled, dumps the connected directory, <ELF>; then
; it waits for LPT:, which System C does not have: two control-C, and
; ../lib/dumphalt.do (see there) gets the EXEC back and halts TENEX
expect "FINISHED.\r\n!" send "DISABLE\r"; continue
expect "DISABLE\r\n@" detach mta0; attach -q mta0 %OUTTAPE%; send "DUMPER\r"; continue
expect "DUMP, LOAD, CHECK, OR SINGLE?" send "D"; continue
expect "TYPE IDENTIFICATION INFO:" send "ELF MACN11\r"; continue
expect "TYPE MAG TAPE UNIT NUMBER:" send "0"; continue
expect "TOTAL PAGES DUMPED =" send after=30M "\003\003"; do ../lib/dumphalt.do; continue
do simh/diskboot.do
continue
