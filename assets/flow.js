// One block diagram. A clicked block grows until its own diagram fits inside its outline,
// and the blocks and wires around it move to make room.
// Without JavaScript, the page shows the static diagram and every block below it.
const W = 170, H = 100, GAP = 120, PAD = 24, HEAD = 54;

// w, h: size of the drawing. in, out: height of its input and output, where the wires meet the outline.
// before, after: the neighbor that sits on another row.
const blocks = [
  { id: "agc", row: 0, color: "sts", name: ["AGC"], w: 934, h: 290, in: 60, out: 60 },
  { id: "packet-detection", row: 0, color: "sts", name: ["packet", "detection"], fxp: true, src: "packet_detector_fxp", w: 1538, h: 900, in: 280, out: 280 },
  { id: "rough-offset", row: 0, color: "sts", name: ["rough", "offset"], fxp: true, src: "rough_offset_fxp", w: 1288, h: 1280, in: 140, out: 1210 },
  { id: "rough-correction", row: 0, color: "all", name: ["rough", "correction"], w: 961, h: 290, in: 220, out: 60 },
  { id: "fine-sync", row: 0, color: "lts", name: ["fine sync"], w: 1606, h: 350, in: 180, out: 180, after: "fine-offset" },
  { id: "fine-offset", row: 1, color: "lts", name: ["fine", "offset"], w: 1564, h: 300, in: 150, out: 150, before: "rough-correction" },
  { id: "fine-correction", row: 1, color: "all", name: ["fine", "correction"], w: 961, h: 290, in: 220, out: 60 },
  { id: "channel-estimate", row: 1, color: "lts", name: ["channel", "estimate"], w: 1333, h: 300, in: 150, out: 150, after: "equalizer" },
  { id: "fft", row: 2, color: "data", name: ["remove CP,", "FFT"], w: 929, h: 140, in: 70, out: 70, before: "fine-correction" },
  { id: "equalizer", row: 2, color: "data", name: ["equalizer"], w: 771, h: 256, in: 70, out: 70 },
  { id: "pilot-tracking", row: 2, color: "data", name: ["pilot", "tracking"], w: 1370, h: 290, in: 60, out: 60 },
  { id: "bit-decision", row: 2, color: "data", name: ["bit", "decision"], w: 995, h: 140, in: 70, out: 70 },
];
const by = Object.fromEntries(blocks.map(b => [b.id, b]));
const rows = [0, 1, 2].map(r => blocks.filter(b => b.row === r));
const $ = id => document.getElementById(id);
const stage = $("stage"), notes = [...document.querySelectorAll(".block")];
// The notes give up their ids, so the browser does not scroll to them when a block opens.
notes.forEach(n => { n.dataset.block = n.id; n.removeAttribute("id"); });
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const mix = (a, b, t) => a + (b - a) * t;

function make(tag, attrs = {}, parent) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  parent?.append(e);
  return e;
}
const set = (e, attrs) => { for (const k in attrs) e.setAttribute(k, attrs[k]); };

// ---------- Layout: positions of everything, given how far each block is open (0 to 1) ----------
function layout(open) {
  const at = {}, row = [];
  let y = 80;
  rows.forEach((list, r) => {
    const first = list[0], last = list.at(-1);
    const left = first.before ? open[first.id] : 0, right = last.after ? open[last.id] : 0;
    let x = mix(150, 30 + W + GAP, left);
    const size = list.map(b => {
      const t = open[b.id];
      return { w: mix(W, b.w + 2 * PAD, t), h: mix(H, b.h + HEAD + PAD, t),
               in: mix(H / 2, HEAD + b.in, t), out: mix(H / 2, HEAD + b.out, t) };
    });
    const up = Math.max(...size.map(s => s.in)), down = Math.max(...size.map(s => s.h - s.in));
    list.forEach((b, i) => {
      const s = size[i], top = y + up - s.in;
      at[b.id] = { x, y: top, w: s.w, h: s.h, r: x + s.w, b: top + s.h, cx: x + s.w / 2, in: y + up, out: top + s.out };
      x += s.w + GAP;
    });
    const end = at[last.id];
    row[r] = { top: y, bottom: y + up + down, line: y + up, enter: mix(40, 30 + W / 2, left), leave: end.r + mix(50, GAP + W / 2, right) };
    y += up + down + (r === 0 ? 215 : 210);
  });
  return { at, row, width: Math.max(...row.map(r => r.leave)) + 40, height: row[2].bottom + 40 };
}

