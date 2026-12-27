// arpa web: the full network.  Three views of a description with many IMPs
// (the historical networks of doc/historical.md, 42 and 60 IMPs, most of
// them dark), after the mock-ups of wip/ui/fullnet:
//
//   * the logical map: the IMPs where BBN's logical map has them (`pos`),
//     every host a labelled box on a stub, placed by a greedy placer that
//     keeps labels off each other and off the lines;
//   * the lamp panel: every IMP a row, a lamp per line direction and per
//     host, an alarm line of what needs attention;
//   * the console tiles: everything that runs, as small live consoles
//     grouped by IMP, beside the map.
//
// Loaded before app.js; uses its globals (S, G, view, select, ...) only
// when called.  No libraries, no inline styles (the page's CSP): colours are
// classes of style.css.
'use strict';

const FN = {
  layouts: {},          // cache: key -> placed layout of the logical map
  level: null,          // the text level the logical map was drawn at
  hover: null,          // IMP number under the pointer
  netView: 'map',       // 'map' | 'lamps'
  sort: 'number',       // lamp panel order
  labels: 'names',      // host labels on the logical map: names | machines | live
  tiles: null,          // tiles column shown (null: the default of the view)
  big: false,           // the map takes the whole left column
  idx: null,            // per refresh: id -> view(), lines by key
  tileSeen: new Set(),  // tile ids in view (IntersectionObserver)
  tileData: {},         // tile id -> {lines, hash, remote}
  joinHi: null,         // a join of the islands, highlighted from the foot line
};
try {
  const p = JSON.parse(localStorage.getItem('arpa-web-fullnet') || '{}');
  if (p.sort) FN.sort = p.sort;
  if (p.labels) FN.labels = p.labels;
  if (p.netView) FN.netView = p.netView;
  if (typeof p.big === 'boolean') FN.big = p.big;
} catch (x) { /* storage not available */ }
function fnSave() {
  try {
    localStorage.setItem('arpa-web-fullnet', JSON.stringify({ sort: FN.sort, labels: FN.labels, netView: FN.netView, big: FN.big }));
  } catch (x) { /* ignore */ }
}
// per profile: logical map or graph, tiles shown or not
function fnProfPref() {
  try { return JSON.parse(localStorage.getItem('arpa-web-view:' + layoutKey()) || '{}') || {}; } catch (x) { return {}; }
}
function fnSetProfPref(k, v) {
  const p = fnProfPref();
  p[k] = v;
  try { localStorage.setItem('arpa-web-view:' + layoutKey(), JSON.stringify(p)); } catch (x) { /* ignore */ }
}

// --- which view: the logical map for descriptions whose IMPs all (nearly)
// have a place on it, by default for the historical ones (they have a
// `history`); the graph of today for the others
function fnCanLogical() {
  const T = S.topo;
  if (!T || !T.imps.length) return false;
  const n = T.imps.filter((i) => Array.isArray(i.pos)).length;
  return n >= Math.max(3, T.imps.length * 0.8);
}
function fnLogical() {
  if (!fnCanLogical()) return false;
  const p = fnProfPref();
  if (typeof p.logical === 'boolean') return p.logical;
  return !!S.topo.history;
}
function fnTilesOn() {
  const p = fnProfPref();
  if (typeof p.tiles === 'boolean') return p.tiles;
  // by default beside the logical map when there is room for both
  return fnLogical() && $('p-net').clientWidth >= 960;
}

// --- the description and the status, indexed once per refresh
function fnIndex() {
  const st = S.st && S.st.status;
  if (FN.idx && FN.idx.st === st && FN.idx.topo === S.topo) return FN.idx;
  const I = { st, topo: S.topo, imp: {}, host: {}, hostsOn: {}, line: {}, stat: {} };
  if (S.topo) {
    S.topo.imps.forEach((i) => { I.imp[i.number] = i; I.hostsOn[i.number] = []; });
    S.topo.hosts.forEach((h) => {
      I.host[h.id] = h;
      if (I.hostsOn[h.address.imp] && h.config !== 'offline') I.hostsOn[h.address.imp].push(h);
    });
    Object.values(I.hostsOn).forEach((a) => a.sort((x, y) => x.address.host - y.address.host));
  }
  if (st) {
    st.imps.concat(st.hosts).forEach((n) => { I.stat[n.id] = n; });
    st.lines.forEach((l) => { I.line[fnKey(l.imps[0], l.imps[1])] = l; });
  }
  FN.idx = I;
  return I;
}
const fnKey = (a, b) => (a < b ? a + '-' + b : b + '-' + a);

// a node's state class for the colours of the three views: ours (lit, down,
// halted...), planned/described, dark (historical), foreign, unreachable
const LCLS = new Set(['up', 'starting', 'warn', 'halted', 'stopping', 'unknown', 'down', 'planned', 'offline',
  'historical', 'unreachable', 'seen', 'silent', 'foreign']);
