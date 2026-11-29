; Fresh install from the TOPS-20AN V4 installation tape BB-5254D-BM (TAPES):
; MTBOOT loads the AN monitor from tape file 0, which makes a new PS: on the
; RP06; the mini-EXEC GETs the EXEC from tape file 1; DLUSER (file 2) loads the
; directory data (file 3); DUMPER (file 4) restores <NEW-SYSTEM> and
; <NEW-SUBSYS> from the saveset (file 5) into <SYSTEM> and <SUBSYS>.
attach -r tua -f e11 %TAPES%/BB-5254D-BM.tap
load -c -b %TAPES%/mtboot.exb
expect "MTBOOT >" send "/L\r"; continue
expect "MTBOOT >" send "/G143\r"; continue
expect "REPLACE THE FILE SYSTEM ON THE PUBLIC STRUCTURE?" send "Y\r"; continue
expect "DEFINE THE PUBLIC STRUCTURE?" send "Y\r"; continue
expect "HOW MANY PACKS ARE IN THIS STRUCTURE:" send "1\r"; continue
expect "IS LOGICAL PACK # 0 MOUNTED:" send "0,0\r"; continue
expect "DEFAULT SWAPPING SPACE?" send "Y\r"; continue
expect "DEFAULT SIZE FRONT END FILE SYSTEM?" send "Y\r"; continue
expect "DEFAULT SIZE BOOTSTRAP AREA?" send "Y\r"; continue
expect "WRITE A SET OF PROTOTYPE BAT BLOCKS?" send "Y\r"; continue
expect "NO SYSJOB" send after=2M "\003"; continue
; the first GET reads tape file 0 (the monitor) and fails; reset, the EXEC
expect "MX>" send "G"; continue
expect "ET FILE " send "MTA0:\r"; continue
expect "MX>" send "R"; continue
expect "ESET" send "\r"; continue
expect "MX>" send "G"; continue
expect "ET FILE " send "MTA0:\r"; continue
expect "MX>" send "S"; continue
expect "TART" send "\r"; continue
expect "\n@" send "ENABLE\r"; continue
expect "\n$" send "RUN MTA0:\r"; continue
expect "DLUSER>" send "LOAD MTA0:\r"; continue
expect "DLUSER>" send "EXIT\r"; continue
expect "\n$" send "RUN MTA0:\r"; continue
expect "DUMPER>" send "TAPE MTA0:\r"; continue
expect "DUMPER>" send "SILENCE\r"; continue
; file 5 holds three savesets with no tape mark between them: NEW-SYSTEM,
; NEW-SUBSYS, UETP.LIB; each RESTORE goes on with the next one
expect "DUMPER>" send "RESTORE PS:<NEW-SYSTEM>*.*.* PS:<SYSTEM>*.*.*\r"; continue
expect "DUMPER>" send "RESTORE PS:<NEW-SUBSYS>*.*.* PS:<SUBSYS>*.*.*\r"; continue
; Expect rules are all active at once, and a rule matches only output
; that came after the last match: from here on the rules are defined only
; when DUMPER is left (simh/post.do)
expect "DUMPER>" send "EXIT\r"; do simh/post.do
