; Fresh install of TOPS-20AN Release 4 from DEC's installation tape
; (simh/install.do, simh/post.do); ends with a shutdown and leaves simh.
send delay=1M
do simh/hardware.do
do simh/install.do
continue