function fnCls(id) {
  const v = view(id);
  return LCLS.has(v.cls) ? v.cls : 'unknown';
}
const fnLive = (n) => n.config === 'active' || n.config === 'foreign';
function fnImpLabel(i) {
  let num = String(i.number);
  if (i.map_name) num = '–';
  else if ((i.uncertain || []).some((u) => /^number\b/.test(u))) num += '?';
  return `${num} ${i.site || i.map_name || ''}`.trim();
}
function fnHostMachine(h) {
  const c = (h.history && h.history.computer) || h.hardware || h.type || h.name;
  return String(c).replace(/^\(.*?\)\s*->\s*/, '').replace(/\s*\(.*$/, '').split(',')[0].trim() || h.name;
}

// =====================================================================
// Islands: which live IMPs (ours running, other segments' seen) reach each
// other along the description's lines, and which IMPs that do not run would
// join two of them (the shortest path through them).  From the status, so
// it follows what runs now; `islands` of the description says the same for
// the configuration (shown when nothing runs).
function fnIslands() {
  const I = fnIndex();
  const T = S.topo;
  if (!T || !I.st) return null;
  const live = new Set();
  T.imps.forEach((i) => {
    const s = I.stat[i.id];
    if (!s) return;
    if (i.config === 'active' && s.pid && (s.state === 'up' || s.state === 'starting')) live.add(i.number);
    if (i.config === 'foreign' && (s.state === 'seen' || s.state === 'reachable')) live.add(i.number);
  });
  const adj = {};
  T.imps.forEach((i) => { adj[i.number] = []; });
  T.lines.forEach((l) => {
    const [a, b] = l.imps;
    if (adj[a] && adj[b]) { adj[a].push(b); adj[b].push(a); }
  });
  const comp = {};
  const islands = [];
  [...live].sort((a, b) => a - b).forEach((n) => {
    if (comp[n] !== undefined) return;
    const k = islands.length;
    const q = [n];
    comp[n] = k;
    const m = [];
    while (q.length) {
      const x = q.shift();
      m.push(x);
      adj[x].forEach((y) => { if (live.has(y) && comp[y] === undefined) { comp[y] = k; q.push(y); } });
    }
    islands.push({ imps: m.sort((a, b) => a - b) });
  });
  // joins: from each island, breadth first through IMPs that do not run,
  // to the nearest other islands
  const joins = [];
  const seenPair = new Set();
  islands.forEach((isl, k) => {
    const prev = {};
    const q = [];
    isl.imps.forEach((n) => { prev[n] = null; q.push(n); });
    const found = {};
    while (q.length) {
      const x = q.shift();
      for (const y of adj[x]) {
        if (y in prev) continue;
        prev[y] = x;
        if (live.has(y)) {
          const j = comp[y];
          if (j !== k && !(j in found)) {
            const path = [];
            let z = prev[y];
            while (z !== null && !live.has(z)) { path.unshift(z); z = prev[z]; }
            found[j] = { from: z, to: y, via: path };
          }
          continue;          // not through another island
        }
        q.push(y);
      }
    }
    Object.keys(found).forEach((j) => {
      const pk = Math.min(k, +j) + '-' + Math.max(k, +j);
      if (seenPair.has(pk)) return;
      seenPair.add(pk);
      joins.push(Object.assign({ a: Math.min(k, +j), b: Math.max(k, +j) }, found[j]));
    });
  });
  joins.sort((x, y) => x.via.length - y.via.length);
  return { live, islands, comp, joins };
}

// =====================================================================
// The logical map

// greedy placement of labels and host stacks (wip/ui/fullnet/src/layout.js,
// with a quick reject and a verdict: a label that would overlap another
// label or box is left out instead of drawn over it)
function lmOverlap(a, b) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return w > 0 && h > 0 ? w * h : 0;
}
function lmSegHits(s, r) {
  if (Math.max(s.x1, s.x2) < r.x || Math.min(s.x1, s.x2) > r.x + r.w
    || Math.max(s.y1, s.y2) < r.y || Math.min(s.y1, s.y2) > r.y + r.h) return 0;
  const n = Math.max(2, Math.ceil(Math.hypot(s.x2 - s.x1, s.y2 - s.y1) / 4));
  let hits = 0;
  for (let i = 0; i <= n; i++) {
    const x = s.x1 + (s.x2 - s.x1) * i / n;
    const y = s.y1 + (s.y2 - s.y1) * i / n;
    if (x > r.x && x < r.x + r.w && y > r.y && y < r.y + r.h) hits++;
  }
  return hits;
}
function lmCross(a, b, c, d) {
  const o = (p, q, r) => Math.sign((q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x));
  return o(a, b, c) * o(a, b, d) < 0 && o(c, d, a) * o(c, d, b) < 0;
}
// nodes: [{key, x, y, r, label: {w, h}, stack: {w, h} | null, chip: {w, h} | null, prio, must}]
function lmPlace(nodes, segs, bounds, opt) {
  const placed = [];          // {x, y, w, h, node, kind: 'mark'|'label'|'stack'}
  nodes.forEach((n) => placed.push({ x: n.x - n.r - 2, y: n.y - n.r - 2, w: 2 * n.r + 4, h: 2 * n.r + 4, node: n, kind: 'mark' }));
  const hard = (R, own) => {
    // overlap with another node's label, stack or mark: never drawn so
    let a = 0;
    for (const p of placed) if (p.node !== own) a += lmOverlap(R, p);
    return a;
  };
  const cost = (R, own, stub) => {
    let c = 0;
    if (R.x < bounds.x || R.y < bounds.y || R.x + R.w > bounds.x + bounds.w || R.y + R.h > bounds.y + bounds.h) c += 1e6;
    for (const p of placed) c += lmOverlap(R, p) * (p.node === own ? 2 : 60);
    for (const s of segs) c += lmSegHits(s, R) * 50;
    if (stub) for (const s of segs) if (s.a !== own.key && s.b !== own.key && lmCross(stub[0], stub[1], { x: s.x1, y: s.y1 }, { x: s.x2, y: s.y2 })) c += 300;
    return c;
  };
  const order = nodes.slice().sort((a, b) => (b.prio - a.prio) || ((b.stack ? b.stack.h : 0) - (a.stack ? a.stack.h : 0)));
  // the IMP labels first (they must sit next to their IMP), then the stacks
  for (const n of order) {
    n.lab = null;
    if (!n.label) continue;
    const L = n.label;
    const g = opt.gap;
    const r = n.r;
    const c = [
      [n.x + r + g, n.y - L.h / 2 - 1], [n.x + r + g, n.y - L.h - 1], [n.x + r + g, n.y + 1],
      [n.x - r - g - L.w, n.y - L.h / 2 - 1], [n.x - r - g - L.w, n.y - L.h - 1], [n.x - r - g - L.w, n.y + 1],
      [n.x - L.w / 2, n.y - r - g - L.h], [n.x - L.w / 2, n.y + r + g],
    ];
    let best = null;
    let bc = Infinity;
    c.forEach(([x, y], i) => {
      const R = { x, y, w: L.w, h: L.h };
      const k = cost(R, n) + i * 3 + (hard(R, n) > 0 ? 5e5 : 0);
      if (k < bc) { bc = k; best = R; }
    });
    if (best && (n.must || hard(best, n) === 0) && bc < 1e6) {
      n.lab = best;
      placed.push(Object.assign({ node: n, kind: 'label' }, best));
    }
  }
  const tryBox = (n, W, Hh, any) => {
    let best = null;
    let bc = Infinity;
    for (const d of opt.dists) {
      for (let k = 0; k < 16; k++) {
        const a = k * Math.PI / 8;
        const dx = Math.cos(a);
        const dy = Math.sin(a);
        const cx = n.x + dx * (d + W / 2 * Math.abs(dx));
        const cy = n.y + dy * (d + Hh / 2 * Math.abs(dy));
        const R = { x: cx - W / 2, y: cy - Hh / 2, w: W, h: Hh };
        const ex = Math.max(R.x, Math.min(n.x, R.x + W));
        const ey = Math.max(R.y, Math.min(n.y, R.y + Hh));
        const k2 = cost(R, n, [{ x: n.x, y: n.y }, { x: ex, y: ey }]) + d * 1.2 + (hard(R, n) > 0 ? 5e5 : 0);
        if (k2 < bc) { bc = k2; best = R; best.ex = ex; best.ey = ey; }
      }
    }
    return best && (any || bc < 5e5) ? best : null;
  };
  for (const n of order) {
    n.stk = null;
    n.chipped = false;
    if (!n.stack) continue;
    let b = tryBox(n, n.stack.w, n.stack.h);
    if (!b && n.chip) { b = tryBox(n, n.chip.w, n.chip.h); n.chipped = !!b; }
    if (!b && n.must) {
      // ours must be there: the least bad place
      b = tryBox(n, n.stack.w, n.stack.h, true);
    }
    if (b) { n.stk = b; placed.push(Object.assign({ node: n, kind: 'stack' }, b)); }
  }
  return nodes;
}

// the text level: the map's text is in map units, so it is drawn larger
// (and only the live hosts named) while the whole network is in view, and at
// full density once zoomed in
const LM_LEVELS = [
  { fs: 25, imp: 26, row: 30, pad: 7, named: 'live' },     // whole network in a narrow panel
  { fs: 21, imp: 22, row: 25, pad: 6, named: 'live' },     // whole network in a panel
  { fs: 14, imp: 15, row: 18, pad: 5, named: 'live' },
  { fs: 11, imp: 12, row: 14, pad: 5, named: null },       // the mock-up's density: the chosen mode
];
function lmLevelFor(s) { return s < 0.43 ? 0 : s < 0.62 ? 1 : s < 0.88 ? 2 : 3; }
const LM = { W: 1600, H: 900, MX: 70, MY: 46 };