// ---------- Wires: each is a list of corners, worked out from the layout ----------
function wires({ at: a, row }) {
  const [p, q, s] = row;
  const agc = a.agc, det = a["packet-detection"], ro = a["rough-offset"], rc = a["rough-correction"], fs = a["fine-sync"];
  const fo = a["fine-offset"], fc = a["fine-correction"], ce = a["channel-estimate"];
  const ff = a.fft, eq = a.equalizer, pt = a["pilot-tracking"], bd = a["bit-decision"];
  const next = (m, n) => { const x = n.x - 34; return [[m.r, m.out], [x, m.out], [x, n.in], [n.x, n.in]]; };
  const xTap = agc.r + 30, uTap = rc.r + 30, yTap = fc.r + 30;
  const over = p.top - 40, xLane = p.bottom + 40, uLane = p.bottom + 90, startLane = p.bottom + 140;
  const uUnder = q.bottom + 40, yLane = q.bottom + 85, hLane = q.bottom + 135;
  return {
    lines: [
      [[110, p.line], [agc.x, agc.in]],
      next(agc, det), next(det, ro), next(ro, rc), next(rc, fs),
      [[det.cx, det.y], [det.cx, over], [fs.cx, over], [fs.cx, fs.y]],
      [[ro.cx, over], [ro.cx, ro.y]],
      [[xTap, agc.out], [xTap, xLane], [rc.cx, xLane], [rc.cx, rc.b]],
      [[uTap, rc.out], [uTap, uLane], [q.enter, uLane], [q.enter, q.line], [fo.x, fo.in]],
      [[fs.r, fs.out], [p.leave, fs.out], [p.leave, startLane], [fo.cx, startLane], [fo.cx, fo.y]],
      [[ce.cx, startLane], [ce.cx, ce.y]],
      next(fo, fc), next(fc, ce),
      [[q.enter, q.line], [q.enter, uUnder], [fc.cx, uUnder], [fc.cx, fc.b]],
      [[yTap, fc.out], [yTap, yLane], [s.enter, yLane], [s.enter, s.line], [ff.x, ff.in]],
      [[ce.r, ce.out], [q.leave, ce.out], [q.leave, hLane], [eq.cx, hLane], [eq.cx, eq.y]],
      next(ff, eq), next(eq, pt), next(pt, bd),
      [[bd.r, bd.out], [bd.r + 60, bd.out]],
    ],
    dots: [[xTap, agc.out], [uTap, rc.out], [yTap, fc.out], [q.enter, q.line], [ro.cx, over],
           [ce.cx, startLane]],
    labels: [
      ["received", 10, p.line - 6], ["samples", 10, p.line + 24],
      ["x[n]", agc.r + 38, agc.out - 12], ["r[n]", det.r + 30, det.out - 12],
      ["rough Δf", ro.r + 6, ro.out - 12], ["u[n]", rc.r + 38, rc.out - 12],
      ["detected", det.cx + 14, over - 10], ["x[n]", xTap + 14, xLane - 10],
      ["start", fs.r + 6, fs.out - 12], ["start", fo.cx + 14, startLane - 10],
      ["u[n]", fo.x - 72, q.line - 12], ["fine Δf", fo.r + 12, fo.out - 12], ["y[n]", fc.r + 38, fc.out - 12],
      ["H[k]", ce.r + 6, ce.out - 12], ["H[k]", eq.cx + 14, hLane - 10],
      ["y[n]", ff.x - 72, s.line - 12], ["Y[k]", ff.r + 30, ff.out - 12], ["S[k]", eq.r + 30, eq.out - 12],
      ["S[k]", pt.r + 30, pt.out - 12], ["bits", bd.r + 68, bd.out + 8],
    ],
  };
}

