#!/bin/sh
# The Linux host's processes, run by the linux cage in the node's window:
# linux-ncp's ncpd (in the background, its log ncpd.log) and the mail server
# for TENEX's SNDMSG (in the foreground, mail in mail/USER).  Control-C ends
# the mail server; ncpd is then stopped too.  Environment: arpa's node
# environment (ARPA_IMPPORT, ARPA_HOSTPORT) and LINUXNCP (the linux-ncp tree).
cd "$ARPA_NODEDIR" || exit 1
rm -f ncp.sock client.*
mkdir -p mail
NCP=$PWD/ncp.sock; export NCP
"$LINUXNCP/src/ncpd" "${ARPA_IMPHOST:-127.0.0.1}" "$ARPA_IMPPORT" "$ARPA_HOSTPORT" 2>> ncpd.log &
N=$!
trap 'kill $N 2>/dev/null; wait $N; echo "ncpd stopped"; exit 0' INT TERM HUP
i=0; while [ ! -S ncp.sock ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i+1)); done
echo "ncpd (pid $N): IMP $ARPA_IMP at UDP $ARPA_IMPPORT, here $ARPA_HOSTPORT; log $PWD/ncpd.log"
"$LINUXNCP/apps/ncp-mailsrv" -d "$PWD/mail" &
M=$!
# (the mail server can sit in a call to an ncpd that is already gone: after 3 s it is killed)
trap 'kill $M $N 2>/dev/null; (sleep 3; kill -9 $M $N 2>/dev/null) & wait $M $N; echo "ncpd and mail server stopped"; exit 0' INT TERM HUP
wait $M
kill $N 2>/dev/null; wait $N
echo "mail server ended; ncpd stopped"