function lmLayout(level) {
  const T = S.topo;
  const L = LM_LEVELS[level];
  const mode = L.named || FN.labels;
  const I = fnIndex();
  // what the stacks say depends on the state only through "live" (ours
  // active, or foreign): that is part of the key
  const key = [T.version, level, mode, T.hosts.filter(fnLive).map((h) => h.id).join(',')].join('|');
  if (FN.layouts[key]) return FN.layouts[key];
  const t0 = performance.now();
  const imps = T.imps.filter((i) => Array.isArray(i.pos));
  const xs = imps.map((i) => i.pos[0]);
  const ys = imps.map((i) => i.pos[1]);
  const x0 = Math.min(...xs);
  const y0 = Math.min(...ys);
  const k = Math.min((LM.W - 2 * LM.MX) / Math.max(1, Math.max(...xs) - x0), (LM.H - 2 * LM.MY) / Math.max(1, Math.max(...ys) - y0));
  const P = {};
  const W = Math.round(2 * LM.MX + (Math.max(...xs) - x0) * k);
  // a flat map (a backbone in a row) gets room above and below for its hosts
  const H = Math.max(Math.round(2 * LM.MY + (Math.max(...ys) - y0) * k), Math.round(W * 0.45));
  const my = (H - (Math.max(...ys) - y0) * k) / 2;
  imps.forEach((i) => { P[i.number] = { x: Math.round(LM.MX + (i.pos[0] - x0) * k), y: Math.round(my + (i.pos[1] - y0) * k) }; });
  // the lines, as segments for the placer (an extra line is an arc)
  const segs = [];
  const geo = {};
  T.lines.forEach((l) => {
    const [a, b] = l.imps;
    const A = P[a];
    const B = P[b];
    if (!A || !B) return;
    const g = lmLineGeo(A, B, l);
    geo[fnKey(a, b)] = g;
    let px = A.x;
    let py = A.y;
    g.pts.forEach(([x, y]) => { segs.push({ x1: px, y1: py, x2: x, y2: y, a, b }); px = x; py = y; });
  });
  const cw = 0.6;
  const nodes = imps.map((i) => {
    const hs = I.hostsOn[i.number] || [];
    const shown = mode === 'live' ? hs.filter(fnLive) : hs;
    const hidden = hs.length - shown.length;
    const rows = shown.map((h) => ({ id: h.id, text: mode === 'machines' ? fnHostMachine(h) : h.name }));
    if (hidden) rows.push({ more: hidden, text: '+' + hidden });
    const w = rows.length ? Math.max(...rows.map((r) => r.text.length * L.fs * cw)) + 2 * L.pad : 0;
    const lab = fnImpLabel(i);
    const ours = fnLive(i) || hs.some(fnLive);
    return {
      key: i.number, imp: i, x: P[i.number].x, y: P[i.number].y, r: 7,
      text: lab, label: { w: lab.length * L.imp * cw + 2, h: L.imp + 2 },
      rows, stack: rows.length ? { w: Math.round(w), h: rows.length * L.row + 1 } : null,
      chip: hs.length ? { w: Math.round(('+' + hs.length).length * L.fs * cw + 2 * L.pad), h: L.row + 1 } : null,
      prio: (ours ? 100 : 0) + rows.length, must: ours,
    };
  });
  lmPlace(nodes, segs, { x: 2, y: 2, w: W - 4, h: H - 4 }, { gap: 3, dists: level === 3 ? [14, 26, 40, 58, 80] : [12, 22, 36, 54, 76] });
  const out = { key, level, mode, P, W, H, nodes, geo, L, ms: Math.round(performance.now() - t0) };
  if (Object.keys(FN.layouts).length > 8) FN.layouts = {};
  FN.layouts[key] = out;
  return out;
}

// a line's drawing: straight, a satellite circuit as the zig-zag of the BBN
// maps, a line that is not on the map (ours) as an arc beside the straight way
function lmLineGeo(A, B, l) {
  const dx = B.x - A.x;
  const dy = B.y - A.y;
  const len = Math.hypot(dx, dy) || 1;
  if (l.extra) {
    const bend = Math.min(40, len * 0.18);
    const cx = (A.x + B.x) / 2 + dy / len * bend;
    const cy = (A.y + B.y) / 2 - dx / len * bend;
    const pts = [];
    for (let t = 0.1; t <= 1.001; t += 0.1) {
      pts.push([(1 - t) * (1 - t) * A.x + 2 * (1 - t) * t * cx + t * t * B.x, (1 - t) * (1 - t) * A.y + 2 * (1 - t) * t * cy + t * t * B.y]);
    }
    return { d: `M${A.x} ${A.y}Q${r1(cx)} ${r1(cy)} ${B.x} ${B.y}`, pts, mid: pts[4] };
  }
  if (l.satellite) {
    const n = Math.max(2, Math.floor(len / 7));
    const ux = dx / n;
    const uy = dy / n;
    let d = `M${A.x} ${A.y}`;
    for (let k = 1; k < n; k++) {
      const s = k % 2 ? 4 : -4;
      d += `L${r1(A.x + ux * k - uy / Math.hypot(ux, uy) * s)} ${r1(A.y + uy * k + ux / Math.hypot(ux, uy) * s)}`;
    }
    d += `L${B.x} ${B.y}`;
    return { d, pts: [[B.x, B.y]], mid: [(A.x + B.x) / 2, (A.y + B.y) / 2] };
  }
  return { d: `M${A.x} ${A.y}L${B.x} ${B.y}`, pts: [[B.x, B.y]], mid: [(A.x + B.x) / 2, (A.y + B.y) / 2] };
}
const r1 = (v) => Math.round(v * 10) / 10;

function lmLineState(l) {
  const I = fnIndex();
  const s = I.line[fnKey(l.imps[0], l.imps[1])];
  let st = s ? s.state : l.config;
  if (st === 'active') st = 'unknown';
  if (s && st === 'up' && s.path === 'relayed') st = 'half';
  return { st, s };
}
const LWORD = { up: 'UP', half: 'HALF (one way)', down: 'DOWN', planned: 'PLANNED', inactive: 'DARK', historical: 'DARK',
  unreachable: 'UNREACHABLE', unjoined: 'NOT JOINED', foreign: 'THEIRS', unknown: 'UNKNOWN' };

