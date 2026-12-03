; ELF built on System C with the original tools (cages/elf/tenex/build-on-tenex.sh):
; boot from the packs, make <ELF> empty, load the tape %SRCTAPE% (MACN11,
; LNKX11/LNKXEX, the ELF sources, ELF's own OLFLIN.RUN, BUILD.CMD) with
; DUMPER, RUNFIL BUILD.CMD (MACRO 53A assembles MACN11 and LNKX11, LOADER 57
; loads them, SSAVE; MACN11 assembles the 18 objects; then ELF's olflin.run,
; verbatim, runs LNKX11.SAV and links OLF.LDA and OLF.MAP), dump <ELF> to
; %OUTTAPE%, halt TENEX and leave the simulator.  Run from tenex-zoo's
; system-c/.  As in macn11.do (made from tenex-zoo's userland/rebuild.do):
; all expect rules are armed at once, so a string must not occur in the
; output before the moment it is meant for.
send delay=1M
set console log=%LOG%
do simh/hardware.do
attach -r mta0 %SRCTAPE%
expect "TENEX IN OPERATION" send after=50M "\003"; continue
expect "\n@" send "LOGIN OPERATOR OPERATOR 1\r"; continue
expect "\n@" send "ENABLE OPERATOR\r"; continue
expect "\n!" send "\005CREATE ELF ELF,\r"; continue
expect "[SUPERPASSWORD:]" send "GUESS\r"; continue
expect "\n!!" send "DISK 20000\r"; continue
expect "\n!!" send "\r"; continue
expect "[CONFIRM]" send "\rCONNECT ELF\r"; continue
expect "CONNECT ELF\r\n!" send "DELETE *.*;*\r"; continue
expect "DELETE *.*;*\r" send after=20M "EXPUNGE\r"; continue
expect "EXPUNGE\r\n!" send "DUMPER\r"; continue
expect "DUMP, LOAD, CHECK, OR SINGLE?" send "L"; continue
expect "SPECIFIC USERS?" send "N"; continue
expect "INTO SAME DIRECTORY(S)?" send "Y"; continue
expect "TYPE MAG TAPE UNIT NUMBER:" send "0"; continue
expect "TYPE N IF NO MORE:" send "N"; continue
expect "DONE.\r\n!" send "RUNFIL\r"; continue
expect "COMMANDS FROM FILE:" send "BUILD.CMD\r"; continue
expect "FINISHED.\r\n!" send "DISABLE\r"; continue
expect "DISABLE\r\n@" detach mta0; attach -q mta0 %OUTTAPE%; send "DUMPER\r"; continue
expect "DUMP, LOAD, CHECK, OR SINGLE?" send "D"; continue
expect "TYPE IDENTIFICATION INFO:" send "ELF LNKX11\r"; continue
expect "TYPE MAG TAPE UNIT NUMBER:" send "0"; continue
expect "TOTAL PAGES DUMPED =" send after=30M "\003\003"; do ../lib/dumphalt.do; continue
do simh/diskboot.do
continue
