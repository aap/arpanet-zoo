# Sigma 7 cage

SDS/XDS Sigma 7 running CP-V F00 from the public
[kenrector/sigma-cpv-kit](https://github.com/kenrector/sigma-cpv-kit), as
ARPANET host 1 (UCLA-NMC) on IMP 1.

The guest does not speak NCP.  The ARPANET host is linux-ncp's ncpd; the
visitor's NCP TELNET connection ends at ncp-telnet, and `fep-line.py` carries
the byte stream to SIMH's Sigma mux port.  This is the same FEP/terminal
last-hop pattern as the Multics cage, with Angelo's ncpd and ncp-telnet.

## Install

    ./arpa build
    ./arpa install ucla-nmc

`install` downloads the CP-V F00 RAD kit, checks its SHA-256, extracts rad,
sys1 and sys2, and writes `f00rad.simh`.  Nothing is downloaded at start.

The kit and the disk images are not in the repository.

## Settings

In `network.local.json` (never in the repository):

    "settings": {
      "sigma": {
        "max_simh_line": 7,
        "cpv_date": "06/13/86"
      }
    }

`max_simh_line` is the visitor-line policy: SIMH's mux has 64 lines, but CP-V
only has the first eight usable terminal lines.  `cpv_date` is the date typed
at the CP-V boot prompt.

## Ports

`ARPA_TTYPORT` is the SIMH Sigma mux port (bound to 127.0.0.1 with an ACL for
127.0.0.1).  `ARPA_CONSOLEPORT` is the SIMH console telnet port (bound to
127.0.0.1); `sigma-console.py` uses it to answer the CP-V boot questions and
then relays the console, so `arpa console` works.  Neither is a visitor path;
`arpa tty` returns nothing for this cage.  Visitors enter through NCP.

## Start and stop

`run.sh` starts SIMH (which waits for a console telnet connection), starts
`sigma-console.py`, waits for the `sigma.ready` file after CP-V reaches its
login prompt, then starts ncpd and one long-lived `ncp-telnet -s` listener.
The shell loop only re-arms the listener if it dies.  SIMH is always running;
each visitor gets a fep-line child and a mux line.

The default f00 system has the `:SYS,LBE` account without a password.  A
visitor logs in at `LOGON PLEASE:` with `:SYS,LBE`; `BYE` logs out.  CP-V
accepts several concurrent logins, so the FEP can serve several visitors.

`stop` uses the CP-V operator console: Ctrl-P, `ZAP`, waits for the machine to
halt, then exits SIMH.  The CP-V ZAP takes the same slow window as Kurt's
script.

## Historical boundary

This is a real Sigma 7 emulator with public CP-V media in the historically
correct host slot; it is not recovered UCLA-NMC/SEX software.  The terminal
last hop is emulator TCP, not a native NCP stack.