function drawLogical() {
  const svg = $('graph');
  const T = S.topo;
  // the text level follows the zoom (the fit's scale when fitted)
  const base = lmLayout(FN.level === null ? 0 : FN.level);
  G.content = { x0: 0, y0: 0, x1: base.W, y1: base.H };
  const level = lmLevelFor(curView().s);
  FN.level = level;
  const LY = lmLayout(level);
  G.pos = {};
  G.hostsOn = {};
  G.geo = null;
  const I = fnIndex();
  const isl = fnIslands();
  // the route of the open TELNET/FTP sessions
  const rEdges = new Set();
  const rHosts = new Set();
  routes().forEach((r) => {
    const a = I.host[r.from];
    const b = I.host[r.to];
    if (!a || !b) return;
    const p = impPath(a.address.imp, b.address.imp);
    if (!p) return;
    rHosts.add(a.id); rHosts.add(b.id);
    for (let i = 0; i + 1 < p.length; i++) rEdges.add(fnKey(p[i], p[i + 1]));
  });
  const joinImps = new Set();
  const joinEdges = new Set();
  if (isl && FN.joinHi !== null && isl.joins[FN.joinHi]) {
    const j = isl.joins[FN.joinHi];
    const p = [j.from].concat(j.via, [j.to]);
    j.via.forEach((n) => joinImps.add(n));
    for (let i = 0; i + 1 < p.length; i++) joinEdges.add(fnKey(p[i], p[i + 1]));
  }
  const wouldJoin = new Set();
  if (isl) isl.joins.forEach((j) => j.via.forEach((n) => wouldJoin.add(n)));
  const L = LY.L;
  const out = [];
  // lines
  T.lines.forEach((l) => {
    const k = fnKey(l.imps[0], l.imps[1]);
    const g = LY.geo[k];
    if (!g) return;
    const { st, s } = lmLineState(l);
    const cls = ['lln', 'll-' + (LWORD[st] ? st : 'unknown')];
    if (l.satellite) cls.push('sat');
    if (l.extra) cls.push('extra');
    if (rEdges.has(k)) cls.push('route');
    if (joinEdges.has(k)) cls.push('join');
    const tip = `line IMP ${l.imps[0]} – IMP ${l.imps[1]}: ${LWORD[st] || st}${l.satellite ? ' · satellite circuit (here an ordinary modem line)' : ''}${l.extra ? ' · ours, not on the historical map' : ''}${s && s.evidence && s.evidence.length ? ' — ' + s.evidence.join('; ') : ''}`;
    out.push(`<path class="${cls.join(' ')}" data-a="${l.imps[0]}" data-b="${l.imps[1]}" d="${g.d}"><title>${esc(tip)}</title></path>`);
  });
  // host stacks
  const hostsOut = [];
  LY.nodes.forEach((n) => {
    if (!n.stk) return;
    const R = n.stk;
    hostsOut.push(`<g class="lh-g" data-on="${n.key}"><line class="lstub" x1="${n.x}" y1="${n.y}" x2="${r1(R.ex)}" y2="${r1(R.ey)}"/>`);
    const rows = n.chipped ? [{ more: n.rows.reduce((a, r) => a + (r.more || 1), 0), text: '+' + (I.hostsOn[n.key] || []).length }] : n.rows;
    rows.forEach((r, j) => {
      const y = r1(R.y + j * L.row);
      if (r.more) {
        const hs = (I.hostsOn[n.key] || []).filter((h) => n.chipped || !(LY.mode === 'live' && fnLive(h)));
        const tip = hs.map((h) => `${h.name} (${h.address.number}, ${(view(h.id).word || '').toLowerCase()})`).join(', ');
        hostsOut.push(`<g class="g-node lmore" data-id="${esc(n.imp.id)}"><title>${esc(`IMP ${n.key}: ${tip}`)}</title>`
          + `<rect class="lhb more" x="${r1(R.x)}" y="${y}" width="${R.w}" height="${L.row - 1}"/>`
          + `<text class="lht more" x="${r1(R.x + L.pad)}" y="${r1(y + L.row * 0.74)}" font-size="${L.fs}">${esc(r.text)}</text></g>`);
        return;
      }
      const h = I.host[r.id];
      const c = fnCls(h.id);
      const v = view(h.id);
      const sel = S.sel === h.id;
      const tier = h.tier || (h.config === 'active' ? 'runnable' : h.config === 'historical' ? 'historical' : 'described');
      const cls = ['lhb', 'lm-' + c, 't-' + tier];
      if (sel) cls.push('sel');
      if (rHosts.has(h.id)) cls.push('route');
      if (h.authenticity) cls.push('au-' + h.authenticity);
      const hist = h.history ? ` · history: ${h.history.name || ''}${h.history.computer ? ', ' + h.history.computer : ''}${h.history.system ? ', ' + h.history.system : ''}${h.history.status ? ' (' + h.history.status + ')' : ''}` : '';
      const tip = `${h.name} ${h.address.number} = ${h.address.octal} octal, IMP ${h.address.imp} host ${h.address.host}: ${v.word}${h.authenticity ? ' · ' + h.authenticity : ''}${hist}`;
      hostsOut.push(`<g class="g-node lh" data-id="${esc(h.id)}"><title>${esc(tip)}</title>`
        + `<rect class="${cls.join(' ')}" x="${r1(R.x)}" y="${y}" width="${R.w}" height="${L.row - 1}"/>`
        + `<text class="lht lt-${c}${sel ? ' sel' : ''}" x="${r1(R.x + L.pad)}" y="${r1(y + L.row * 0.74)}" font-size="${L.fs}">${esc(r.text)}</text></g>`);
    });
    hostsOut.push('</g>');
  });
  // IMPs
  const impsOut = [];
  LY.nodes.forEach((n) => {
    const i = n.imp;
    const c = fnCls(i.id);
    const v = view(i.id);
    const sel = S.sel === i.id;
    const x = n.x;
    const y = n.y;
    const mc = `lmk lm-${c}${sel ? ' sel' : ''}`;
    let mark;
    if (i.type === 'Pluribus') mark = `<path class="${mc}" d="M${x} ${y - 8}L${x + 8} ${y + 6}L${x - 8} ${y + 6}Z"/>`;
    else if (i.type === 'TIP') mark = `<rect class="${mc}" x="${x - 6}" y="${y - 6}" width="12" height="12"/>`;
    else mark = `<circle class="${mc}" cx="${x}" cy="${y}" r="6.5"/>`;
    const ring = [];
    if (i.extra) ring.push(`<circle class="lring extra" cx="${x}" cy="${y}" r="11"/>`);
    if (wouldJoin.has(i.number) && c !== 'up') ring.push(`<circle class="lring join${joinImps.has(i.number) ? ' on' : ''}" cx="${x}" cy="${y}" r="${i.extra ? 14 : 11}"/>`);
    if (sel) ring.push(`<circle class="lring sel" cx="${x}" cy="${y}" r="12"/>`);
    const islandNo = isl && isl.islands.length > 1 && isl.comp[i.number] !== undefined ? isl.comp[i.number] + 1 : null;
    const tip = `IMP ${i.number}${i.map_name ? ' (' + i.map_name + ' on the map; the number is ours)' : ''} ${i.site || ''} · ${i.type || 'IMP'}${i.place ? ' · ' + i.place : ''}: ${v.word}`
      + `${i.extra ? ' · ours, not on the historical map' : ''}${islandNo ? ' · island ' + islandNo : ''}${wouldJoin.has(i.number) && c !== 'up' ? ' · would join islands if it ran' : ''}`
      + `${(i.uncertain || []).length ? ' · uncertain: ' + i.uncertain.join('; ') : ''}`;
    let lab = '';
    if (n.lab) {
      lab = `<text class="limp lt-${c}${sel ? ' sel' : ''}${i.extra ? ' extra' : ''}" x="${r1(n.lab.x + 1)}" y="${r1(n.lab.y + L.imp * 0.86)}" font-size="${L.imp}">${esc(n.text)}</text>`;
    }
    impsOut.push(`<g class="g-node limp-g" data-id="${esc(i.id)}" data-imp="${i.number}"><title>${esc(tip)}</title>`
      + `<circle class="lhit" cx="${x}" cy="${y}" r="13"/>${ring.join('')}${mark}${lab}</g>`);
  });
  const html = `<g class="lm-lines">${out.join('')}</g><g class="lm-hosts">${hostsOut.join('')}</g><g class="lm-imps">${impsOut.join('')}</g>`;
  if (html !== G.html) {
    svg.innerHTML = html;
    G.html = html;
    if (FN.hover !== null) lmHover(FN.hover);
  }
  svg.classList.add('logical');
  applyView();
  drawGraphTools();
  drawNetFoot(LY, isl);
}
// zoom crossed a text level: draw again (called by applyView)
function lmZoomed(s) {
  if (!fnLogical() || FN.netView !== 'map') return;
  const lv = lmLevelFor(s);
  if (lv !== FN.level && !FN.zoomRaf) {
    FN.zoomRaf = requestAnimationFrame(() => { FN.zoomRaf = 0; drawGraph(); });
  }
}

// hover an IMP: its lines, its neighbours and its hosts stay, the rest dims
function lmHover(n) {
  const svg = $('graph');
  svg.querySelectorAll('.hi').forEach((e) => e.classList.remove('hi'));
  FN.hover = n;
  if (n === null) { svg.classList.remove('hl'); return; }
  const nb = new Set([String(n)]);
  svg.querySelectorAll('.lln').forEach((e) => {
    if (e.dataset.a === String(n) || e.dataset.b === String(n)) {
      e.classList.add('hi');
      nb.add(e.dataset.a); nb.add(e.dataset.b);
    }
  });
  svg.querySelectorAll('.limp-g').forEach((e) => { if (nb.has(e.dataset.imp)) e.classList.add('hi'); });
  svg.querySelectorAll('.lh-g').forEach((e) => { if (e.dataset.on === String(n)) e.classList.add('hi'); });
  svg.classList.add('hl');
}

