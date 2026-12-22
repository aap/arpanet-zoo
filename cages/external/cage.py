"""The external cage: a host that is a real machine elsewhere (a PiDP-10 with
its own simulator, booted from its own front panel), described like any
host of ours -- in the host tables, a TELNET and FTP target, its own
address on our IMP -- but not run by arpa.  Its IMP's host interface sends
to the host's "link_address" (doc/design.md, "External hosts"; README, "A
real machine as a host").

Nothing runs here: no window, no process, no console.  arpa status judges
the host from its IMP's host interface, the ready line (lib/arpazoo.py
external_status).  arpa up, down, console, tty, install and hosts refuse it;
up all and down all pass over it.

What the system on the real machine is stays known as its "native" cage
(the entry's "native_cage", else the cage the description itself gives the
host, Net.native_cage): it says how TELNET sends Return to it, which options
its IMP interface takes, and where the zoo keeps the disks the real machine
may copy (arpa list --json: "installed_image", "media"; arpa images fetch
HOST puts them there)."""
from arpazoo import CageBase


class Cage(CageBase):
    tables = ()           # its table is on its own disks: nothing to load from here
    sources = ()
    simulator = False
    external = True
    image_kind = 'none'
    image_why = 'an external host: it runs on its own machine'
    hosts_note = 'an external host: its host table is its own machine\'s business'

    def native(self, node):
        return self.net.native_cage(node)

    def command(self, node):
        raise NotImplementedError('%s is an external host: it runs on its own machine' % node)

    def telnet_return(self, node):
        c = self.native(node)
        return c.telnet_return(node) if c else 'crlf'

    def imp_options(self, node):
        c = self.native(node)
        f = getattr(c, 'imp_options', None) if c else None
        return list(f(node)) if f else []

    def installed(self, node):
        # (nothing to install here: the real machine has its own disks)
        return True

    def install(self, node):
        print('%s: an external host: it runs on its own machine, nothing to install here' % node)
        return False

    def stop(self, node, con):
        return False, 'an external host: it runs on its own machine'

    def status(self, node, con):
        return {'state': 'unknown', 'net': None, 'evidence': ['an external host: judged by its IMP']}

    # -- the zoo's copy of its disks (for the real machine to copy): the native cage's
    def image_policy(self, node):
        c = self.native(node)
        return c.image_policy(node) if c else CageBase.image_policy(self, node)

    def image_media(self, node):
        c = self.native(node)
        if c is None:
            return None
        return c.media(node) if hasattr(c, 'media') else c.image_media(node)

    def native_installed(self, node):
        c = self.native(node)
        return c.installed(node) if c else None

    def image_pack(self, node, work):
        return self.native(node).image_pack(node, work)

    def image_needs(self, node):
        c = self.native(node)
        return c.image_needs(node) if c else 'no native cage: the description does not say what it runs'

    def image_install(self, node, stage, entry):
        return self.native(node).image_install(node, stage, entry)

    def image_seed(self, node):
        c = self.native(node)
        return c.image_seed(node) if c else (False, 'no seed')

    def image_origin(self, node):
        c = self.native(node)
        return c.image_origin(node) if c else ''
