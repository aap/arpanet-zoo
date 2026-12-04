; Boot from the RP06: BOOT loads <SYSTEM>MONITR.EXE (the AN monitor)
do simh/hardware.do
load -c %BOOTEXB%
expect "BOOT>" send "\r"; continue