// the foot of the map: the legend, the islands and what would join them
function drawNetFoot(LY, isl) {
  const f = $('net-foot');
  f.hidden = false;
  const parts = [];
  if (isl) {
    if (!isl.islands.length) {
      const cfg = S.topo.islands && S.topo.islands.islands ? S.topo.islands.islands.length : 0;
      parts.push(`<span class="muted">no IMP runs${cfg ? ` · configured: ${cfg} island${cfg === 1 ? '' : 's'} of live IMPs` : ''}</span>`);
    } else if (isl.islands.length === 1) {
      parts.push(`<span class="isl ok" title="every running IMP (ours and other segments') reaches every other along the lines">one island: ${isl.islands[0].imps.length} live IMP${isl.islands[0].imps.length === 1 ? '' : 's'} reach each other</span>`);
    } else {
      parts.push(`<span class="isl bad" title="groups of running IMPs that cannot reach each other: the IMPs between them do not run">${isl.islands.length} islands: ${isl.islands.map((x, k) => `<b>${k + 1}</b> ${x.imps.join(' ')}`).join(' · ')}</span>`);
      isl.joins.slice(0, 4).forEach((j, k) => {
        const w = j.via.length ? `IMP ${j.via.join(', ')} ${j.via.length === 1 ? 'joins' : 'join'}` : 'a line joins';
        parts.push(`<button type="button" class="small joinb${FN.joinHi === k ? ' on' : ''}" data-join="${k}" title="the shortest way from island ${j.a + 1} to ${j.b + 1}: ${[j.from].concat(j.via, [j.to]).join(' – ')} (click: shown on the map)">${w} ${j.a + 1}–${j.b + 1}</button>`);
      });
    }
  }
  const lv = LY.level < 3 ? `<span class="muted" title="the whole network in view: the text is larger and only our hosts and other segments' are named; zoom in for every name">zoomed out: live hosts named</span>` : '';
  parts.push(lv);
  const legend = '<span class="lgd" title="the colours and marks of the logical map"><i class="lk up"></i>up <i class="lk down"></i>ours, down <i class="lk planned"></i>planned <i class="lk dark"></i>dark '
    + '<i class="lk foreign"></i>foreign <i class="lk unreach"></i>unreachable · ○ IMP □ TIP △ Pluribus · ⌇ satellite · ◌ ours, not on the map</span>';
  setHTML(f, `<span class="foot-l">${parts.join('')}</span>${legend}`);
}

// =====================================================================
// The lamp panel: every IMP a row (the NCC's view of the net)

function lampCls(st) {
  return 'lp lp-' + (LCLS.has(st) ? st : 'unknown');
}
// one direction of a line: does IMP `me` hear its neighbour on modem line k
function lineHears(me, k) {
  const I = fnIndex();
  const imp = I.imp[me];
  if (!imp) return { cls: 'lx-na', w: 'not ours' };
  const s = I.stat[imp.id];
  if (imp.config === 'foreign') return { cls: 'lx-na', w: 'their IMP: not seen from here' };
  if (!s || !s.pid) return { cls: imp.config === 'active' ? 'lx-off' : 'lx-dark', w: imp.config === 'active' ? `IMP ${me} not running` : `IMP ${me} dark` };
  const t = (s.lines || {})[String(k)];
  if (!t) return { cls: 'lx-off', w: `IMP ${me} mi${k}: no word` };
  if (/^receiving/.test(t)) return { cls: 'lx-rx', w: `IMP ${me} mi${k}: ${t}` };
  if (/^silent/.test(t)) return { cls: 'lx-silent', w: `IMP ${me} mi${k}: ${t}` };
  return { cls: 'lx-off', w: `IMP ${me} mi${k}: ${t}` };
}
function lampRow(i) {
  const I = fnIndex();
  const T = S.topo;
  const c = fnCls(i.id);
  const v = view(i.id);
  const sel = S.sel === i.id;
  const lines = T.lines.filter((l) => l.imps.includes(i.number)).map((l) => {
    const me = l.imps[0] === i.number ? 0 : 1;
    const peer = l.imps[1 - me];
    const { st } = lmLineState(l);
    const a = lineHears(i.number, l.mi[me]);
    const b = lineHears(peer, l.mi[1 - me]);
    const pi = I.imp[peer];
    const pn = pi ? (pi.map_name ? pi.map_name.slice(0, 3) : String(peer)) : String(peer);
    const live = st !== 'inactive' && st !== 'historical' && st !== 'planned';
    const tip = `line to IMP ${peer}${pi && pi.site ? ' ' + pi.site : ''}: ${LWORD[st] || st}${l.satellite ? ' (satellite)' : ''}${l.extra ? ' (ours, not on the map)' : ''}`
      + (live ? `\nleft lamp: IMP ${i.number} hears IMP ${peer} — ${a.w}\nright lamp: IMP ${peer} hears IMP ${i.number} — ${b.w}` : '');
    return `<span class="lpair${live ? '' : ' dark'}" data-id="${esc(pi ? pi.id : '')}" title="${esc(tip)}"><span class="pr"><i class="${live ? a.cls : 'lx-dark'}"></i><i class="${live ? b.cls : 'lx-dark'}"></i></span>${esc(pn)}${l.satellite ? '~' : ''}${l.extra ? '+' : ''}</span>`;
  }).join('');
  const hs = (I.hostsOn[i.number] || []).map((h) => {
    const hc = fnCls(h.id);
    const hv = view(h.id);
    const s = I.stat[h.id];
    const rd = s && (s.pid || s.external) ? (s.imp_sees_ready ? ' · IMP sees it ready' : s.imp_sees_ready === false ? ' · IMP sees it NOT ready' : '')
      + (s.external ? ` · EXTERNAL at ${h.link_address}` : '') : '';
    return `<span class="lhost${S.sel === h.id ? ' sel' : ''}" data-id="${esc(h.id)}" title="${esc(`${h.name} ${h.address.number} (${h.address.imp}/${h.address.host}): ${hv.word}${rd}${h.authenticity ? ' · ' + h.authenticity : ''}`)}"><i class="${lampCls(hc)}"></i><span class="lt-${hc}">${esc(h.name)}</span></span>`;
  }).join('');
  return `<div class="lrow${sel ? ' sel' : ''}${fnLive(i) ? '' : ' dim'}" data-id="${esc(i.id)}" title="${esc(`IMP ${i.number} ${i.site || ''}${i.place ? ' · ' + i.place : ''}: ${v.word}`)}">`
    + `<i class="${lampCls(c)} big"></i><span class="num lt-${c}">${esc(fnImpLabel(i).split(' ')[0])}</span>`
    + `<span class="nm"><span class="lt-${c}">${esc(i.site || i.map_name || '')}</span><span class="ty">${i.type && i.type !== 'IMP' ? (i.type === 'Pluribus' ? 'PLUR' : i.type) : ''}${i.extra ? ' ours' : ''}${i.segment ? ' ' + esc(i.segment) : ''}</span><span class="lines">${lines}</span></span>`
    + `<span class="hosts">${hs || '<span class="none">no hosts listed</span>'}</span></div>`;
}

