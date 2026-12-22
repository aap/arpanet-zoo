"""arpa external: make a host of ours an external host -- a real machine
elsewhere (a PiDP-10 with its own simulator) on our IMP -- or ours again.

It edits network.local.json at the repository root (the file every profile
reads after its first file), atomically, keeping everything else in it, and
runs arpa gen.  Nothing is started, stopped or restarted: the IMP takes the
new address when it is next started (arpa down impN; arpa up impN).
README, "A real machine as a host"; doc/design.md, "External hosts"."""
import json
import os
import sys
import tempfile

import arpazoo as Z

USAGE = """usage:
  arpa external HOST ADDRESS [--old-telnet] [--imp-address ADDR]
                             make HOST external: a real machine at ADDRESS (IPv4) on its IMP
  arpa external HOST --remove
                             take that back: HOST is ours to run again
  arpa external              the external hosts of this profile, with what their machines need
  arpa external --help       this text (exit 0)

HOST keeps its name, address, host-table entry and ports; arpa no longer runs
it: arpa status judges it by its IMP's ready line, arpa up/down/console/tty/
install/hosts refuse it, up all and down all pass over it, and TELNET and FTP
go to it as to any host.  The edit goes into network.local.json (created if
absent; other content kept) and arpa gen runs; restart its IMP to use it
(arpa down impN; arpa up impN).  The same call again changes nothing.

  --old-telnet         the host speaks only the old TELNET protocol (socket 1): "old_telnet": true
  --imp-address ADDR   the address the real machine sends to, to reach the IMP (default: the address
                       of the IMP's machine on the route to ADDRESS, "ip -4 route get")
  --json               (with HOST ADDRESS, --remove or no HOST) the result as JSON"""

# the keys arpa external sets in a host's entry (and --remove takes away)
KEYS = ('cage', 'link_address', 'imp_options', 'native_cage', 'telnet_return', 'old_telnet', 'imp_address')
SAVED = 'before_external'       # an entry that was there before: the values it had (null: none)


def local_path():
    return os.path.join(Z.REPO, 'network.local.json')


def read_local():
    p = local_path()
    if not os.path.exists(p):
        return None, None
    raw = open(p).read()
    try:
        return json.loads(raw), raw
    except ValueError as e:
        Z.die('%s: %s: fix it by hand first (nothing changed)' % (p, e))


def write_local(data):
    """network.local.json, atomically (a temporary file beside it, then a rename); None: remove it."""
    p = local_path()
    if data is None:
        if os.path.exists(p):
            os.unlink(p)
        return
    mode = os.stat(p).st_mode & 0o7777 if os.path.exists(p) else 0o644
    fd, tmp = tempfile.mkstemp(prefix='.network.local.', suffix='.json', dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=1)
            f.write('\n')
        os.chmod(tmp, mode)
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def restore_raw(raw):
    p = local_path()
    if raw is None:
        if os.path.exists(p):
            os.unlink(p)
        return
    fd, tmp = tempfile.mkstemp(prefix='.network.local.', suffix='.json', dir=os.path.dirname(p))
    with os.fdopen(fd, 'w') as f:
        f.write(raw)
    os.replace(tmp, p)


def entry_of(data, name):
    for e in (data or {}).get('hosts', []) or []:
        if isinstance(e, dict) and str(e.get('name', '')).upper() == name.upper():
            return e
    return None


def the_host(net, name):
    n = net.find(name)
    if n.kind != 'host':
        Z.die('%s is an IMP: only a host can be external' % n.name)
    if n.foreign:
        Z.die('%s belongs to segment %s: it is somebody else\'s host (their description says where it runs)'
              % (n.name, n.foreign))
    return n


def summary(net, n, probe=True):
    """What the real machine of external host N needs, as a dict."""
    ia, how = Z.imp_address(net, n, probe)
    imp = net.impnum[n.imp]
    return {'host': n.name, 'id': n.id, 'octal': '0' + n.octal, 'number': n.number, 'imp': n.imp,
            'hi': n.index + 1, 'link_address': n.link_address, 'imp_address': ia, 'imp_address_from': how,
            'imp_machine': imp.machine, 'host_port': n.port('host-imp'), 'imp_port': n.port('imp-host'),
            'simh': 'at -u imp %d:%s:%d' % (n.port('host-imp'), ia, n.port('imp-host')),
            'old_telnet': bool(n.get('old_telnet')), 'imp_options': Z.host_imp_options(net, n),
            'native_cage': (net.native_cage(n).spec if net.native_cage(n) else None)}


