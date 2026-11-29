; After DUMPER: the system files, the accounts, the configuration and the
; host table, then a shutdown.  Each rule waits for the previous command's
; own output ("\n$" would also match the "$$" of ^ECREATE's subcommands)
; and sends a little after it.
; FTPSER comes with protection 777700: the FTP listener FTSCTL's CRJOB
; then fails ("Execute access required").
expect "\n$" send after=5M "SET FILE PROTECTION PS:<SYSTEM>FTPSER.EXE 777752\r"; continue
; FTSCTL (the FTP listener) takes a connection that comes within ~5 s of
; the last one before it has a job for it, and leaves it hanging (no
; greeting: a TENEX SNDMSG to two users here loses the second).  Ours: its
; main loop's first call, PUSHJ P,CHKLGO (a POPJ), at 207 becomes PUSHJ
; P,GETJOB (234), so the job is made before the listener is looked at.
expect "FTPSER.EXE.1 [OK]" send after=5M "GET SYS:FTSCTL.EXE\rDEPOSIT 207 260740000234\rSAVE PS:<SUBSYS>FTSCTL.EXE\r"; continue
expect " Saved" send after=5M "COPY PS:<SYSTEM>AN-MONSML.EXE PS:<SYSTEM>MONITR.EXE\r"; continue
expect "MONITR.EXE.1 [OK]" send after=5M "\005CREATE PS:<OPERATOR>\rPASSWORD OPERATOR\r\r"; continue
expect "$$\r\n$" send after=5M "\005CREATE PS:<GUEST>\rPASSWORD SECRET\rWORKING 2000\rPERMANENT 2000\r\r"; continue
do media/files.do
expect "^Z" send after=5M "\005CEASE +0:0:1\r"; continue
expect "Shutdown complete" exit
continue
