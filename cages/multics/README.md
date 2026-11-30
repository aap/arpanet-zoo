# Multics cage

DPS8M running the public Multics MR12.8 QuickStart, as ARPANET host 6
(MIT-MULTICS) on IMP 6.

The guest does not speak NCP.  The ARPANET host is linux-ncp's ncpd; the
visitor's NCP TELNET connection ends at ncp-telnet, and `fep-line.py` carries
the byte stream to DPS8M's HSLA terminal port.  This is the same last-hop
pattern as Kurt Hamm's FEP layer, with Angelo's ncpd and ncp-telnet.

## Install

    ./arpa build
    ./arpa install mit-multics

`install` downloads the QuickStart zip, checks its SHA-256, runs
`site_setup.sh`, runs `dps8 configure.ini` (several minutes), and leaves the
installed disks under `run/nodes/mit-multics/media/`.  Nothing is downloaded
at start.

The zip and root.dsk are not in the repository.

## Settings

In `network.local.json` (never in the repository):

    "settings": {
      "multics": {
        "system_name": "MIT Project MAC Multics",
        "account": "Iccc",
        "password": "…",
        "opc_password": "…",
        "max_simh_line": 7
      }
    }

`opc_password` is the password on DPS8M's loopback OPC console; the cage uses
it to shut Multics down.  `max_simh_line` is the v1 visitor-line policy (DPS8M
itself has 32 HSLA channels).

## Ports

`ARPA_TTYPORT` is DPS8M's HSLA port (bound to 127.0.0.1).  `ARPA_CONSOLEPORT`
is the OPC console port (bound to 127.0.0.1).  Neither is a visitor path; the
terminal port is an internal last hop and `arpa tty` returns nothing for this
cage.  Visitors enter through NCP.

## Start and stop

`run.sh` starts DPS8M, waits for the Multics salutation, then starts ncpd and
the FEP listener.  DPS8M is the foreground system; ncpd and the FEP listener
are background children.  `ncp-telnet -s` is a long-lived listener: it
accepts one NCP connection at a time, forks a child to serve it with its own
`fep-line.py`, and immediately listens again.  Several visitors can therefore
be in Multics at once, each on a different HSLA line.  The shell loop around
the listener only restarts the listener if it exits.

Multics project `SysEng` is installed with the `multip` attribute in both the
SAT and the PDT, so the same visitor account can be logged in more than once.
`max_simh_line` remains the line policy: with the default 7, lines d.h008 and
above get the busy message.

`stop` uses the OPC console: `logout * * *`, `shut`, `die`, `yes`, then
`quit` at the simulator prompt.  This is the tested Multics shutdown
sequence; local console input is not used for Multics commands.

## Known limits

- The FEP listener is single-process but multi-session; each visitor gets a
  separate NCP child and a separate HSLA line.  The line cap is policy
  (`max_simh_line`), not a DPS8M limit.
- The guest is Multics MR12.8 from public media, not a recovered 1972 MIT
  Multics; the site name is cosmetic.
- The Multics side is a terminal last hop, not a native NCP implementation.