// The part of the diagram to show: all of it, or the open block with the block on each side
function view(id, L) {
  if (!id) return [0, 0, L.width, L.height];
  const list = rows[by[id].row], i = list.indexOf(by[id]), r = L.row[by[id].row];
  const x0 = i ? L.at[list[i - 1].id].x - 25 : 5;
  const x1 = i < list.length - 1 ? L.at[list[i + 1].id].r + 25 : by[id].after ? L.at[id].r + GAP + W + 25 : L.at[id].r + 135;
  return [x0, r.top - 75, x1 - x0, r.bottom - r.top + 135];
}

// ---------- Drawing ----------
const svg = make("svg", { role: "group", "aria-label": "Block diagram of the receiver" });
const defs = make("defs", {}, svg);
make("path", { d: "M1 1L11 6L1 11", fill: "none", stroke: "#1e1e1e", "stroke-width": 1.6, "stroke-linecap": "round" },
  make("marker", { id: "tip", viewBox: "0 0 12 12", refX: 11, refY: 6, markerWidth: 9, markerHeight: 9, orient: "auto" }, defs));
const wireLayer = make("g", {}, svg), blockLayer = make("g", {}, svg), textLayer = make("g", { "pointer-events": "none" }, svg);

function names(parent, b, tag) {
  const g = make("g", {}, parent), n = b.name.length + (tag ? .75 : 0);
  b.name.forEach((line, i) => make("text", { class: "name", y: (i - n / 2) * 29 + 22 }, g).textContent = line);
  if (tag) make("text", { class: "tag", y: (b.name.length - n / 2) * 29 + 14 }, g).textContent = "fixed point";
  return g;
}
for (const b of blocks) {
  const note = notes.find(n => n.dataset.block === b.id);
  b.link = make("a", { href: "#" + b.id, "aria-label": b.name.join(" ") + ", open" }, blockLayer);
  b.box = make("rect", { class: "box " + b.color, rx: 18 }, b.link);
  b.label = names(b.link, b, b.fxp);
  b.inside = make("g", {}, blockLayer);
  b.paper = make("rect", { class: "paper", rx: 10 }, b.inside);
  b.image = make("image", { href: `design/diagrams/${b.src ?? "blocks/" + b.id}.svg`, preserveAspectRatio: "none" }, b.inside);
  b.head = make("a", { class: "head", href: "#", "aria-label": "Close " + b.name.join(" ") }, b.inside);
  b.hit = make("rect", { fill: "transparent", height: HEAD - 10 }, b.head);
  b.title = make("text", {}, b.head);
  b.title.textContent = note.querySelector("h2").firstChild.textContent.trim();
  b.close = make("text", { "text-anchor": "end" }, b.head);
  b.close.textContent = "close ×";
  for (const side of ["before", "after"]) if (b[side]) {
    const other = by[b[side]], a = make("a", { class: "far", href: "#" + other.id, "aria-label": other.name.join(" ") + ", open" }, blockLayer);
    make("rect", { class: "box " + other.color, rx: 18, width: W, height: H }, a);
    set(names(a, other, other.fxp), { transform: `translate(${W / 2} ${H / 2})` });
    a.onclick = e => click(e, other.id);
    b[side + "Box"] = a;
  }
  b.link.onclick = e => click(e, b.id);
  b.head.onclick = e => click(e, "");
}

const pools = { path: [], circle: [], text: [] };
function pool(tag, i, attrs, layer) { return pools[tag][i] ??= make(tag, attrs, layer); }

