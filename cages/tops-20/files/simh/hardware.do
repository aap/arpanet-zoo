; UTAH-20: TOPS-20AN Release 4 (BB-5254D, "TOPS-20AN Monitor 4") on a KL10
; model B (the AN monitors are built for extended addressing: on a model A
; they stop at once with BUGHLT NOXADR), 1 MW, RH20 with one RP06 (PS:),
; RH20 with a TU45 (MTA0:), DTE20 front end (simulated RSX-20F console),
; LP20, AN20 IMP interface (devices 520/524, IMP 4 host 3).
set console wru=034
set cpu 1024k kl10b
set tua rh20
set rpa rh20
set rpa0 rp06
set cty rsx20
set lpt disable
; terminal lines of the front end: telnet to this port
set tty enable
set tty lines=8
attach tty -U %TTYPORT%
attach lp20 -n printer.txt
attach rpa0 media/ps.rp06
set an enable
do media/net.do
do media/debug.do