def print_summary(net, s):
    print('%s (%s) external at %s: IMP %d hi%d; host port %d, IMP port %d' % (
        s['host'], s['octal'], s['link_address'], s['imp'], s['hi'], s['host_port'], s['imp_port']))
    print('  the real machine sends to %s (%s)%s' % (
        s['imp_address'], s['imp_address_from'],
        ', where IMP %d runs' % s['imp'] if len(net.machines) > 1 else ''))
    print('  its simulator: %s' % s['simh'])
    extra = []
    if s['imp_options']:
        extra.append('IMP interface %s' % ' '.join(s['imp_options']))
    if s['old_telnet']:
        extra.append('old TELNET (socket 1)')
    if s['native_cage']:
        extra.append('its system: cage %s' % s['native_cage'])
    if extra:
        print('  ' + '; '.join(extra))


def imp_running(net, n):
    imp = net.impnum[n.imp]
    if imp.here:
        return bool(Z.Proc(imp).alive())
    try:
        st = Z.network_status(net, [imp])
        return any(x.get('pid') for x in st['imps'])
    except SystemExit:
        return False


def regen(quiet=True):
    """A fresh description (the overlay changed) and arpa gen."""
    net = Z.Net()
    changed = Z.gen(net, quiet=True)
    return net, changed


def add(net, name, address, old_telnet=False, imp_addr=None, as_json=False):
    n = the_host(net, name)
    if not Z.ipv4_literal(address):
        Z.die('%r is not an IPv4 literal (such as 192.0.2.10): the address of the real machine' % address)
    if imp_addr is not None and not Z.ipv4_literal(imp_addr):
        Z.die('--imp-address %r is not an IPv4 literal' % imp_addr)
    if n.cfgstate != 'active':
        Z.die('%s is %s in profile %s: an external host must be active (an overlay with "state": "active")'
              % (n.name, n.cfgstate, net.profile or '-'))
    if not n.external:
        # its own system must not be running here: arpa could not halt it once it is external
        st = Z.network_status(net, [n])['hosts']
        if st and st[0].get('pid'):
            Z.die('%s is running here (pid %s): halt it first (arpa down %s); then it can be external' % (
                n.name, st[0]['pid'], n.id))
    data, raw = read_local()
    new = dict(data) if data is not None else {}
    hosts = [dict(e) if isinstance(e, dict) else e for e in (new.get('hosts') or [])]
    new['hosts'] = hosts
    e = entry_of(new, n.name)
    created = e is None
    if created:
        e = {'name': n.name}
        hosts.append(e)
    # an entry of the file that was not an external override: what it had is kept for --remove
    keep_old = not created and e.get('cage') != Z.EXTERNAL_CAGE and SAVED not in e
    # what the host's own (native) cage supplied, before it becomes external
    native = net.native_cage(n) if n.external else net.cage(n)
    want = {'cage': Z.EXTERNAL_CAGE, 'link_address': address,
            'imp_options': Z.host_imp_options(net, n) if not n.external else
            (n.get('imp_options') if n.get('imp_options') is not None else Z.host_imp_options(net, n))}
    if native is not None and native.spec != Z.EXTERNAL_CAGE:
        want['native_cage'] = native.spec
        if n.get('telnet_return') is None and native.telnet_return(n) != 'crlf':
            want['telnet_return'] = native.telnet_return(n)
    if old_telnet:
        want['old_telnet'] = True
    if imp_addr is not None:
        want['imp_address'] = imp_addr
    before = {}
    if 'address' in e and 'link_address' not in e:
        # (the synonym of an arpatest overlay: one name from now on)
        before['address'] = e.pop('address')
    for k, v in want.items():
        if e.get(k) != v:
            if keep_old and k not in before:
                before[k] = e.get(k)
            e[k] = v
    if keep_old and before:
        e[SAVED] = before
    changed = new != (data or {}) or data is None
    if changed:
        write_local(new)
    try:
        net2, gen_changed = regen()
    except SystemExit:
        restore_raw(raw)
        print('arpa external: the description does not take it; network.local.json is as it was', file=sys.stderr)
        raise
    n2 = net2.find(n.id)
    if not n2.external or n2.link_address != address:
        restore_raw(raw)
        Z.gen(Z.Net(), quiet=True)
        Z.die('%s: another overlay of profile %s (%s) gives it after network.local.json: %s; '
              'network.local.json is as it was' % (
                  n.name, net2.profile or '-', os.path.basename(n2.get('_file') or '?'),
                  'cage %s' % n2.get('cage') if not n2.external else 'link address %s' % n2.link_address))
    s = summary(net2, n2)
    s['changed'] = bool(changed)
    s['network_local'] = local_path()
    s['imp_running'] = imp_running(net2, n2)
    if as_json:
        print(json.dumps(s, indent=1))
        return 0
    print_summary(net2, s)
    if changed:
        print('network.local.json: %s %s; arpa gen: %s' % (
            'added' if created else 'changed', n.name, ', '.join(gen_changed) if gen_changed else 'nothing new'))
    else:
        print('network.local.json: unchanged (it was so already)')
    if s['imp_running'] and (changed or gen_changed):
        print('IMP %d runs: it takes the new address when restarted (arpa down imp%d; arpa up imp%d)' % (
            n2.imp, n2.imp, n2.imp))
    return 0


