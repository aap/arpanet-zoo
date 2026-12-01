# WAITS's network programs, from SAILDART

The files of `[NET,SYS]` that the WAITS cage puts on SU-AI's disk at
`arpa install`: the ARPANET logger, the TELNET listener, the FTP server and
the host name table of the Stanford AI Lab, August 1974, with sources and
two notes.  They are not on the disk packs of the WAITS image.

They come from SAILDART, https://www.saildart.org, the archive of the
Stanford Artificial Intelligence Laboratory's DART backup tapes kept by
Bruce Baumgart, directory `[NET,SYS]`.  `../saildart.tsv` says for each file
which revision it is, its date, size, sha256 and URL; `../fetch-saildart.py`
fetches them again (slowly: one request every ten seconds).  The `_octal`
files are SAILDART's listing of a core image, one 36-bit word per line; the
others are its pages of text files.  Nothing here was changed: the one word
the cage alters in LOGGER (see `../README.md`) is changed on the tape it
makes, not in these files.
