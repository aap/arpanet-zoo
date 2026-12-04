# The files SU-AI needs (for an install of your own)

`arpa images fetch su-ai` gives the installed packs ready, made from
exactly these files: you need what follows only to install SU-AI yourself.

The WAITS cage runs Stanford's system from two sets of files.  The system
image you get yourself and keep outside the repository (section 1); the
network programs are in `saildart/` here (section 2; `settings.waits.saildart`
names another directory if you want to use files you fetched yourself).  Tell
arpa where the image is in your `network.local.json`:

    "settings": {"waits": {"dir": "/path/to/waits"}}

`arpa install su-ai` copies what it needs from there (the packs
copy-on-write where the file system can) and never writes into either
directory.

## 1. The WAITS system image (`settings.waits.dir`)

The image is the one of Oscar Vermeulen's ARPANET reconstruction,
github.com/obsolescence/arpanet: its script `mini/host11.sh` names the
archive (`waits.zip` from the PiDP-10 software area of obsolescence.dev)
and unpacks it into `mini/host11/`.  Get it the way that script does, or
point `dir` at an existing `mini/host11/` with the files unpacked.  The cage
uses four of the six files:

| File | Size | sha256 | What |
|---|---|---|---|
| `SYS000.ckd` | 206136832 | `5c27de0163344ae30090b3fdab15a5939762ed168aed9ab7c2b3ea7d7ac37206` | IBM 3330-2 pack 0 (simh CKD format): the file system |
| `SYS001.ckd` | 206136832 | `b1efac4917a5170cb543c4dec625e8f4ad8e0a9fae83e0796773b6a971cca93d` | pack 1 |
| `SYS002.ckd` | 206136832 | `5329d7cb32764864e7cacbcf59f4e6f7f5809d8b52219325036088e2254380a8` | pack 2 |
| `SYSTEM.DMP.K17` | 1011092 | `7ccf225c5484805b4d1f6f27f002928d80f7522a0689e7f84e668d95f1cae1ed` | the monitor, SAILDART's octal listing of `SYSTEM.DMP[K17,SYS]`, "Stanford 6.17/K 08-16-74", with DDT symbols |
| `SYSTEM.DMP.49` | 1064784 | `4a418bcebf68e27d0afdc61decd051304894725dd1e1e7e6d461570a5f7712c0` | (not used) 7.01/C of 22 Apr 1975, no symbols |
| `DISK.octal` | 571495392 | `b117511c57c2723734fbd1e62faa2e6a12f7d8f8e14fdc8fda5ec8780d365f03` | (not used) a raw WAITS disk, one word per line |

These are the files of `waits.zip` as of December 2025 (the archive itself:
156570012 bytes, sha256 `d32849a77c99953ac20e3447c056a691e56bdd30b4f1323441b16e09b4af2cb7`).
A different copy only gets a warning at install; the cage was tested with
these.

## 2. WAITS's network programs (`settings.waits.saildart`)

The packs have the monitor's NCP and the user programs (T, FTP), but not
the servers: `[NET,SYS]`, from which WAITS starts its LOGGER phantom at
boot, is missing.  SAILDART (www.saildart.org, Bruce Baumgart's archive of
the SAIL disk) has it.  The cage writes these files on a DART tape and
restores them with WAITS's own DART at install:

| File (in `saildart`) | On WAITS | Revision | Date | Size | sha256 | |
|---|---|---|---|---|---|---|
| `LOGGER.DMPr14_octal` | `LOGGER.DMP` | 14 | 1974-08-07 00:28 | 1446 words, 18798 bytes | `190c7d86839c9b7a91da5d1f008ac61c8447be0208d84375d2f8fb8cf9296c73` | **required**: the multi-logger: listens on sockets 1, 3, 23, 101 and starts the servers |
| `LISTNR.DMPr22_octal` | `LISTNR.DMP` | 22 | 1974-08-04 20:44 | 1172 words, 15236 bytes | `f4ba8df34575951b31b0ecf3c599d2a33010499669e49764d73a38772f62eaeb` | **required**: the TELNET server |
| `FTPS.DMPr16_octal` | `FTPS.DMP` | 16 | 1974-08-17 17:55 | 2750 words, 35750 bytes | `a38336d3d4021907f79a1fd26617a15523ee8dec2ef775a216fedd0bcd66a684` | **required**: the FTP server |
| `MISTNR.DMPr2_octal` | `MISTNR.DMP` | 2 | not recorded | 1164 words, 15132 bytes | `e0985064d0d5578f7dd8de0dac28025b5492db14aee627379b8af212d2ab85c9` | optional: LISTNR for IMSSS (socket 101) |
| `NAMESr12` | `NAMES` | 12 | 1974-06-07 19:09 | 3269 bytes | `a1595c0f40c68d60b6613db5246098b399dfaa464c9e359ff9a8359b769579b8` | optional: the host-name table (source) |
| `LOGGERr10` | `LOGGER` | 10 | 1974-08-07 00:28 | 36192 bytes | `c9322507f2dac3d56994f61eca59019dc465ddc90c8bbe3273c79d2f40e868df` | optional: source |
| `LISTNRr21` | `LISTNR` | 21 | 1974-08-04 20:12 | 22472 bytes | `111e557eb3a6e9fae131869f9c93c6a47710f08d0a7f60244848c13c8527f596` | optional: source |
| `FTPSr16` | `FTPS` | 16 | 1974-08-17 17:53 | 58564 bytes | `97e0f1d37f00b9eb9270114bcc82e36b9953d6cb8a9264048236f69a6f563d78` | optional: source |
| `CMDS.TXTr1` | `CMDS.TXT` | 1 | 1974-06-15 | 852 bytes | `d2ee5e426a380a6e00c05515b0156de5210e202c15d27cfa408c1f6f3e729039` | optional: how the programs were built |
| `ARPAr1` | `ARPA` | newest | 1972-10-05 | 1025 bytes | `76098b99a0c77cc40570698735e031d2dc04592c6fb9752e9a0404fd2b3c3d7b` | optional: notes on other sites' logins |

The `.DMP` files are SAILDART's octal listings (one 36-bit word per line);
the text files are SAILDART's HTML pages, from which the cage takes the
text (`<pre id="u8lump">`) and converts it to SAIL's 7-bit code.  The same
list, machine-readable: `saildart.tsv`.

**URL rule.**  `https://www.saildart.org/NAME[NET,SYS]REV` is revision REV
of `NAME[NET,SYS]`; the newest revision has no REV; a `.DMP` adds
`_octal` for the listing (`LOGGER.DMP[NET,SYS]14_octal`).  Each page says
"perm filename ... filedate ..." at the top.

**Fetching.**  `fetch-saildart.py DIR` fetches what DIR lacks, politely:
one request at a time with a pause of 10 seconds after each, a User-Agent
naming this helper, a stop at the first error, and a sha256 check before a
file is kept; files already there are skipped.  `--required` fetches only
the three servers.  SAILDART is one person's service and has refused
connections after a burst of requests: run the helper once and keep the
files.

## 3. What arpa builds itself

`arpa build` fetches and builds the tools: `pdp10-ka` of the PDP-10
simulators (with the WAITS IMP interface, patches 0005-0007) and `dart` and
`cat36` of Lars Brinkhoff's pdp10-its-disassembler (source
`pdp10-its-disassembler` in `network.json`), which write the DART tape.