// what needs attention: from the status only (nothing invented)
function fnAlarms() {
  const T = S.topo;
  const I = fnIndex();
  const st = I.st;
  const out = [];
  if (!T || !st) return out;
  const isl = fnIslands();
  const busy = (S.st && S.st.busy) || {};
  const nm = (n) => (n.address ? n.name : `IMP ${n.number}`);
  T.imps.concat(T.hosts).forEach((n) => {
    const s = I.stat[n.id];
    if (!s) return;
    const v = view(n.id);
    if (busy[n.id]) return;
    if (n.config === 'active') {
      if (s.state === 'unreachable') out.push({ id: n.id, cls: 'unreachable', text: `${nm(n)} UNREACHABLE`, why: s.evidence.join('; ') });
      else if (v.cls === 'halted' || v.cls === 'unknown') out.push({ id: n.id, cls: v.cls, text: `${nm(n)} ${v.word}`, why: s.evidence.join('; ') });
      else if (s.external && s.state === 'down') out.push({ id: n.id, cls: 'down', text: `${nm(n)} DOWN (external at ${n.link_address})`, why: s.evidence.join('; ') });
      else if (!s.pid && s.state === 'down' && s.installed !== false) out.push({ id: n.id, cls: 'down', text: `${nm(n)} DOWN`, why: 'active in the description, not running' });
      else if (v.cls === 'warn') out.push({ id: n.id, cls: 'warn', text: `${nm(n)} NET OFF`, why: s.evidence.join('; ') });
      else if (s.pid && s.stuck) out.push({ id: n.id, cls: 'warn', text: `${nm(n)}: boot stuck?`, why: s.evidence.join('; ') });
      else if (s.pid && s.old_binary) out.push({ id: n.id, cls: 'warn', text: `${nm(n)}: restart for its new build`, why: `${s.old_binary} was built again since it started` });
      else if (s.pid && s.restart) out.push({ id: n.id, cls: 'warn', text: `${nm(n)}: restart for its new configuration`, why: s.restart });
      else if (n.address && s.pid && s.state === 'up' && s.imp_sees_ready === false) out.push({ id: n.id, cls: 'warn', text: `${nm(n)} not ready at IMP ${n.address.imp}`, why: s.evidence.join('; ') });
    } else if (n.config === 'foreign' && s.state === 'silent') {
      out.push({ id: n.id, cls: 'silent', text: `${nm(n)} SILENT`, why: s.evidence.join('; ') });
    }
  });
  T.lines.forEach((l) => {
    const { st: ls, s } = lmLineState(l);
    if (ls === 'half' || ls === 'down' || ls === 'unjoined') {
      const a = I.stat['imp' + l.imps[0]];
      const b = I.stat['imp' + l.imps[1]];
      // a line is worth a word when an end of ours runs
      if ((a && a.pid) || (b && b.pid)) out.push({ id: 'imp' + l.imps[0], cls: ls === 'half' ? 'warn' : 'down', text: `line ${l.imps[0]}–${l.imps[1]} ${LWORD[ls]}`, why: s ? s.evidence.join('; ') : '' });
    }
  });
  // routing: a running IMP of ours that knows no way to another live one
  T.imps.forEach((i) => {
    const s = I.stat[i.id];
    if (!s || !s.pid || !s.routes || !isl) return;
    const miss = [...isl.live].filter((n) => n !== i.number && !(String(n) in s.routes) && isl.comp[n] === isl.comp[i.number]);
    if (miss.length) out.push({ id: i.id, cls: 'warn', text: `IMP ${i.number}: no route to ${miss.length > 3 ? miss.length + ' IMPs' : 'IMP ' + miss.join(', ')}`, why: (s.evidence || []).filter((e) => /^routes/.test(e)).join('; ') });
  });
  const N = fnNcc();
  if (N && N.n && N.n.panel && N.n.panel.alarm) out.push({ id: N.h.id, cls: 'warn', text: `${N.h.name}: ALARM`, why: `NCC 52's own alarm${(N.n.down || []).length ? ': its log has IMP ' + N.n.down.join(', ') + ' DN' : ''}` });
  if (isl && isl.islands.length > 1) out.push({ id: null, cls: 'warn', text: `${isl.islands.length} islands`, why: 'running IMPs that cannot reach each other (the map\'s foot line says what would join them)' });
  (st.host_tables || []).filter((t) => t.state === 'stale').forEach((t) => {
    out.push({ id: t.id, cls: 'warn', text: `${t.name}: host table stale`, why: `${t.why}${t.action ? ' — ' + t.action : ''}` });
  });
  const ni = T.imps.concat(T.hosts).filter((n) => n.config === 'active' && I.stat[n.id] && I.stat[n.id].installed === false && !I.stat[n.id].pid);
  if (ni.length) out.push({ id: ni[0].id, cls: 'planned', text: `${ni.length} not installed`, why: `active here, but without their disks: ${ni.map((n) => n.name).join(', ')} (arpa install NODE, or arpa images fetch NODE)` });
  const ms = (S.st && S.st.machines) || {};
  Object.keys(ms).filter((m) => !ms[m].reachable).forEach((m) => out.push({ id: null, cls: 'unreachable', text: `machine ${m} unreachable`, why: ms[m].error || '' }));
  return out;
}

// The NCC's own lamps (cages/ncc, BBN-NCC running NCC 52): its 32 lamps are IMPs 1-32 as NCC 52
// believes them (lit: up, from the reports it got), and its alarm; beside them what arpa's
// status says of the same IMPs.  The two can differ (an IMP above 31 it cannot name, one it has
// not timed out yet, one that runs but cannot reach IMP 5): the difference is marked.
function fnNcc() {
  const T = S.topo;
  const I = fnIndex();
  const h = (T.hosts || []).find((x) => x.cage === 'ncc' && x.config === 'active');
  if (!h) return null;
  const s = I.stat[h.id];
  return { h, s, n: s && s.pid ? s.ncc : null };
}
function nccRow() {
  const N = fnNcc();
  if (!N) return '';
  const { h, n } = N;
  const label = `<span class="ncc-l" data-id="${esc(h.id)}" title="${esc(`${h.name}: NCC 52 (5 Nov 1971) on host 0 of IMP ${h.address.imp}, the reports of every IMP through cages/ncc's converter`)}">${esc(h.name)}<small>its own lamps</small></span>`;
  if (!n || !n.panel) {
    return `<div class="nccrow dim">${label}<span class="muted">${N.s && N.s.pid ? 'starting: no panel yet' : 'not running (arpa up ' + esc(h.id) + '): its lamps show here when it runs'}</span></div>`;
  }
  const lit = new Set(n.panel.imps || []);
  const cells = [];
  let diff = 0;
  for (let k = 1; k <= 32; k++) {
    const imp = fnIndex().imp[k];
    const ours = imp ? fnCls(imp.id) : null;
    const running = ours === 'up' || ours === 'warn' || ours === 'starting';
    const on = lit.has(k);
    const d = imp && imp.config !== 'historical' && on !== running;
    if (d) diff++;
    const word = on ? 'lit: NCC 52 believes it up' : 'dark';
    const ar = imp ? `arpa: IMP ${k} ${imp.config === 'active' ? (running ? 'running' : 'not running') : imp.config}` : `no IMP ${k} in this network`;
    cells.push(`<i class="nl${on ? ' on' : ''}${d ? ' diff' : ''}${imp ? '' : ' none'}"${imp ? ` data-id="${esc(imp.id)}"` : ''} title="${esc(`lamp ${k}: ${word}; ${ar}${d ? ' — they differ' : ''}`)}"></i>`);
    if (k === 16) cells.push('<span class="nsep"></span>');
  }
  const big = (T) => (T.imps || []).filter((i) => i.number > 31 && (fnCls(i.id) === 'up' || fnCls(i.id) === 'warn')).map((i) => i.number);
  const above = big(S.topo);
  const al = n.panel.alarm;
  const believes = (n.up || []).length;
  const foot = [`log: ${believes} up${(n.down || []).length ? ', DN ' + n.down.join(' ') : ''}`];
  if (diff) foot.push(`<span class="lt-warn">${diff} differ from arpa's status</span>`);
  if (above.length) foot.push(`<span class="muted" title="NCC 52 takes IMP numbers 1-31 only (its report check: 040300 under mask 177740)">cannot see IMP ${above.join(', ')}</span>`);
  return `<div class="nccrow">${label}<span class="nlamps" title="NCC 52's lamp panel, 1-16 and 17-32 (lamp n: IMP n)">${cells.join('')}</span>`
    + `<span class="nalarm${al ? ' on' : ''}" title="${al ? 'NCC 52 sounds its alarm (an IMP or line went down; CLEAR on its panel silences it)' : 'the alarm is quiet'}">ALARM</span>`
    + `<span class="nfoot">${foot.join(' · ')}</span></div>`;
}