def remove(net, name, as_json=False):
    n = the_host(net, name)
    data, raw = read_local()
    e = entry_of(data, n.name)
    if e is None or not (e.get('cage') == Z.EXTERNAL_CAGE or SAVED in e):
        Z.die('%s has no external override in %s (nothing to remove)%s' % (
            n.name, local_path(), '; it is external by %s' % os.path.basename(n.get('_file') or '?')
            if n.external else ''))
    new = dict(data)
    hosts = [dict(x) if isinstance(x, dict) else x for x in new.get('hosts', [])]
    new['hosts'] = hosts
    e = entry_of(new, n.name)
    saved = e.pop(SAVED, None)
    if saved is not None:
        for k in KEYS + ('address',):
            if k in saved:
                if saved[k] is None:
                    e.pop(k, None)
                else:
                    e[k] = saved[k]
            elif k in KEYS:
                e.pop(k, None)
    else:
        for k in KEYS + ('address',):
            e.pop(k, None)
    if set(e) <= {'name'}:
        hosts.remove(e)
    if not hosts:
        del new['hosts']
    write_local(new if new else None)
    try:
        net2, gen_changed = regen()
    except SystemExit:
        restore_raw(raw)
        print('arpa external: the description does not take it; network.local.json is as it was', file=sys.stderr)
        raise
    n2 = net2.find(n.id)
    r = {'host': n2.name, 'external': n2.external, 'cage': n2.get('cage'), 'changed': True,
         'network_local': local_path() if new else None, 'imp_running': imp_running(net2, n2)}
    if as_json:
        print(json.dumps(r, indent=1))
        return 0
    print('%s (0%s): ours again%s; %s%s' % (
        n2.name, n2.octal, ', cage %s' % n2.get('cage') if n2.get('cage') else '',
        'network.local.json: removed its override' if new else 'network.local.json: removed (it had nothing else)',
        '; arpa gen: ' + ', '.join(gen_changed) if gen_changed else ''))
    if n2.external:
        print('NOTE: %s is still external: %s says so' % (n2.name, os.path.basename(n2.get('_file') or '?')))
    if r['imp_running']:
        print('IMP %d runs: restart it to send to %s here again (arpa down imp%d; arpa up imp%d), then arpa up %s' % (
            n2.imp, n2.name, n2.imp, n2.imp, n2.id))
    return 0


def listing(net, as_json=False):
    xs = [h for h in net.hosts if h.external]
    out = [summary(net, h) for h in xs if h.active]
    if as_json:
        print(json.dumps({'external': out}, indent=1))
        return 0
    if not out:
        print('no external hosts in profile %s (arpa external HOST ADDRESS makes one; --help)' % (net.profile or '-'))
        return 0
    for s in out:
        print_summary(net, s)
    return 0


def main(net, args):
    if '--help' in args or '-h' in args:
        print(USAGE)
        return 0
    as_json = '--json' in args
    old = '--old-telnet' in args
    rm = '--remove' in args
    imp_addr = None
    rest = []
    it = iter(args)
    for a in it:
        if a in ('--json', '--old-telnet', '--remove'):
            continue
        if a == '--imp-address':
            imp_addr = next(it, None)
            if imp_addr is None:
                Z.die('--imp-address needs an address')
        elif a.startswith('--imp-address='):
            imp_addr = a.split('=', 1)[1]
        elif a.startswith('-'):
            Z.die('arpa external: no option %s\n%s' % (a, USAGE))
        else:
            rest.append(a)
    if not rest:
        if rm or old or imp_addr:
            Z.die(USAGE)
        return listing(net, as_json)
    if rm:
        if len(rest) != 1 or old or imp_addr:
            Z.die('usage: arpa external HOST --remove')
        return remove(net, rest[0], as_json)
    if len(rest) != 2:
        Z.die(USAGE)
    return add(net, rest[0], rest[1], old, imp_addr, as_json)
