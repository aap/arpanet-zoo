# arpanet-zoo — installing.
#
# Nothing is needed to run from a checkout (the design case: clone it where
# you like, e.g. /opt/arpanet-zoo, and run ./arpa): the tree is writable and
# is the state tree (run/, network.local.json, links.local.json).
#
# These targets install the same tree into FHS locations instead:
#
#   make install                        # $(PREFIX)=/usr/local
#   make install PREFIX=/usr
#   make install DESTDIR=$(PWD)/pkg PREFIX=/usr   # for packages
#   make uninstall
#
# Layout:
#
#   $(BINDIR)/arpa            a launcher (sets ARPA_HOME, execs python3)
#   $(DATADIR)                the tree: arpa, lib/, cages/, tools/, web/,
#                             tests/, examples/, doc/, patches/, *.json
#   $(STATEDIR)               what changes: run/ (gen, ext, tmux, logs, the
#                             profile pointer), network.local.json,
#                             profiles.local.json, links.local.json
#
# The installed tree is read-only by intent: arpa finds the marker
# .arpanet-zoo-install (which names STATEDIR) and keeps everything else out
# of it.  A user who cannot write STATEDIR falls back to
# $XDG_STATE_HOME/arpanet-zoo (default ~/.local/state); set ARPA_STATE to
# choose the state tree explicitly.  Deployments to other machines
# (arpa deploy) still want a real checkout.

PREFIX      ?= /usr/local
BINDIR      ?= $(PREFIX)/bin
DATADIR     ?= $(PREFIX)/share/arpanet-zoo
STATEDIR    ?= /var/lib/arpanet-zoo
SYSTEMDDIR  ?= $(PREFIX)/lib/systemd/system
SYSUSERSDIR ?= $(PREFIX)/lib/sysusers.d
TMPFILESDIR ?= $(PREFIX)/lib/tmpfiles.d
PYTHON      ?= python3

DATA = arpa README.md network.json images.json profiles.json \
       lib cages tools tests web examples doc patches dist

.PHONY: all install uninstall check clean

all:
	@echo 'run ./arpa from this checkout, or: make install'

install: install-systemd
	install -d $(DESTDIR)$(DATADIR) $(DESTDIR)$(BINDIR) $(DESTDIR)$(STATEDIR)
	cp -a $(DATA) $(DESTDIR)$(DATADIR)/
	find $(DESTDIR)$(DATADIR) -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -f $(DESTDIR)$(DATADIR)/*.local.json
	printf '%s\n' '$(STATEDIR)' > $(DESTDIR)$(DATADIR)/.arpanet-zoo-install
	printf '#!/bin/sh\nARPA_HOME="$${ARPA_HOME:-$(DATADIR)}"\nexec $(PYTHON) "$$ARPA_HOME/arpa" "$$@"\n' \
		> $(DESTDIR)$(BINDIR)/arpa
	chmod 755 $(DESTDIR)$(BINDIR)/arpa

# the units, the arpanet user and the state directory (the package's install
# script runs systemd-sysusers and systemd-tmpfiles --create; enable the
# units yourself: systemctl enable --now arpanet-zoo arpanet-zoo-web)
install-systemd:
	install -d $(DESTDIR)$(SYSTEMDDIR) $(DESTDIR)$(SYSUSERSDIR) $(DESTDIR)$(TMPFILESDIR)
	install -m 644 dist/systemd/*.service $(DESTDIR)$(SYSTEMDDIR)/
	install -m 644 dist/systemd/*.sysusers $(DESTDIR)$(SYSUSERSDIR)/
	install -m 644 dist/systemd/*.tmpfiles $(DESTDIR)$(TMPFILESDIR)/

uninstall:
	rm -rf $(DESTDIR)$(DATADIR) $(DESTDIR)$(BINDIR)/arpa
	rm -f $(DESTDIR)$(SYSTEMDDIR)/arpanet-zoo*.service \
	      $(DESTDIR)$(SYSUSERSDIR)/arpanet-zoo.sysusers \
	      $(DESTDIR)$(TMPFILESDIR)/arpanet-zoo.tmpfiles

check:
	./arpa test

clean:
	find lib tools tests -name __pycache__ -type d -prune -exec rm -rf {} +