function drawLamps() {
  const box = $('lamps');
  const T = S.topo;
  if (!T) return;
  const I = fnIndex();
  const rank = (i) => {
    const r = (n) => { const c = fnCls(n.id); return c === 'up' || c === 'starting' || c === 'warn' ? 0 : n.config === 'active' ? 1 : n.config === 'foreign' ? 2 : n.config === 'planned' ? 3 : 4; };
    return Math.min(r(i), ...(I.hostsOn[i.number] || []).map(r));
  };
  let L = T.imps.slice();
  if (FN.sort === 'live') L.sort((a, b) => rank(a) - rank(b) || a.number - b.number);
  else if (FN.sort === 'region') L.sort((a, b) => fnRegion(a) - fnRegion(b) || (a.geo && b.geo ? a.geo[1] - b.geo[1] : 0) || a.number - b.number);
  else L.sort((a, b) => a.number - b.number);
  const imps = T.imps;
  const up = imps.filter((i) => fnCls(i.id) === 'up').length;
  const fo = imps.filter((i) => i.config === 'foreign').length;
  const dark = imps.filter((i) => i.config === 'historical').length;
  const lruns = T.lines.filter((l) => lmLineState(l).st === 'up').length;
  const al = fnAlarms();
  const alarm = al.length
    ? `<span class="bz${al.some((a) => a.cls !== 'planned') ? '' : ' q'}" title="what needs attention, from the status">●</span>${al.slice(0, 14).map((a) => `<span class="al lt-${a.cls}"${a.id ? ` data-id="${esc(a.id)}"` : ''} title="${esc(a.why)}">${esc(a.text)}</span>`).join('')}${al.length > 14 ? `<span class="muted">+${al.length - 14} more</span>` : ''}`
    : '<span class="lt-up" title="nothing of ours down, no line half, every running IMP routes to every live one">● all quiet</span>';
  const head = `<div class="lhead"><span class="cnt">IMPs <span class="lt-up">${up} up</span> of ${imps.length}${fo ? ` · <span class="lt-foreign">${fo} foreign</span>` : ''}${dark ? ` · <span class="lt-historical">${dark} dark</span>` : ''} · lines ${lruns} up / ${T.lines.length}</span>`
    + `<span class="sortb"><span class="muted">sort</span>${['number', 'live', 'region'].map((s) => `<button type="button" class="small${s === FN.sort ? ' on' : ''}" data-sort="${s}">${s.toUpperCase()}</button>`).join('')}</span></div>`
    + `<div class="alarm">${alarm}</div>`;
  const rows = nccRow() + `<div class="lcols">${L.map(lampRow).join('')}</div>`
    + '<div class="lfoot muted">lamps per line: left = this IMP hears the neighbour, right = the neighbour hears this IMP (from each IMP\'s status file: words received since the last look); ~ satellite, + ours. Click a row or a lamp: select it.</div>';
  const keep = box.querySelector('.lcols');
  const top = keep ? keep.scrollTop : 0;
  setHTML(box, head + rows);
  const nk = box.querySelector('.lcols');
  if (nk && nk !== keep) nk.scrollTop = top;
}
// a coarse region for the lamp panel's sort: west to east, then the far ends
function fnRegion(i) {
  if (!i.geo) return 9;
  const [lat, lon] = i.geo;
  if (lon < -140) return 0;            // Hawaii
  if (lon > -30) return 6;             // Europe
  if (lon < -115) return lat > 36 ? 1 : 2;   // Bay Area / southern California
  if (lon < -90) return 3;
  if (lon < -78) return 4;
  return 5;                            // the east coast
}

// =====================================================================
// Console tiles: everything that runs, grouped by IMP

function tileHosts() {
  const T = S.topo;
  const I = fnIndex();
  if (!T) return [];
  return T.hosts.filter((h) => {
    if (h.config === 'active') { const s = I.stat[h.id]; return !(s && s.installed === false && !s.pid); }
    if (h.config === 'foreign') { const s = I.stat[h.id]; return !!(s && (s.state === 'seen' || s.state === 'reachable')); }
    return false;
  });
}
function tileTerm(h) {
  // ours: its console; another segment's: a TELNET session of this page to it
  if (h.config === 'foreign') {
    const t = S.st ? S.st.terminals.find((x) => x.kind === 'telnet' && x.node === h.id && x.alive) : null;
    return t ? t.id : null;
  }
  const c = consoleOf(h.id);
  return c ? c.id : null;
}
function drawTiles() {
  const box = $('tiles');
  const on = fnTilesOn();
  $('p-net').classList.toggle('with-tiles', on);
  box.hidden = !on;
  $('g-tiles').classList.toggle('on', on);
  if (!on || !S.topo) return;
  const I = fnIndex();
  const hs = tileHosts();
  const by = {};
  hs.forEach((h) => { (by[h.address.imp] = by[h.address.imp] || []).push(h); });
  const imps = Object.keys(by).map(Number).map((n) => I.imp[n]).filter(Boolean);
  // in the map's order: top to bottom, left to right (by number without a place)
  imps.sort((a, b) => (a.pos && b.pos ? a.pos[1] - b.pos[1] || a.pos[0] - b.pos[0] : a.number - b.number));
  if (!imps.length) {
    setHTML(box, '<div class="tl-empty muted">Nothing of ours runs, and no other segment is seen. Console tiles show what runs, grouped by IMP.</div>');
    return;
  }
  // the tiles are kept (their text is filled in by the poll), only made again when the set changes
  const sig = imps.map((i) => i.number + ':' + by[i.number].map((h) => h.id + '/' + fnCls(h.id) + '/' + (tileTerm(h) || '')).join(',') + '/' + fnCls(i.id) + (S.sel === i.id ? '*' : '')).join(' ') + '|' + S.sel;
  if (box._sig === sig) { fillTiles(); return; }
  box._sig = sig;
  const html = imps.map((i) => {
    const c = fnCls(i.id);
    const chips = [];
    const tiles = by[i.number].map((h) => {
      const hc = fnCls(h.id);
      const v = view(h.id);
      const tid = tileTerm(h);
      const st = fnIndex().stat[h.id];
      if (!tid && !(st && st.pid)) {
        // nothing to show a screen of (ours not running, theirs without a session): a line
        chips.push(`<span class="tchip" data-id="${esc(h.id)}" title="${esc(`${h.name}: ${v.word}${h.config === 'foreign' ? ' — another segment\'s: TELNET from its card shows it here' : ''}`)}"><i class="${lampCls(hc)}"></i><span class="lt-${hc}">${esc(h.name)}</span></span>`);
        return '';
      }
      return `<div class="tile${S.sel === h.id ? ' sel' : ''}" data-id="${esc(h.id)}" data-term="${esc(tid || '')}" title="${esc(`${h.name}: ${v.word} — click: select it${tid ? '; double-click: show ' + (h.config === 'foreign' ? 'the TELNET session' : 'its console') + ' in the terminal panel' : ''}`)}">`
        + `<div class="tt"><span class="lt-${hc}">${esc(h.name)}</span><span class="tw lt-${hc}">${esc(v.word)}</span></div><pre class="tp"></pre></div>`;
    }).join('');
    return `<div class="tgrp${S.sel === i.id ? ' sel' : ''}" data-imp="${i.number}"><div class="tg" data-id="${esc(i.id)}"><i class="${lampCls(c)}"></i>IMP ${esc(fnImpLabel(i))}${i.segment ? ` <span class="lt-foreign">· ${esc(i.segment)}</span>` : ''}</div>${tiles}${chips.length ? `<div class="tchips">${chips.join('')}</div>` : ''}</div>`;
  }).join('');
  box.innerHTML = `<div class="tl-head muted">consoles <span title="the last lines of each console, every few seconds while in view">· live</span></div>${html}`;
  box._html = null;
  if (FN.tileObs) {
    FN.tileObs.disconnect();
    FN.tileSeen.clear();
    box.querySelectorAll('.tile').forEach((t) => FN.tileObs.observe(t));
  }
  fillTiles();
}
// the text of the tiles: their screens (polled), else the last console lines of the operator log
function fillTiles() {
  const box = $('tiles');
  box.querySelectorAll('.tile').forEach((el) => {
    const id = el.dataset.id;
    const tid = el.dataset.term;
    const pre = el.querySelector('.tp');
    const d = tid ? FN.tileData[tid] : null;
    let txt;
    const h = fnIndex().host[id];
    const s = fnIndex().stat[id];
    if (d && d.lines && !d.remote) txt = d.lines.join('\n');
    else {
      const lg = S.log.filter((e) => e.id === id && e.src === 'console').slice(-3).map((e) => e.text);
      if (lg.length) txt = lg.join('\n');
      else if (h && h.config === 'foreign') txt = tid ? '…' : '(another segment\'s host: no console here; TELNET from the selected host card)';
      else if (!s || !s.pid) txt = s && s.installed === false ? '(not installed)' : '(not running)';
      else txt = tid ? '…' : '(no console window)';
    }
    if (pre._t !== txt) { pre.textContent = txt; pre._t = txt; }
  });
}
async function tilesLoop() {
  for (;;) {
    try {
      const box = $('tiles');
      if (!box.hidden && document.visibilityState === 'visible' && S.topo) {
        const ids = [...box.querySelectorAll('.tile')].filter((t) => t.dataset.term && FN.tileSeen.has(t)).map((t) => t.dataset.term);
        if (ids.length) {
          const r = await api('GET', '/api/screens?rows=3&ids=' + encodeURIComponent(ids.join(',')));
          Object.assign(FN.tileData, r.screens || {});
          fillTiles();
        } else fillTiles();
      }
    } catch (e) { /* the state poll shows trouble */ }
    await sleep(document.visibilityState === 'visible' ? 3000 : 10000);
  }
}