function draw(open, box) {
  const L = layout(open), w = wires(L);
  w.lines.forEach((pts, i) => set(pool("path", i, { class: "wire", "marker-end": "url(#tip)" }, wireLayer), { d: "M" + pts.map(p => p.map(v => v.toFixed(1)).join(" ")).join("L") }));
  w.dots.forEach(([cx, cy], i) => set(pool("circle", i, { r: 5, fill: "#1e1e1e" }, wireLayer), { cx, cy }));
  w.labels.forEach(([t, x, y], i) => { const e = pool("text", i, { class: "label" }, textLayer); e.textContent = t; set(e, { x, y }); });
  for (const b of blocks) {
    const p = L.at[b.id], t = open[b.id];
    set(b.box, { x: p.x, y: p.y, width: p.w, height: p.h });
    set(b.label, { transform: `translate(${p.cx} ${p.y + p.h / 2})`, opacity: Math.max(0, 1 - 3 * t) });
    b.inside.style.display = t || b.id === current ? "" : "none";
    if (t) {
      set(b.inside, { opacity: Math.max(0, 1.5 * t - .5) });
      const inner = { x: p.x + 10, y: p.y + HEAD - 6, width: p.w - 20, height: Math.max(0, p.h - HEAD - 4) };
      set(b.paper, inner);
      set(b.image, { x: p.x + PAD, y: p.y + HEAD, width: p.w - 2 * PAD, height: Math.max(0, p.h - HEAD - PAD) });
      set(b.hit, { x: p.x, y: p.y, width: p.w });
      set(b.title, { x: p.x + PAD, y: p.y + 34 });
      set(b.close, { x: p.r - PAD, y: p.y + 34 });
    }
    for (const side of ["before", "after"]) if (b[side]) {
      const e = b[side + "Box"], x = side === "before" ? 30 : p.r + GAP;
      e.style.display = t ? "" : "none";
      set(e, { transform: `translate(${x} ${(side === "before" ? p.in : p.out) - H / 2})`, opacity: t });
    }
  }
  // Fill the frame, but keep the text between half and full size
  const width = Math.min(box[2], Math.max(stage.clientWidth, box[2] * .5));
  svg.setAttribute("viewBox", box.join(" "));
  svg.style.width = width + "px";
  svg.style.height = width * box[3] / box[2] + "px";
}

// ---------- Opening and closing ----------
let current = "", open = Object.fromEntries(blocks.map(b => [b.id, 0])), box, run = 0;

function center() {   // on a narrow screen, start at the left edge of the open block
  const m = svg.getScreenCTM();
  if (!current || !m || stage.scrollWidth <= stage.clientWidth) return;
  stage.scrollLeft = (layout(open).at[current].x - box[0] - 40) * m.a;
}

function show(id, animate) {
  const mine = ++run, from = { ...open }, start = box;
  const goal = Object.fromEntries(blocks.map(b => [b.id, +(b.id === id)])), end = view(id, layout(goal));
  current = id;
  if (id) by[id].inside.style.display = "";   // so that it can take the focus
  notes.forEach(n => n.hidden = n.dataset.block !== id);
  $("notes").hidden = !id;
  $("back").hidden = !id;
  blocks.forEach(b => id === b.id ? b.link.setAttribute("tabindex", -1) : b.link.removeAttribute("tabindex"));
  const step = t => {
    for (const k in open) open[k] = mix(from[k], goal[k], t);
    box = start ? end.map((v, i) => mix(start[i], v, t)) : end;
    draw(open, box);
  };
  if (!animate || calm.matches) { step(1); center(); return; }
  const begin = performance.now();
  requestAnimationFrame(function tick(now) {
    if (mine !== run) return;
    const t = Math.min(1, Math.max(0, (now - begin) / 450));
    step(1 - (1 - t) ** 3);
    if (t < 1) requestAnimationFrame(tick); else center();
  });
}

function go(id, remember = true) {
  if (id === current) return;
  const old = current;
  if (remember) history.pushState(null, "", id ? "#" + id : location.pathname + location.search);
  show(id, true);
  const bar = document.querySelector("nav").offsetHeight, frame = $("frame");
  if (frame.getBoundingClientRect().top < bar) scrollTo({ top: frame.offsetTop - bar - 12, behavior: "instant" });
  (id ? by[id].head : by[old].link).focus({ preventScroll: true });
}
function click(e, id) {
  if (e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  go(id);
}
const wanted = () => by[location.hash.slice(1)] ? location.hash.slice(1) : "";

document.documentElement.classList.add("js");
$("bar").hidden = false;
stage.replaceChildren(svg);
$("back").onclick = () => go("");
addEventListener("keydown", e => { if (e.key === "Escape" && current) go(""); });
addEventListener("popstate", () => go(wanted(), false));
addEventListener("resize", () => draw(open, box));
show(wanted(), false);