// =====================================================================
// The network panel's views and tools

function drawNetView() {
  const lamps = FN.netView === 'lamps';
  document.querySelectorAll('#p-net [data-nv]').forEach((b) => b.classList.toggle('on', b.dataset.nv === FN.netView));
  $('lamps').hidden = !lamps;
  $('graph-wrap').hidden = lamps;
  $('p-net').classList.toggle('v-lamps', lamps);
  const logical = fnLogical();
  $('p-net').classList.toggle('logical', logical);
  $('screen').classList.toggle('logical-net', logical);
  ['g-zoom', 'g-out', 'g-in', 'g-fit'].forEach((id) => { $(id).hidden = lamps; });
  if (lamps) { $('g-map').hidden = true; $('g-reset').hidden = true; $('g-moved').hidden = true; }
  $('g-kind').hidden = !fnCanLogical() || lamps;
  $('g-kind').textContent = logical ? 'GRAPH' : 'LOGICAL MAP';
  $('g-kind').title = logical ? 'the automatic graph of the IMPs that run, their hosts as large boxes (as on the default network)'
    : 'the BBN logical map: every IMP of the description where its pos says, every host a box';
  $('g-labels').hidden = !logical || lamps;
  $('g-labels').value = FN.labels;
  $('g-max').textContent = FN.big ? 'SMALLER' : 'LARGER';
  $('screen').classList.toggle('net-big', FN.big);
  if (!logical || lamps) $('net-foot').hidden = true;
}
function drawFullnet() {
  FN.idx = null;
  drawNetView();
  if (FN.netView === 'lamps') drawLamps();
  drawTiles();
}
function setupFullnet() {
  $('p-net').addEventListener('click', (e) => {
    const nv = e.target.closest('[data-nv]');
    if (nv) {
      FN.netView = nv.dataset.nv; fnSave(); drawFullnet();
      if (FN.netView === 'map') { G.html = ''; drawGraph(); }
      return;
    }
    const so = e.target.closest('[data-sort]');
    if (so) { FN.sort = so.dataset.sort; fnSave(); drawLamps(); return; }
    const jb = e.target.closest('[data-join]');
    if (jb) { FN.joinHi = FN.joinHi === +jb.dataset.join ? null : +jb.dataset.join; G.html = ''; drawGraph(); return; }
    const tl = e.target.closest('.tile');
    if (tl) { select(tl.dataset.id); return; }
    const sel = e.target.closest('#lamps [data-id], #tiles [data-id]');
    if (sel && sel.dataset.id) select(sel.dataset.id);
  });
  // a console tile shows the console: a double-click opens it in the terminal panel (a click only selects)
  $('p-net').addEventListener('dblclick', (e) => {
    const tl = e.target.closest('#tiles .tile');
    if (tl && tl.dataset.term) { select(tl.dataset.id); openTab(tl.dataset.term, true); }
  });
  $('g-kind').addEventListener('click', () => {
    fnSetProfPref('logical', !fnLogical());
    G.view = null; G.ref = null; G.html = ''; FN.level = null;
    $('graph').classList.remove('logical');
    drawFullnet();
    drawGraph();
  });
  $('g-labels').addEventListener('change', (e) => { FN.labels = e.target.value; fnSave(); G.html = ''; drawGraph(); });
  $('g-tiles').addEventListener('click', () => { fnSetProfPref('tiles', !fnTilesOn()); drawTiles(); drawGraph(); });
  $('g-max').addEventListener('click', () => {
    FN.big = !FN.big; fnSave(); drawNetView();
    if (typeof applyPanels === 'function') applyPanels();
    renderScreen();
    drawGraph();
  });
  const svg = $('graph');
  svg.addEventListener('pointerover', (e) => {
    if (!svg.classList.contains('logical') || P.mode === 'pan') return;
    const g = e.target.closest && e.target.closest('.limp-g');
    const n = g ? +g.dataset.imp : null;
    if (n !== FN.hover) lmHover(n);
  });
  svg.addEventListener('pointerleave', () => { if (FN.hover !== null) lmHover(null); });
  if ('IntersectionObserver' in window) {
    FN.tileObs = new IntersectionObserver((es) => {
      es.forEach((x) => { if (x.isIntersecting) FN.tileSeen.add(x.target); else FN.tileSeen.delete(x.target); });
    }, { root: $('tiles') });
  }
  tilesLoop();
}

// for the tests: the texts of the logical map that overlap each other
// (their boxes on the screen, shrunk by a pixel), and the smallest text size
function lmCheck() {
  const ts = [...document.querySelectorAll('#graph.logical text')].map((t) => ({ t: t.textContent, r: t.getBoundingClientRect(), fs: parseFloat(getComputedStyle(t).fontSize) }))
    .filter((x) => x.r.width > 0);
  const bad = [];
  for (let i = 0; i < ts.length; i++) {
    for (let j = i + 1; j < ts.length; j++) {
      const a = ts[i].r; const b = ts[j].r;
      const w = Math.min(a.right, b.right) - Math.max(a.left, b.left) - 1;
      const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) - 1;
      if (w > 0 && h > 0) bad.push([ts[i].t, ts[j].t, Math.round(w), Math.round(h)]);
    }
  }
  const s = curView().s;
  return { texts: ts.length, overlaps: bad.slice(0, 20), noverlaps: bad.length, minPx: Math.round(Math.min(...ts.map((x) => x.fs)) * s * 10) / 10, scale: Math.round(s * 100) / 100, level: FN.level };
}
