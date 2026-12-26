// I.C.A.RO Sim app page: talks to app/icaro_app.py. Plain JavaScript, no libraries, works offline.
"use strict";

const TOKEN = document.querySelector('meta[name="icaro-token"]').content;
const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- Small helpers -------------------------------------------------------------------------

// el("div", {class: "x", onclick: f}, "text", child...): children are text or nodes, never HTML.
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function svgEl(tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
  return node;
}

const store = {
  get(key, fallback) {
    try { const v = localStorage.getItem("icaro." + key); return v === null ? fallback : JSON.parse(v); }
    catch (e) { return fallback; }
  },
  set(key, value) { try { localStorage.setItem("icaro." + key, JSON.stringify(value)); } catch (e) { /* private mode */ } },
};

// Enter in a name field runs `fn` once: a second Enter while it runs is ignored.
const pending = new WeakSet();
async function enterOnce(e, fn) {
  if (e.key !== "Enter" || e.repeat || pending.has(e.target)) return;
  pending.add(e.target);
  try { await fn(); } finally { pending.delete(e.target); }
}

let APP_CLOSED = false;  // after Esci: no more requests, timers do nothing

async function api(method, path, body, raw) {
  if (APP_CLOSED) return new Promise(() => {});  // never answers: loops and timers stop there
  const opts = { method, headers: { "X-Icaro-Token": TOKEN } };
  if (raw !== undefined) {
    opts.body = raw;
    opts.headers["Content-Type"] = "application/octet-stream";
  } else if (body !== undefined) {
    opts.body = JSON.stringify(body);
    opts.headers["Content-Type"] = "application/json";
  }
  let r;
  try { r = await fetch(path, opts); }
  catch (e) { throw new Error("L'app non risponde: è stata chiusa? Riaprila con il lanciatore."); }
  let data = null;
  try { data = await r.json(); } catch (e) { /* empty body */ }
  if (!r.ok) throw new Error((data && data.error) || "errore " + r.status);
  return data;
}

function toast(text, kind) {
  const box = $("toasts");
  if (!box) return;
  text = String(text);
  for (const old of box.children) if (old.dataset.text === text) old.remove();  // the same again: once
  const t = el("div", { class: "toast " + (kind || ""), role: kind === "bad" ? "alert" : "status", "data-text": text },
    el("span", null, text),
    el("button", { class: "toast-x", "aria-label": "Chiudi", title: "Chiudi", onclick: () => t.remove() }, "×"));
  box.append(t);
  while (box.children.length > 4) box.firstElementChild.remove();
  setTimeout(() => t.remove(), kind === "bad" ? 9000 : 4500);
}

async function act(fn) {
  try { return await fn(); } catch (e) { toast(e.message, "bad"); return null; }
}

function fill(select, options, keep) {
  const before = keep === undefined ? select.value : keep;
  select.replaceChildren(...options.map((o) => el("option", { value: o.value }, o.label)));
  if (options.some((o) => o.value === before)) select.value = before;
}

const num = (v, digits) => (v === null || v === undefined || !isFinite(v)) ? "—"
  : Number(v).toLocaleString("it-IT", { maximumFractionDigits: digits === undefined ? 3 : digits }).replace(/^-(?=[0,]*$)/, "");  // never "-0"

function stampText(stamp) {
  const m = /^(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)/.exec(stamp || "");
  return m ? `${m[3]}/${m[2]} ${m[4]}:${m[5]}` : stamp;
}

// ---- State ---------------------------------------------------------------------------------

let STATUS = null;
let job = { id: null, since: 0, polling: false };

// ---- Tabs ----------------------------------------------------------------------------------

function showTab(name) {
  if ($("tab-" + name).classList.contains("hidden")) window.scrollTo(0, 0);  // a new section starts from its top
  for (const b of document.querySelectorAll("#tabs button")) {
    b.classList.toggle("active", b.dataset.tab === name);
    // On a phone the bar scrolls sideways: the section shown stays in view.
    if (b.dataset.tab === name && window.innerWidth < 600 && b.scrollIntoView) b.scrollIntoView({ inline: "center", block: "nearest" });
  }
  for (const s of document.querySelectorAll("main > section")) s.classList.toggle("hidden", s.id !== "tab-" + name);
  store.set("tab", name);
  nav.ball();
  if (name === "inizio") home.show(); else home.hide();
  if (name === "campo") fieldTab.show(); else fieldTab.hide();
  if (name === "robot") robotTab.show();
  if (name === "palestra") drillTab.show();
  if (name === "camera") cameraTab.show();
  if (name === "telemetria") telemetryTab.show();
  if (name === "taratura") trialTab.show();
}

// ---- Primi passi: what a new user does first, with the state of each step -----------------

const welcome = {
  render(st) {
    const box = $("welcome");
    if (!st || (store.get("welcome-hidden", false) && !this.open)) { box.classList.add("hidden"); return; }
    const ready = !!st.webots && st.compiler.ok && (!st.webots_version || st.webots_version === st.webots_wanted);
    const built = st.sketches.length > 0 && st.sketches.every((x) => x.state === "pronto");
    const played = st.matches.length > 0;
    // The team's own code: a sketch that is not one of the simulator's examples.
    const own = st.sketches.some((x) => !/^(esempio|prova)_/.test(x.name));
    const steps = [
      { done: ready, title: "Webots e compilatore pronti",
        text: ready ? (st.package ? "Tutto a posto: sono nel pacchetto." : "Tutto a posto.") : !st.webots ? "Webots non trovato: usa il pacchetto di ICARO Sim o installa Webots " + st.webots_wanted + "."
          : !st.compiler.ok ? st.compiler.hint : "Serve Webots " + st.webots_wanted + "." },
      { done: built, title: "Compila tutto", text: built ? "Tutti gli sketch sono compilati." : "Una volta sola, qualche minuto: dopo si ricompila solo quello che cambi.",
        action: built ? null : { label: "Compila tutto", run: () => $("build-all").click(), busy: true } },
      { done: played, title: "Gioca una partita di prova", text: played ? "Fatto: la rivedi qui sotto."
          : "Due robot di esempio per squadra, due tempi da un minuto, in 3D qui nella pagina.",
        action: played ? null : { label: "▶ Gioca 1 minuto", run: () => this.play(), busy: true } },
      { done: own, title: "Metti il tuo codice", text: own ? "C'è: provalo nel Campo di prova, poi giocaci una partita."
          : "Importa il progetto PlatformIO del robot (o crea uno sketch) in Codice, poi provalo nel Campo di prova.",
        action: own ? { label: "Campo di prova", run: () => showTab("campo") } : { label: "Apri Codice", run: () => showTab("sketch") } },
    ];
    const next = steps.findIndex((x) => !x.done);
    box.classList.toggle("hidden", next < 0 && !this.open);  // all done: the page starts with the project
    const hide = el("button", { class: "btn small ghost", title: "Si riapre dalla palette dei comandi (Ctrl+K): «Primi passi»",
      onclick: () => { store.set("welcome-hidden", true); this.open = false; this.render(STATUS); } }, "Nascondi");
    box.replaceChildren(
      el("div", { class: "card-head" },
        el("h2", { id: "welcome-title" }, "Primi passi"),
        el("span", { class: "muted small" }, next < 0 ? "tutto pronto: puoi nascondere questo riquadro"
          : steps.filter((x) => x.done).length + " di " + steps.length + " fatti"),
        el("div", { class: "card-actions" }, hide)),
      el("ol", { class: "welcome-steps" }, steps.map((x, i) => el("li", { class: x.done ? "done" : i === next ? "next" : "" },
        el("span", { class: "welcome-n", "aria-hidden": "true" }, x.done ? "✓" : String(i + 1)),
        el("div", { class: "welcome-txt" }, el("b", null, x.title), el("span", { class: "muted small" }, x.text)),
        x.action ? el("button", { class: "btn small" + (i === next ? " primary" : ""), "data-act": x.action.busy ? "1" : null,
          disabled: x.action.busy && job.polling, onclick: x.action.run }, x.action.label) : null))));
  },

  play() {
    const one = $("half").querySelector('button[data-v="60"]');
    if (one) one.click();
    showTab("partita");
    matchTab.play();
  },

  show() { store.set("welcome-hidden", false); this.open = true; showTab("inizio"); this.render(STATUS); },
};

// ---- Inizio: the project, its last match played again on the field, its robot ----------------

const home = {
  pitch: null,     // makePitch("home-pitch")
  match: null,     // the match on the field: {id, data (poses), score}
  robot: null,     // name of the robot drawn
  t: 0,

  init() {
    this.pitch = makePitch("home-pitch", null, 0);
    $("home-play").addEventListener("click", () => { showTab("partita"); $("play").focus({ preventScroll: true }); });
    $("home-field").addEventListener("click", () => showTab("campo"));
    $("home-robot-open").addEventListener("click", () => this.openRobot());
    $("home-review").addEventListener("click", () => this.match && matchTab.review(this.match.id));
  },

  async openRobot() {
    const name = $("project-robot").value;
    showTab("robot");
    await robotTab.show();
    if (robotTab.selected !== name && robotTab.confirmLeave()) robotTab.select(name);
  },

  visible() { return !$("tab-inizio").classList.contains("hidden"); },
  show() { this.robot = null; this.render(); },
  hide() { this.playing = false; },

  render() {
    if (!STATUS || !this.visible()) return;
    const st = STATUS, name = $("project-select").value, sk = st.sketches.find((x) => x.name === name);
    // A long name breaks after an underscore.
    $("home-project").replaceChildren(...(name || "Nessuno sketch ancora").split(/(?<=_)/).flatMap((part) => [part, el("wbr")]));
    const ready = sk && sk.state === "pronto";
    $("home-state").replaceChildren(...(sk ? [el("span", { class: "badge " + (ready ? "ok" : "warn") }, ready ? "compilato" : sk.state),
      " sul robot ", el("b", null, $("project-robot").value)] : ["Creane uno in Codice, o importa il progetto del robot vero."]));
    this.ways(st);
    this.showRobot($("project-robot").value);
    this.showMatch(st);
  },

  // What can be done from here, each with how things are now.
  ways(st) {
    const row = (tab, title, text, now) => el("a", { class: "home-way", href: "#" + tab, onclick: (e) => { e.preventDefault(); showTab(tab); } },
      el("span", null, el("b", null, title), el("small", null, text)), el("span", { class: "home-now" }, now));
    const own = st.sketches.filter((x) => !/^(esempio|prova|misura)_/.test(x.name)).length;
    const old = st.sketches.filter((x) => x.state !== "pronto").length;
    const played = st.matches.filter((m) => m.score && !m.drill).length;
    $("home-ways").replaceChildren(
      row("sketch", "Scrivi il codice", "Lo stesso programma del Teensy, compilato per il simulatore.",
        old ? `${old} da compilare` : own ? `${own} vostri` : `${st.sketches.length} sketch`),
      row("campo", "Provalo sul campo", "Carica, guarda sensori e Serial, sposta la palla.", st.campo && st.campo.acceso ? "acceso" : "spento"),
      row("palestra", "Allena una situazione", "Lo stesso caso tante volte: quante ne riesce?", this.drills === undefined ? "" : `${this.drills} situazioni`),
      row("partita", "Gioca e confronta", "Partite 2 contro 2 con l'arbitro, e serie tra due versioni.", played ? `${played} giocate` : "nessuna ancora"),
      row("robot", "Progetta il robot", "Motori, sensori e pezzi: scopri come va prima di costruirlo.", `${st.robots.length} robot`));
    if (this.drills === undefined) {
      this.drills = null;
      api("GET", "/api/situazioni").then((r) => { this.drills = r.situazioni.length; if (STATUS) this.ways(STATUS); }).catch(() => {});
    }
  },

  async showRobot(name) {
    if (!name || this.robot === name) return;
    this.robot = name;
    $("home-robot-name").textContent = name;
    try {
      const { config } = await api("GET", "/api/robot?name=" + encodeURIComponent(name));
      const [fields, given, design] = await Promise.all([
        robotTab.fields ? { fields: robotTab.fields } : api("GET", "/api/robot/fields"),
        api("POST", "/api/componenti/campi", { componenti: config.componenti || {}, config }),
        api("POST", "/api/robot/progetto", { config, confronta: "" })]);
      if (this.robot !== name) return;  // another one chosen meanwhile
      const base = Object.fromEntries(fields.fields.map((f) => [f.name, f.default]));
      const val = (k) => (k in config ? config[k] : k in given.fields ? given.fields[k][0] : base[k]);
      robotTab.drawTopOf($("home-robot-top"), val);
      const r = design.robot;
      const figure = (id) => {
        const row = design.righe.find((x) => x.id === id);
        return !row || r.errori ? null : el("div", null, el("dt", null, row.nome.replace(/ da fermo$/, "")),
          el("dd", null, r[id] === null || r[id] === undefined ? "—" : num(r[id] * row.fattore, row.decimali), el("small", null, " " + row.unita)));
      };
      $("home-figures").replaceChildren(...["avanti", "metro", "rotazione", "massa"].map(figure).filter(Boolean));
      const warn = r.errori ? r.errori.map(robotProblem) : r.avvisi.filter((a) => a.livello !== "nota").map((a) => a.testo);
      $("home-robot-note").textContent = warn.length ? warn[0] + (warn.length > 1 ? ` (e altri avvisi: ${warn.length - 1})` : "") : "Nessun avviso dal banco di progetto.";
    } catch (e) {
      $("home-figures").replaceChildren();
      $("home-robot-note").textContent = "Questo robot non si legge: " + e.message;
    }
  },

  // The last match with its poses, played again and again.
  async showMatch(st) {
    const m = st.matches.find((x) => x.score && !x.drill && (x.files || []).includes("poses.csv"));
    $("home-review").classList.toggle("hidden", !m);
    if (!m) {
      this.match = null;
      this.playing = false;
      $("home-score").replaceChildren();
      $("home-match-note").textContent = "Qui gira l'ultima partita giocata: ancora nessuna.";
      this.pitch.draw({ ball: [0, 0], robots: [["Y1", -0.35, 0, 0], ["Y2", -0.85, 0.05, 0], ["B1", 0.4, 0.25, 180], ["B2", 0.85, 0, 180]].map(([n, x, y, a]) =>
        ({ name: n, team: n[0] === "Y" ? "yellow" : "blue", x, y, yaw: a * Math.PI / 180 })) });
      return;
    }
    if (!this.match || this.match.id !== m.id) {
      this.match = { id: m.id, data: null };
      const side = (team) => el("span", { class: team }, m[team].sketch);
      $("home-score").replaceChildren(side("yellow"), el("b", null, `${m.score.yellow} – ${m.score.blue}`), side("blue"));
      $("home-match-note").textContent = "L'ultima partita, " + stampText(m.stamp);
      this.pitch.draw({});
      let data = null;
      try { data = await api("GET", "/api/match/poses?id=" + encodeURIComponent(m.id)); } catch (e) { /* the empty field stays */ }
      if (!this.match || this.match.id !== m.id || !data || data.t.length < 2) return;
      this.match.data = data;
      this.t = data.t[Math.max(0, data.phase.indexOf("play"))];
    }
    this.play();
  },

  play() {
    if (this.playing || !this.match || !this.match.data) return;
    this.frame();
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    this.playing = true;
    const turn = (this.turn = (this.turn || 0) + 1);  // left and opened again at once: only the newest goes on
    let last = performance.now();
    const step = (now) => {
      if (turn !== this.turn) return;
      if (!this.playing || !this.visible() || !this.match || !this.match.data) { this.playing = false; return; }
      this.t += Math.min(0.1, (now - last) / 1000) * 1.5;  // a little faster than real time
      last = now;
      this.frame();
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  },

  frame() {
    const d = this.match.data, ts = d.t;
    if (this.t >= ts[ts.length - 1]) this.t = ts[0];
    let i = this.at || 0;
    if (i >= ts.length - 1 || ts[i] > this.t) i = 0;
    while (i < ts.length - 2 && ts[i + 1] <= this.t) i++;
    this.at = i;
    const f = Math.max(0, Math.min(1, (this.t - ts[i]) / Math.max(1e-6, ts[i + 1] - ts[i])));
    // Between two samples; a jump (the referee moved it) is not a movement.
    const mix = (xs) => (Math.abs(xs[i + 1] - xs[i]) > 0.35 ? xs[i] : xs[i] + f * (xs[i + 1] - xs[i]));
    const turn = (a) => { const by = Math.atan2(Math.sin(a[i + 1] - a[i]), Math.cos(a[i + 1] - a[i])); return a[i] + f * by; };
    this.pitch.draw({ ball: [mix(d.ball[0]), mix(d.ball[1])], robots: Object.entries(d.robots).map(([n, r]) =>
      ({ name: n, team: n[0] === "Y" ? "yellow" : "blue", x: mix(r.x), y: mix(r.y), yaw: turn(r.yaw), out: !!r.out[i] })) });
  },
};

// ---- Navigation: sidebar, project, command palette -----------------------------------------

// The sections in sidebar order (Alt+1..9), read from the page.
const navTabs = () => [...document.querySelectorAll("#tabs button[data-tab]")]
  .map((b) => ({ tab: b.dataset.tab, label: b.textContent.trim() }));

// Keys typed in a text field belong to the field.
function typing(e) {
  const t = e.target;
  if (!t || !t.tagName) return false;
  if (t.isContentEditable || t.tagName === "TEXTAREA") return true;
  return t.tagName === "INPUT" && !/^(range|checkbox|radio|button)$/.test(t.type);
}

// The project: one sketch and one robot configuration, pre-selected in the selects that take
// them (the sketch and the robot select keep their own choice afterwards).
const PROJECT_SKETCH_SELECTS = ["yellow-sketch", "yellow2-sketch", "blue-sketch", "blue2-sketch", "live-sketch"];

const project = {
  init() {
    $("project-select").addEventListener("change", () => { this.choose($("project-select").value); home.render(); });
    $("project-robot").addEventListener("change", () => { this.chooseRobot($("project-robot").value); home.render(); });
  },
  render(st) {
    const sketches = st.sketches.map((s) => s.name);
    const robots = st.robots;
    let name = store.get("project", null);
    if (!sketches.includes(name)) name = sketches.includes($("yellow-sketch").value) ? $("yellow-sketch").value : sketches[0] || "";
    let robot = store.get("project-robot", "standard");
    if (!robots.includes(robot)) robot = robots[0] || "";
    fill($("project-select"), sketches.map((n) => ({ value: n, label: n })), name);
    fill($("project-robot"), robots.map((n) => ({ value: n, label: n })), robot);
    this.crumb();
  },
  // Set a select to value (when it has it) as if the user had chosen it.
  pick(select, value) {
    if (!select || select.value === value || ![...select.options].some((o) => o.value === value)) return;
    select.value = value;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  },
  choose(name) {
    if (!name) return;
    store.set("project", name);
    $("project-select").value = name;
    for (const id of PROJECT_SKETCH_SELECTS) this.pick($(id), name);
    this.crumb();
  },
  chooseRobot(name) {
    if (!name) return;
    store.set("project-robot", name);
    $("project-robot").value = name;
    fieldTab.useModel(name);
    robotTab.follow(name);
    for (const s of document.querySelectorAll(".robot-select")) this.pick(s, name);
    this.crumb();
  },
  crumb() {
    const name = $("project-select").value, robot = $("project-robot").value;
    $("crumb").replaceChildren(...(name ? [el("b", null, name),
      el("span", { class: "muted" }, " su "), el("b", null, robot || "—")] : []));
  },
};

const nav = {
  init() {
    this.collapse(store.get("nav-collapsed", false));
    $("nav-collapse").addEventListener("click", () => this.collapse(!document.body.classList.contains("nav-collapsed")));
    $("palette-open").addEventListener("click", () => palette.open());
    if (/Mac|iPhone|iPad/.test(navigator.platform || "")) {
      $("palette-open").querySelector("kbd").textContent = "⌘ K";
      $("palette-open").title = "Comandi e sezioni (⌘K)";
    }
    document.addEventListener("keydown", (e) => this.key(e));
    // The sidebar sits under the sticky header, whose height depends on the window width.
    const header = document.querySelector("header");
    const fit = () => document.documentElement.style.setProperty("--header-h", header.offsetHeight + "px");
    if (window.ResizeObserver) {
      new ResizeObserver(fit).observe(header);
      new ResizeObserver(() => this.ball()).observe($("tabs"));
    }
    fit();
  },
  // The orange ball beside the section shown.
  ball() {
    const on = document.querySelector("#tabs button.active");
    if (on) $("nav-ball").style.transform = `translateY(${on.offsetTop + on.offsetHeight / 2 - 6}px)`;
  },
  collapse(on) {
    document.body.classList.toggle("nav-collapsed", !!on);
    store.set("nav-collapsed", !!on);
    $("nav-collapse").title = on ? "Allarga il menu" : "Riduci il menu alle sole icone";
  },
  // Ctrl+K / Cmd+K: the palette; Alt+1..9: the sections. The replay keys ignore Ctrl, Cmd and Alt.
  key(e) {
    if (palette.node && !palette.node.classList.contains("hidden")) {  // the palette has its own keys
      if (e.key === "Escape") palette.close();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "k" || e.key === "K")) {
      if (e.target && e.target.tagName === "TEXTAREA") return;
      e.preventDefault();
      palette.open();
      return;
    }
    if (e.altKey && !e.ctrlKey && !e.metaKey && /^Digit[1-9]$/.test(e.code || "") && !typing(e)) {
      const tab = navTabs()[Number(e.code.slice(5)) - 1];
      if (!tab) return;
      e.preventDefault();
      showTab(tab.tab);
    }
  },
};

const palette = {
  node: null,
  items: [],
  shown: [],
  at: 0,
  build() {
    this.input = el("input", { type: "text", class: "palette-input", placeholder: "Cerca una sezione, un comando o un progetto…",
      "aria-label": "Cerca", autocomplete: "off", spellcheck: "false" });
    this.list = el("ul", { class: "palette-list", role: "listbox" });
    const box = el("div", { class: "palette-box", role: "dialog", "aria-modal": "true", "aria-label": "Comandi" },
      this.input, this.list,
      el("div", { class: "palette-foot muted" }, el("kbd", null, "↑"), el("kbd", null, "↓"), " scegli · ",
        el("kbd", null, "Invio"), " apri · ", el("kbd", null, "Esc"), " chiudi"));
    this.node = el("div", { class: "palette hidden", onmousedown: (e) => { if (e.target === this.node) this.close(); } }, box);
    document.body.append(this.node);
    this.input.addEventListener("input", () => { this.at = 0; this.render(); });
    this.input.addEventListener("keydown", (e) => this.key(e));
  },
  collect() {
    const items = navTabs().map((t, i) => ({ kind: "Sezione", label: t.label, hint: "Alt+" + (i + 1), run: () => showTab(t.tab) }));
    items.push({ kind: "Comando", label: "Compila tutto", run: () => $("build-all").click() });
    items.push({ kind: "Comando", label: "Primi passi", run: () => welcome.show() });
    items.push({ kind: "Comando", label: "Tema chiaro o scuro", run: () => $("theme").click() });
    items.push({ kind: "Comando", label: "Menu: riduci o allarga", run: () => nav.collapse(!document.body.classList.contains("nav-collapsed")) });
    for (const o of $("project-select").options) items.push({ kind: "Progetto", label: o.value, run: () => project.choose(o.value) });
    items.push({ kind: "Comando", label: "Importa un robot da Fusion", run: () => { showTab("robot"); fusion.choose(); } });
    for (const o of $("project-robot").options) items.push({ kind: "Robot", label: o.value, run: () => project.chooseRobot(o.value) });
    return items;
  },
  open() {
    if (!this.node) this.build();
    this.items = this.collect();
    this.input.value = "";
    this.at = 0;
    this.render();
    this.back = document.activeElement;
    this.node.classList.remove("hidden");
    this.input.focus();
  },
  close() {
    if (!this.node || this.node.classList.contains("hidden")) return;
    this.node.classList.add("hidden");
    this.input.blur();
    if (this.back && this.back.focus && document.contains(this.back)) this.back.focus();
  },
  render() {
    const words = this.input.value.toLowerCase().split(/\s+/).filter(Boolean);
    this.shown = this.items.filter((it) => words.every((w) => (it.kind + " " + it.label).toLowerCase().includes(w)));
    this.at = Math.max(0, Math.min(this.at, this.shown.length - 1));
    this.list.replaceChildren(...this.shown.map((it, i) => el("li", {
      class: i === this.at ? "on" : null, role: "option", "aria-selected": i === this.at ? "true" : "false",
      onmousemove: () => { if (this.at !== i) { this.at = i; this.mark(); } },
      onclick: () => this.run(i),
    }, el("span", { class: "palette-kind" }, it.kind), el("span", { class: "palette-label" }, it.label),
      it.hint ? el("kbd", null, it.hint) : null)));
    if (!this.shown.length) this.list.append(el("li", { class: "empty" }, "Niente da mostrare"));
  },
  mark() {
    [...this.list.children].forEach((li, i) => {
      li.classList.toggle("on", i === this.at);
      if (i === this.at) li.scrollIntoView({ block: "nearest" });
    });
  },
  run(i) {
    const it = this.shown[i];
    this.close();
    if (it) it.run();
  },
  key(e) {
    if (e.key === "Escape") this.close();
    else if (e.key === "ArrowDown") { this.at = Math.min(this.shown.length - 1, this.at + 1); this.mark(); }
    else if (e.key === "ArrowUp") { this.at = Math.max(0, this.at - 1); this.mark(); }
    else if (e.key === "Enter") this.run(this.at);
    else return;
    e.preventDefault();
    e.stopPropagation();
  },
};

// ---- Status and header ---------------------------------------------------------------------

async function refresh() {
  const st = await act(() => api("GET", "/api/status"));
  if (!st) return;
  STATUS = st;
  renderChips(st);
  if (!pitch.geo) pitch.show(false);  // the empty field, until a match or a replay
  matchTab.render(st);
  refereeRules.render(st);
  robotTab.renderList(st);
  const robotOptions = st.robots.map((r) => ({ value: r, label: r }));
  for (const s of document.querySelectorAll(".robot-select")) fill(s, robotOptions, s.value || store.get(s.id, "standard"));
  const scripts = st.omni.scripts.map((n) => ({ value: n, label: n }));
  for (const s of document.querySelectorAll(".camera-script")) fill(s, scripts, s.value || store.get(s.id, st.omni.default));
  env.fill(st.omni.lights);
  matchTab.teamRows();
  cameraTab.render(st);
  project.render(st);
  sketchTab.render(st);  // after the project: its sketch comes first
  welcome.render(st);
  home.render();
  if (st.job && st.job.state === "running" && !job.polling) follow(st.job, true);
}

function renderChips(st) {
  const chips = [];
  if (!st.webots) {
    const a = el("a", { target: "_blank", rel: "noopener" }, "Scarica Webots " + st.webots_wanted);
    a.href = st.webots_download;
    chips.push(el("span", { class: "chip bad" }, el("i", { class: "dot" }), "Webots non trovato · ", a));
  } else if (st.webots_version && st.webots_version !== st.webots_wanted) {
    chips.push(el("span", { class: "chip bad", title: st.webots },
      el("i", { class: "dot" }), `Webots ${st.webots_version}: serve ${st.webots_wanted}`));
  } else {
    chips.push(el("span", { class: "chip ok", title: st.webots }, el("i", { class: "dot" }), "Webots " + (st.webots_version || "")));
  }
  chips.push(st.compiler.ok
    ? el("span", { class: "chip ok" }, el("i", { class: "dot" }), "Compilatore pronto")
    : el("span", { class: "chip bad", title: st.compiler.hint }, el("i", { class: "dot" }), st.compiler.hint));
  if (!st.compiler.ok && st.compiler.install) {
    const b = el("button", { class: "btn small", id: "install-tools" }, "Installa i Command Line Tools");
    b.addEventListener("click", async () => {
      const res = await act(() => api("POST", "/api/compilatore/installa", {}));
      if (res) toast(res.message, "ok");
    });
    chips.push(b);
  }
  if (st.package) {
    chips.push(el("span", { class: "chip ok", title: "Pacchetto unico: Webots " + st.package.webots + " dentro" },
      el("i", { class: "dot" }), "Pacchetto " + st.package.versione));
  }
  $("chips").replaceChildren(...chips);
}

// ---- Jobs and console ----------------------------------------------------------------------

const JOB_DONE = { build: "Compilazione riuscita", match: "Partita finita", series: "Serie finita", drill: "Prove finite", try: "Prova finita",
  rules: "Controllo finito", trial: "Prove finite", preview: "Anteprima pronta", live: "Camera in campo finita",
  tune: "Ricerca finita", campo: "Campo di prova acceso", carica: "Programma caricato" };

function setBusy(busy, title) {
  $("job").classList.toggle("hidden", !busy);
  $("job-title").textContent = title || "";
  for (const b of document.querySelectorAll("[data-act]")) {
    // An element disabled for its own reason (data-off: e.g. the field is off) stays so.
    b.disabled = busy || b.dataset.off === "1";
  }
}

// Starts following job `snap` (just started, or found running when the page opened).
function follow(snap, resumed) {
  job.id = snap.id;
  job.since = 0;
  consoleLine("== " + snap.title + (resumed ? " (in corso)" : ""), "sec");
  if (snap.kind === "build" || snap.kind === "try") openConsole(true);
  if (snap.kind === "match") matchTab.started();
  if (snap.kind === "series") seriesTab.started();
  if (snap.kind === "live") cameraTab.liveStarted(snap);
  update(snap);
  poll();
}

async function poll() {
  if (job.polling) return;
  job.polling = true;
  try {
    for (;;) {
      const s = await api("GET", "/api/job?since=" + job.since);
      if (!s) break;
      if (s.id !== job.id) {
        // A job started elsewhere (Upload from PlatformIO, another window): followed fully.
        job.id = s.id; job.since = 0;
        if (s.kind === "match") matchTab.started();
        if (s.kind === "series") seriesTab.started();
        if (s.kind === "live") cameraTab.liveStarted(s);
        continue;
      }
      for (const line of s.lines) consoleLine(line);
      job.since = s.next;
      update(s);
      if (s.state !== "running") { finished(s); break; }
      await sleep(500);
    }
  } catch (e) {
    toast(e.message, "bad");
    setBusy(false);
  } finally {
    job.polling = false;
  }
}

function update(s) {
  setBusy(s.state === "running", s.title);
  if (s.kind === "match" && s.live) matchTab.live(s.live, s.state === "running");
  if (s.kind === "series" && s.series) seriesTab.show(s.series, s.state === "running");
  if (s.kind === "drill" && s.drill) drillTab.results(s.drill, s.state === "running");
  if (s.kind === "tune" && s.tune) tuneCard.show(s.tune, s.state === "running");
}

function finished(s) {
  setBusy(false);
  if (s.state === "done") toast(JOB_DONE[s.kind] || "Fatto", "ok");
  else if (s.state === "stopped") toast("Fermato");
  else toast(s.error || "Non riuscito", "bad");
  const errors = s.result && s.result.errors;
  sketchTab.errors(s.state === "failed" ? errors : []);
  if (errors && errors.length) openConsole(true);
  if (s.kind === "match") matchTab.finished(s);
  if (s.kind === "series" && s.result) seriesTab.show(s.result, false);
  if (s.kind === "drill" && s.drill) drillTab.results(s.drill, false);
  if (s.kind === "tune") tuneCard.finished(s);
  if (s.kind === "rules") robotTab.rules(s);
  if (s.kind === "trial") trialTab.finished(s);
  if (s.kind === "preview") robotTab.preview(s);
  if (s.kind === "live") cameraTab.liveEnded(s);
  if (s.kind === "campo" || s.kind === "carica") fieldTab.poll();
  refresh();
}

const MAX_CONSOLE = 3000;
function consoleLine(text, kind) {
  const pre = $("console-text");
  const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
  if (!kind) {
    if (/: (fatal )?error:|^FAIL|Error|ERROR|Traceback/.test(text)) kind = "err";
    else if (/warning:|WARNING/i.test(text)) kind = "warn";
    else if (text.startsWith("== ")) kind = "sec";
  }
  pre.append(el("span", { class: kind || null }, text + "\n"));
  while (pre.childNodes.length > MAX_CONSOLE) pre.firstChild.remove();
  if (atEnd) pre.scrollTop = pre.scrollHeight;
}

function openConsole(open) {
  document.body.classList.toggle("console-open", open);
  $("console-toggle").textContent = open ? "▾ chiudi" : "▴ apri";
  store.set("console", open);
  if (open) { const pre = $("console-text"); pre.scrollTop = pre.scrollHeight; }
}

// ---- Partita -------------------------------------------------------------------------------

const ROBOT_NAMES = { Y1: "Giallo 1", Y2: "Giallo 2", B1: "Blu 1", B2: "Blu 2" };
const TEAM_NAMES = { yellow: "gialli", blue: "blu" };
// The "sketch" of a team that plays with the programs loaded on its robots (app/flash_app.py FROM_FIELD).
const FROM_FIELD = "@campo";
const TEAM_ROBOTS = { yellow: ["giallo1", "giallo2"], blue: ["blu1", "blu2"] };
const TEAMS = ["yellow", "blue"];
const robotName = (r) => ROBOT_NAMES[r] || r || "?";
// Why the referee deemed a robot damaged (controllers/referee/rcj_rules.py).
const DAMAGE_TEXT = {
  flipped: "ribaltato", still: "fermo da troppo", early_start: "partito prima del via", ball_out: "palla fuori dal campo",
  repeated_out_of_bounds: "troppe uscite", repeated_multiple_defense: "troppe difese multiple", referee: "deciso dall'arbitro",
};

// Colour of the dot of an event in the list.
const EVENT_KIND = { goal: "goal", half_time: "time", match_end: "time", damaged: "damage", team_damaged: "damage",
  out_of_bounds: "foul", pushed_out: "foul", multiple_defense: "foul", pushing: "foul", ball_out: "foul",
  lack_of_progress: "foul", unstuck: "foul", goal_disallowed: "foul", righted: "foul", robot_return: "time" };
// Why the referee did not grant a goal.
const DISALLOW_TEXT = { pushing: "spinta in area", out_of_bounds: "segnato da un robot fuori campo" };
const HISTORY_SHOWN = 8;  // matches listed before "Mostra tutte"

const DRILL_WHY = { gol: "gol", subito: "gol subito", tempo: "tempo scaduto", fuori: "robot fuori", palla_fuori: "palla fuori",
  resistito: "resistito fino alla fine", allontanata: "palla allontanata", toccata: "palla toccata" };  // as drill.WHY
function eventText(e) {
  switch (e.event) {
    case "goal": return "GOL dei " + (TEAM_NAMES[e.team] || e.team);
    case "half_time": return "Fine del primo tempo";
    case "match_end": return "Fine della partita";
    case "try_start": return `Prova ${e.try}: via`;
    case "try_end": return `Prova ${e.try}: ${e.ok ? "riuscita" : "fallita"} (${DRILL_WHY[e.why] || e.why}, ${num(e.time, 1)} s)`;
    case "drill_start": return `Palestra: ${e.tries} prove`;
    case "out_of_bounds": return "Fuori campo: " + robotName(e.robot);
    case "pushed_out": return "Spinto fuori: " + robotName(e.robot) + (e.by ? " (da " + robotName(e.by) + ")" : "");
    case "damaged": return "Robot danneggiato: " + robotName(e.robot) + (DAMAGE_TEXT[e.reason] ? " (" + DAMAGE_TEXT[e.reason] + ")" : "");
    case "team_damaged": return "Squadra dei " + (TEAM_NAMES[e.team] || e.team) + " tutta danneggiata: un gol agli altri ogni " + (e.every || 30) + " s";
    case "unstuck": return "Robot incastrati staccati: " + (e.robots || []).map(robotName).join(" e ");
    case "paused": return "Partita in pausa (arbitro)";
    case "resumed": return "Si riprende";
    case "multiple_defense": return "Difesa multipla: " + robotName(e.robot);
    case "pushing": return "Spinta tra " + (e.robots || []).map(robotName).join(" e ");
    case "lack_of_progress": return "Mancanza di progresso: " + (e.returned ? "rientra chi ha finito la penalità" : "palla al punto neutro");
    case "robot_return": return "Rientra: " + robotName(e.robot);
    case "ball_out": return "Palla fuori (ultimo tocco " + robotName(e.robot) + ")";
    case "goal_disallowed": return "Gol dei " + (TEAM_NAMES[e.team] || e.team) + " annullato (" + (DISALLOW_TEXT[e.reason] || e.reason) + ")";
    case "righted": return "Rimesso in piedi: " + robotName(e.robot) + " (ribaltato da un avversario)";
    default: return e.event;
  }
}

// The 3D view inside the app (fase 27a): Webots started with --stream sends the scene over a
// WebSocket on its port; its web client (<webots-view>, served by the app at /wwi/ from the
// Webots installation or a copy of cyberbotics.com/wwi) draws it. The client allows one view
// per page (global ids "view3d", "canvas" and one WebAssembly renderer): one <webots-view> moves
// between the boxes (#match-3d, #field-3d) and shows one stream at a time, the one of the tab
// in sight.
const view3d = {
  loading: null,
  view: null,
  box: null,   // box id shown
  port: null,  // port connected

  load() {
    if (!this.loading) {
      this.loading = import("/wwi/WebotsView.js").then(() => customElements.whenDefined("webots-view"));
      this.loading.catch(() => { this.loading = null; });  // try again at the next show()
    }
    return this.loading;
  },

  init(id) {
    const box = $(id);
    box.querySelector(".view3d-full").addEventListener("click", () => {
      const host = box.querySelector(".view3d-host");
      if (host.requestFullscreen) host.requestFullscreen().catch(() => toast("Lo schermo intero non è permesso qui", "bad"));
    });
    new ResizeObserver(() => { if (this.box === id && this.view && this.view.resize) this.view.resize(); })
      .observe(box.querySelector(".view3d-host"));
  },

  note(id, text) { $(id).querySelector(".view3d-note").textContent = text; },

  async show(id, port) {
    if (this.box === id && this.port === port) return;
    if (this.box && this.box !== id) this.hide(this.box);
    this.box = id;
    this.port = port;
    $(id).classList.remove("hidden");
    this.note(id, "Si collega a Webots…");
    try {
      await this.load();
    } catch (e) {
      this.note(id, "Il visore 3D di Webots non si carica: la prima volta serve internet (poi resta nel " +
        "progetto, in build/wwi). Intanto scegli «Finestra di Webots».");
      return;
    }
    if (this.box !== id || this.port !== port) return;
    if (!this.view) {
      this.view = document.createElement("webots-view");
      // The app drives the simulation: no robot windows (each would open its own socket),
      // no editor, no world list.
      Object.assign(this.view, { showRobotWindow: false, showIde: false, showWorldSelection: false,
        showCustomWindow: false, showQuit: false, showReload: false });
    }
    const view = this.view;
    view.onready = () => {
      // The client pauses Webots while it loads the scene (W3dScene.js, also in broadcast):
      // the simulation goes on in real time, as Webots started it.
      view.sendMessage("real-time:-1");
      if (this.box === id) this.note(id, `Vista 3D da Webots (porta ${port}): trascina per girare, rotellina per lo zoom.`);
    };
    view.ondisconnect = () => { if (this.box === id && this.port === port) this.note(id, "Webots si è chiuso."); };
    $(id).querySelector(".view3d-host").append(view);
    // Broadcast: the page moves only its own camera; the simulation is driven by the app.
    view.connect(`ws://${location.hostname}:${port}`, "w3d", true, false, -1, "/wwi/images/loading/default_thumbnail.png");
  },

  hide(id) {
    $(id).classList.add("hidden");
    if (this.box !== id) return;
    this.box = this.port = null;
    if (this.view) this.view.close();
  },
};

const matchTab = {
  init() {
    for (const id of ["half", "mode", "match-where", "view", "series-n", "series-parallel", "series-half"]) {
      const seg = $(id);
      const saved = store.get(id, null);
      for (const b of seg.querySelectorAll("button")) {
        if (saved !== null) b.classList.toggle("on", b.dataset.v === String(saved));
        b.addEventListener("click", () => {
          for (const o of seg.querySelectorAll("button")) o.classList.toggle("on", o === b);
          store.set(id, b.dataset.v);
        });
      }
    }
    for (const id of ["record", "telemetry", "field-only"]) {
      $(id).checked = store.get(id, false);
      $(id).addEventListener("change", () => store.set(id, $(id).checked));
    }
    // Where the 3D view goes (fase 27a) and the shot (fase 22): only with the 3D view; "Solo il
    // campo" (fase 19) only with the Webots window (in the app: "Schermo intero" on the view).
    const fieldOnly = () => {
      for (const node of document.querySelectorAll("#tab-partita .watch-only")) node.classList.toggle("hidden", this.seg("mode") === "fast");
      if (this.seg("mode") !== "fast") $("field-only-box").classList.toggle("hidden", this.seg("match-where") !== "window");
    };
    for (const id of ["mode", "match-where"]) for (const b of $(id).querySelectorAll("button")) b.addEventListener("click", fieldOnly);
    fieldOnly();
    view3d.init("match-3d");
    // The line next to ▶ Gioca says what will be played: it follows every choice of the tab.
    const later = () => setTimeout(() => this.summary(), 0);
    $("tab-partita").addEventListener("change", later);
    $("tab-partita").addEventListener("click", later);
    // The human referee (app/icaro_app.py referee_command): only while a match runs.
    for (const b of $("sb-referee").querySelectorAll("button[data-do]")) {
      b.addEventListener("click", () => act(async () => {
        const body = { do: b.dataset.do };
        if (body.do === "damaged") body.robot = $("sb-robot").value;
        await api("POST", "/api/referee", body);
        toast("Arbitro: " + b.textContent + (body.robot ? " · " + robotName(body.robot) : ""));
      }));
    }
    for (const id of ["yellow-sketch", "blue-sketch", "yellow-robot", "blue-robot", "try-robot", "trial-robot",
      "yellow-camera", "blue-camera", "yellow2-sketch", "blue2-sketch", "yellow2-robot", "blue2-robot",
      "yellow2-camera", "blue2-camera", "live-robot", "live-script", "live-sketch", "off-script", "cs-template"]) {
      $(id).addEventListener("change", () => store.set(id, $(id).value));
    }
    for (const team of TEAMS) {
      const same = $(team + "-same");
      same.checked = store.get(team + "-same", true);
      same.addEventListener("change", () => { store.set(team + "-same", same.checked); this.teamRows(); });
      for (const id of [team + "-sketch", team + "-robot", team + "2-robot"]) $(id).addEventListener("change", () => this.teamRows());
    }
    $("play").dataset.act = "1";
    $("play").addEventListener("click", () => this.play());
  },

  seg(id) {
    // A saved choice that no button has any more (an older version's): the first button.
    let on = $(id).querySelector("button.on");
    if (!on) { on = $(id).querySelector("button"); on.classList.add("on"); }
    return on.dataset.v;
  },

  // The camera script of a robot ("yellow": robot 1, "yellow2": robot 2) only when its robot
  // configuration has the omni camera.
  hasCamera(robot) { return !!STATUS && STATUS.omni.cameras.includes($(robot + "-robot").value); },
  // Robot 2 of a team: its own sketch, configuration and camera only without "uguale al robot 1"
  // (the programs loaded on the robots are for the whole team: no sketch for robot 2 then).
  same(team) { return $(team + "-same").checked; },
  teamRows() {
    for (const team of TEAMS) {
      $(team + "2-box").classList.toggle("hidden", this.same(team));
      $(team + "2-sketch-field").classList.toggle("hidden", $(team + "-sketch").value === FROM_FIELD);
      for (const robot of [team, team + "2"]) $(robot + "-camera-row").classList.toggle("hidden", !this.hasCamera(robot));
    }
    this.summary();
  },

  // One line with what ▶ Gioca plays: teams, length, how to watch it, what is saved, the hall.
  summary() {
    const sketch = (id) => ($(id).value === FROM_FIELD ? "programmi caricati" : $(id).value || "—");
    const team = (t) => {
      const one = `${sketch(t + "-sketch")} (${$(t + "-robot").value || "—"})`;
      if (this.same(t)) return one;
      const second = $(t + "-sketch").value === FROM_FIELD ? "" : sketch(t + "2-sketch") + " ";
      return `${one} e ${second}(${$(t + "2-robot").value || "—"})`;
    };
    const segText = (id) => $(id).querySelector("button.on").textContent.trim();
    const fast = this.seg("mode") === "fast";
    const how = fast ? "veloce, senza grafica"
      : "in 3D, " + segText("view").toLowerCase() + ($("field-only").checked ? ", solo il campo" : "");
    const saved = [$("record").checked ? "replay 3D" : null, $("telemetry").checked ? "telemetria" : null].filter(Boolean);
    const hall = env.value("match-env");
    const room = [hall.light && hall.light !== "normale" ? "luce " + (LIGHT_LABELS[hall.light] || hall.light).toLowerCase() : null,
      hall.flicker > 0 ? "sfarfallio " + num(hall.flicker, 2) : null, hall.audience ? "pubblico" : null].filter(Boolean);
    $("env-summary").textContent = room.length ? "· sala: " + room.join(", ") : "· sala normale, senza pubblico";
    $("play-summary").replaceChildren(
      el("div", { class: "ps-teams" }, el("span", null, el("i", { class: "swatch yellow" }), " ", el("b", null, "Gialli"), " " + team("yellow")),
        el("span", null, el("i", { class: "swatch blue" }), " ", el("b", null, "Blu"), " " + team("blue"))),
      el("div", { class: "ps-more muted" }, [`2 tempi da ${segText("half")}`, how,
        saved.length ? "salva " + saved.join(" e ") : "senza replay 3D né telemetria", ...room,
        "arbitro: " + refereeRules.text()].join(" · ")));
  },

  render(st) {
    const options = st.sketches.map((s) => ({ value: s.name, label: s.name }));
    const fallback = st.sketches.some((s) => s.name === "esempio_attaccante") ? "esempio_attaccante" : (options[0] || {}).value;
    const keeper = st.sketches.some((s) => s.name === "esempio_portiere") ? "esempio_portiere" : fallback;
    for (const team of TEAMS) {
      const id = team + "-sketch", id2 = team + "2-sketch";
      const loaded = { value: FROM_FIELD, label: "Programmi caricati su " + TEAM_ROBOTS[team].join(" e ") };
      fill($(id), [...options, loaded], $(id).value || store.get(id, fallback));
      fill($(id2), options, $(id2).value || store.get(id2, keeper));
    }
    this.history(st.matches);
    seriesTab.history(st.series || []);
    $("demos").replaceChildren(...st.demos.map((d) => el("button", { class: "btn", onclick: () => act(async () => {
      await api("POST", "/api/demo", { id: d.id });
      toast("Webots si sta aprendo: " + d.title);
    }) }, d.title)));
  },

  // Sketches, robots and cameras of the two team cards, as the server wants them.
  teamBody() {
    const body = {
      yellow: $("yellow-sketch").value, blue: $("blue-sketch").value,
      yellow_robot: $("yellow-robot").value, blue_robot: $("blue-robot").value,
      yellow_camera: this.hasCamera("yellow") ? $("yellow-camera").value : null,
      blue_camera: this.hasCamera("blue") ? $("blue-camera").value : null,
    };
    // Robot 2: without these keys the server makes it as robot 1 (null camera: none).
    for (const team of TEAMS) {
      if (this.same(team)) continue;
      if (body[team] !== FROM_FIELD) body[team + "2"] = $(team + "2-sketch").value;
      body[team + "2_robot"] = $(team + "2-robot").value;
      body[team + "2_camera"] = this.hasCamera(team + "2") ? $(team + "2-camera").value : null;
    }
    return body;
  },

  async play() {
    const body = {
      ...this.teamBody(),
      half: Number(this.seg("half")), fast: this.seg("mode") === "fast",
      record: $("record").checked, telemetry: $("telemetry").checked,
      view3d: this.seg("match-where"),
      field_only: this.seg("mode") !== "fast" && this.seg("match-where") === "window" && $("field-only").checked,
      view: this.seg("view"),
      rules: refereeRules.value(),
      ...env.value("match-env"),
    };
    const snap = await act(() => api("POST", "/api/match", body));
    if (snap) {
      this.teams = body;
      follow(snap);
      if (!body.fast) toast("Webots si apre con la partita: il punteggio arriva anche qui.");
    }
  },

  started() {
    const t = this.teams || {};
    const text = (v) => (v === FROM_FIELD ? "programmi caricati" : v || "");
    const shown = (team) => text(t[team]) + (t[team + "2"] && t[team + "2"] !== t[team] ? " / " + t[team + "2"] : "");
    $("sb-yellow").textContent = "Gialli · " + shown("yellow");
    $("sb-blue").textContent = "Blu · " + shown("blue");
    $("sb-links").classList.add("hidden");
    this.live({ score: { yellow: 0, blue: 0 }, half: 1, t: 0, events: [] }, true);
    liveView.start();
  },

  live(live, running) {
    $("sb-referee").classList.toggle("hidden", !running || !!live.ended);
    for (const [id, goals] of [["sb-y", live.score.yellow], ["sb-b", live.score.blue]]) {
      const node = $(id), before = Number(node.textContent);
      node.textContent = goals;
      // A goal while the match runs: the number jumps.
      if (running && Number(goals) > before) {
        node.classList.remove("bump");
        void node.offsetWidth;
        node.classList.add("bump");
      }
    }
    $("sb-mid").textContent = live.ended ? "Finale" : running
      ? (live.t > 0 ? `${live.half}° tempo · ${Math.floor(live.t)} s` : "Si comincia…") : "Partita interrotta";
    $("sb-events").replaceChildren(...live.events.slice().reverse().map((e) =>
      el("li", { class: e.event === "goal" ? "goal" : null, title: running ? null : "Vedi nel replay",
        onclick: running ? null : () => replay.seek(e.t - 2) },
      el("span", { class: "t" }, num(e.t, 1) + " s"), el("i", { class: "k " + (EVENT_KIND[e.event] || "") }), eventText(e))));
  },

  finished(s) {
    liveView.stop();
    const info = s.result;
    if (!info) return;
    this.show(info, info.events || []);
  },

  // A finished match: score, events and links to its replay and telemetry.
  show(info, events) {
    $("sb-yellow").textContent = `Gialli · ${info.yellow.sketch} (${info.yellow.robot})`;
    $("sb-blue").textContent = `Blu · ${info.blue.sketch} (${info.blue.robot})`;
    const score = info.score || { yellow: "–", blue: "–" };
    this.live({ score, half: 2, t: info.sim_s || 0, events, ended: !!info.score }, false);
    const links = [];
    const files = info.files || [];
    if (files.includes("replay.html") || info.record) {
      links.push(el("a", { class: "btn small", href: `/logs/${info.id}/replay.html`, target: "_blank" }, "Apri il replay"));
    }
    const tel = (info.telemetry_files || files.filter((f) => f.startsWith("telemetry_")));
    for (const f of tel) {
      links.push(el("button", { class: "btn small", onclick: () => telemetryTab.open(`${info.id}/${f}`) },
        "Telemetria " + f.slice(10, -4).replace("_", " ")));
    }
    $("sb-links").replaceChildren(...links);
    $("sb-links").classList.toggle("hidden", !links.length);
    showProblems("sb-problems", info.problems);
    if (info.id) replay.open(info.id);  // the 2D replay, if the match has poses.csv
  },

  // A played match, from its id, in the Partita section.
  async review(id) {
    const info = await act(() => api("GET", "/api/match?id=" + encodeURIComponent(id)));
    if (!info) return;
    showTab("partita");
    this.show(info, info.live.events);
    $("scoreboard").scrollIntoView({ behavior: "smooth", block: "nearest" });
  },

  history(matches) {
    this.matches = matches;
    // The short list has the matches; "Mostra tutte" also the tries of the Palestra.
    const games = matches.filter((m) => !m.drill), few = games.length <= HISTORY_SHOWN + 2;
    const all = this.allMatches || (few && games.length === matches.length);
    const rows = (all ? matches : few ? games : games.slice(0, HISTORY_SHOWN)).map((m) => el("tr", { class: "click", onclick: () => this.review(m.id) },
    el("td", { class: "small" }, stampText(m.stamp)),
    el("td", null, m.yellow.sketch, el("div", { class: "muted small" }, m.yellow.robot + (m.yellow.camera ? " · " + m.yellow.camera : ""))),
    el("td", { class: "result" }, el("b", null, m.drill && m.drill.n ? `${m.drill.riuscite} su ${m.drill.n}` : m.score ? `${m.score.yellow} – ${m.score.blue}` : m.state === "running" ? "in corso" : "interrotta")),
    el("td", null, m.blue.sketch, el("div", { class: "muted small" }, m.blue.robot + (m.blue.camera ? " · " + m.blue.camera : ""))),
    el("td", { class: "small muted" }, (m.files || []).includes("replay.html") ? "replay " : "",
      (m.files || []).some((f) => f.startsWith("telemetry_")) ? "telemetria" : "")));
    if (!few || games.length < matches.length) {
      rows.push(el("tr", null, el("td", { colspan: 5, class: "more-row" }, el("button", { class: "btn small", onclick: () => {
        this.allMatches = !all;
        this.history(this.matches);
      } }, all ? "Mostra meno" : games.length < matches.length ? "Mostra anche le prove della Palestra" : `Mostra tutte (${matches.length})`))));
    }
    $("history").replaceChildren(...(rows.length ? rows : [el("tr", null, el("td", { colspan: 5, class: "empty" }, "Ancora nessuna partita: premi ", el("b", { style: "display:inline" }, "▶ Gioca"), " qui sopra"))]));
  },
};

// ---- Campo 2D (fase 19): the match seen from above, live (live.json) or replayed (poses.csv) ----

// The instant shared by the 2D replay and the Telemetria of the same match.
const timeCursor = {
  match: null, t: null, listeners: [],
  set(match, t, source) {
    this.match = match; this.t = t;
    for (const f of this.listeners) f(source);
  },
  at(match) { return match && match === this.match ? this.t : null; },
};

const PITCH_MAX_H = 560;  // px, max-height of .pitch in style.css
const BENCH = 0.3;       // m above the field (+Y, where the referee parks them): robots out of play
const TRAIL_S = 3;       // s of trail behind the ball and the robots in the replay
const HEAT_CELLS = 30;   // heat map cells along the field
const fmtClock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const PHASE_TEXT = { start: "si comincia", kickoff: "calcio d'inizio", play: "in gioco", waiting: "squadra danneggiata",
  paused: "pausa", finished: "finita" };

// Robot body seen from above: the 12-sided prism of IcaroRobot.proto.
const prism = (R) => Array.from({ length: 12 }, (_, i) => {
  const a = (15 + 30 * i) * Math.PI / 180;
  return `${(R * Math.cos(a)).toFixed(4)},${(R * Math.sin(a)).toFixed(4)}`;
}).join(" ");
const TRAIL_PARTS = 6;   // a trail fades in this many steps towards its tail

// svgId: the <svg>; emptyId: the note shown over an empty field, if there is one.
// bench: with the strip above the field where the robots out of play wait.
const makePitch = (svgId, emptyId, bench = BENCH) => ({
  geo: null,
  layers: null,

  // Draws the field once (geometry from the status: controllers/referee/rcj_rules.py); false
  // before the status is there.
  setup() {
    const g = STATUS && STATUS.field;
    if (!g) return false;
    if (this.geo === g) return true;
    this.geo = g;
    const m = 0.06, svg = $(svgId);
    // World (x, y) -> SVG (x, -y): +X to the right (blue goal), +Y up.
    svg.setAttribute("viewBox", `${-g.hx - m} ${-g.hy - bench - m} ${2 * (g.hx + m)} ${2 * g.hy + bench + 2 * m}`);
    // As wide as the field at the highest the drawing gets (max-height of .pitch): no empty bands.
    svg.parentNode.style.maxWidth = Math.round(PITCH_MAX_H * (g.hx + m) / (g.hy + bench / 2 + m)) + "px";
    const goal = (side) => {
      const x0 = side < 0 ? -g.goal_back : g.goal_mouth, w = g.goal_back - g.goal_mouth, t = 0.012;
      return [svgEl("rect", { class: "goal-frame", x: x0 - t, y: -g.goal_half_w - t, width: w + 2 * t, height: 2 * (g.goal_half_w + t) }),
        svgEl("rect", { class: "goal " + (side < 0 ? "yellow" : "blue"), x: x0, y: -g.goal_half_w, width: w, height: 2 * g.goal_half_w })];
    };
    const label = svgEl("text", { class: "bench-label", x: -g.hx + 0.03, y: -g.hy - bench + 0.075 });
    label.textContent = "FUORI GIOCO";
    const defs = svgEl("defs");
    defs.innerHTML = `
      <filter id="${svgId}-shadow" x="-50%" y="-50%" width="200%" height="200%">
        <feDropShadow dx="0.006" dy="0.012" stdDeviation="0.01" flood-color="#000" flood-opacity="0.45"/>
      </filter>
      <filter id="${svgId}-blur" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="0.022"/></filter>
      <radialGradient id="${svgId}-ball" cx="35%" cy="30%" r="75%">
        <stop offset="0" stop-color="#ffd2a0"/><stop offset="0.45" stop-color="#ff8a1f"/><stop offset="1" stop-color="#c85400"/>
      </radialGradient>
      <radialGradient id="${svgId}-glow"><stop offset="0" stop-color="#ff8a1f" stop-opacity="0.7"/><stop offset="1" stop-color="#ff8a1f" stop-opacity="0"/></radialGradient>
      <radialGradient id="${svgId}-light" cx="50%" cy="45%" r="70%">
        <stop offset="0" stop-color="#fff" stop-opacity="0.10"/><stop offset="1" stop-color="#000" stop-opacity="0.18"/>
      </radialGradient>`;
    this.layers = { heat: svgEl("g", { filter: `url(#${svgId}-blur)` }), trails: svgEl("g", { class: "trails" }),
      robots: svgEl("g", { filter: `url(#${svgId}-shadow)` }), ball: svgEl("g") };
    svg.replaceChildren(defs,
      svgEl("rect", { class: "outside", x: -g.hx - m, y: -g.hy - bench - m, width: 2 * (g.hx + m), height: 2 * g.hy + bench + 2 * m }),
      ...(bench ? [svgEl("rect", { class: "bench", x: -g.hx, y: -g.hy - bench, width: 2 * g.hx, height: bench - 0.03, rx: 0.03 })] : []),
      svgEl("rect", { class: "carpet", x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy }),
      svgEl("image", { href: "/field.png", x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy, preserveAspectRatio: "none" }),
      ...goal(-1), ...goal(1),  // on the carpet, or it hides them
      svgEl("rect", { x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy, fill: `url(#${svgId}-light)` }),
      svgEl("rect", { class: "walls", x: -g.hx - 0.012, y: -g.hy - 0.012, width: 2 * g.hx + 0.024, height: 2 * g.hy + 0.024, rx: 0.006 }),
      ...(bench ? [label] : []), this.layers.heat, this.layers.trails, this.layers.robots, this.layers.ball);
    return true;
  },

  // The field is always there; without robots and ball a note says why.
  show(on, title, text) {
    const note = $(emptyId);
    note.classList.toggle("hidden", !!on);
    if (!on) {
      note.querySelector("b").textContent = title || "Nessuna partita in corso";
      note.querySelector("span").textContent = text
        || "Premi ▶ Gioca, oppure scegli una partita giocata per rivederla qui.";
      if (this.setup()) this.draw({});
    }
  },

  // state: {ball: [x, y], robots: [{name, team, x, y, yaw, radius, out, damaged}], trails: [{team, points}],
  // heat: [[x0, y0, w, h, share]]}
  draw(state) {
    if (!this.setup()) return;
    const g = this.geo, L = this.layers;
    L.heat.replaceChildren(...(state.heat || []).map(([x, y, w, h, v]) =>
      svgEl("rect", { class: "heat", x, y: -y - h, width: w, height: h, "fill-opacity": (0.15 + 0.75 * v).toFixed(3) })));
    // Each trail in parts, more transparent towards its tail.
    const trails = [];
    for (const tr of (state.trails || []).filter((tr) => tr.points.length > 1)) {
      const n = tr.points.length, parts = Math.min(TRAIL_PARTS, n - 1);
      for (let k = 0; k < parts; k++) {
        const a = Math.floor(k * (n - 1) / parts), b = Math.floor((k + 1) * (n - 1) / parts);
        trails.push(svgEl("polyline", { class: "trail " + tr.team, "stroke-opacity": (0.12 + 0.7 * (k + 1) / parts).toFixed(2),
          points: tr.points.slice(a, b + 1).map(([x, y]) => `${x.toFixed(3)},${(-y).toFixed(3)}`).join(" ") }));
      }
    }
    L.trails.replaceChildren(...trails);
    const robots = (state.robots || []).filter((r) => bench || !r.out).sort((a, b) => a.name.localeCompare(b.name));
    L.robots.replaceChildren(...robots.map((r, slot) => {
      const R = r.radius || 0.1085;
      const x = r.out ? -g.hx + (slot + 0.5) * g.hx / 2 : r.x, y = r.out ? g.hy + bench / 2 : r.y;
      const body = svgEl("g", { transform: `rotate(${(-r.yaw * 180 / Math.PI).toFixed(1)})` });
      body.append(svgEl("polygon", { class: "body", points: prism(R) }),
        svgEl("circle", { class: "ring", r: (0.9 * R).toFixed(4) }),
        svgEl("path", { class: "front", d: `M ${0.9 * R} 0 L ${0.58 * R} ${-0.2 * R} L ${0.64 * R} 0 L ${0.58 * R} ${0.2 * R} Z` }));
      const label = svgEl("text", { class: "num" });
      label.textContent = r.name.slice(1);
      const title = svgEl("title");
      title.textContent = robotName(r.name) + (r.damaged ? " · danneggiato" : r.out ? " · fuori" : "");
      const grp = svgEl("g", { class: `robot ${r.team}${r.out ? " out" : ""}${r.damaged ? " damaged" : ""}`,
        transform: `translate(${x.toFixed(4)} ${(-y).toFixed(4)})` });
      grp.append(title, body, svgEl("circle", { class: "disc", r: (0.36 * R).toFixed(4) }), label);
      if (r.damaged) grp.append(svgEl("circle", { class: "halo", r: (1.3 * R).toFixed(4) }));
      return grp;
    }));
    const br = Math.max(g.ball_r, 0.025);
    L.ball.replaceChildren(...(state.ball ? [
      svgEl("circle", { cx: state.ball[0], cy: -state.ball[1], r: 3 * br, fill: `url(#${svgId}-glow)` }),
      svgEl("circle", { class: "ball", cx: state.ball[0], cy: -state.ball[1], r: br, fill: `url(#${svgId}-ball)` })] : []));
  },
});

const pitch = makePitch("pitch", "pitch-empty");

// While a match runs: live.json of its folder, four times a second.
const liveView = {
  timer: null,
  busy: false,

  start() {
    replay.close();
    pitch.show(false, "La partita sta per cominciare…", "Il campo si anima appena Webots manda le prime posizioni.");
    $("pitch-info").textContent = "";
    if (!this.timer) this.timer = setInterval(() => { if (!document.hidden) this.tick(); }, 250);
  },

  stop() {
    clearInterval(this.timer);
    this.timer = null;
  },

  async tick() {
    if (this.busy) return;
    this.busy = true;
    try {
      const res = await api("GET", "/api/match/live");
      if (res.live) {
        const v = res.live;
        pitch.show(true);
        pitch.draw(v);
        $("pitch-info").textContent = `${v.half}° tempo · mancano ${fmtClock(v.clock)} · ${PHASE_TEXT[v.phase] || v.phase}`
          + (v.banner ? " · " + v.banner : "");
      }
      if (res.running && res.stream && !$("tab-partita").classList.contains("hidden")) view3d.show("match-3d", res.stream);
      if (!res.running) { this.stop(); view3d.hide("match-3d"); }
    } catch (e) {
      this.stop();
    } finally {
      this.busy = false;
    }
  },
};

// A finished match: poses.csv with a time bar, its events, trails, heat map and the cursor
// shared with the Telemetria.
const replay = {
  data: null,
  t: 0,
  playing: false,
  heat: null,  // {key, half, cells}

  init() {
    $("rp-time").addEventListener("input", () => this.seek(Number($("rp-time").value)));
    $("rp-play").addEventListener("click", () => this.toggle());
    const seg = $("rp-speed");
    for (const b of seg.querySelectorAll("button")) {
      b.addEventListener("click", () => { for (const o of seg.querySelectorAll("button")) o.classList.toggle("on", o === b); });
    }
    $("rp-trails").addEventListener("change", () => this.render());
    $("rp-heat").addEventListener("change", () => this.render());
    $("rp-tel").addEventListener("change", () => {
      const f = $("rp-tel").value;
      $("rp-tel").value = "";
      if (f && this.data) telemetryTab.open(`${this.data.id}/${f}`);
    });
    timeCursor.listeners.push((source) => {
      if (source !== "replay" && this.data && timeCursor.match === this.data.id) this.seek(timeCursor.t, true);
    });
    document.addEventListener("keydown", (e) => this.key(e));
  },

  // Keys of the replay, on the Partita tab and not while typing in a field.
  key(e) {
    if (!this.data || $("tab-partita").classList.contains("hidden") || e.ctrlKey || e.metaKey || e.altKey) return;
    const tag = (e.target && e.target.tagName) || "";
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(tag) && e.target.type !== "range") return;
    if (/^(BUTTON|A|SUMMARY)$/.test(tag) || (e.target && e.target.isContentEditable)) return;  // Space presses them
    if ((e.key === "Home" || e.key === "End") && !(e.target && e.target.closest && e.target.closest("#replay"))) return;
    const ts = this.data.t, i = this.index(this.t);
    const step = e.shiftKey ? 10 : 1;
    let done = true;
    if (e.key === " ") this.toggle();
    else if (e.key === "ArrowRight") this.seek(this.t + step);
    else if (e.key === "ArrowLeft") this.seek(this.t - step);
    else if (e.key === ".") { this.pause(); this.seek(ts[Math.min(ts.length - 1, i + 1)]); }
    else if (e.key === ",") { this.pause(); this.seek(ts[Math.max(0, i - 1)]); }
    else if (e.key === "Home") this.seek(ts[0]);
    else if (e.key === "End") this.seek(ts[ts.length - 1]);
    else if (e.key === "g" || e.key === "G") {
      const next = this.data.events.find((ev) => ev.event === "goal" && ev.t - 2 > this.t + 0.05);
      const goal = next || this.data.events.find((ev) => ev.event === "goal");
      if (goal) this.seek(Math.max(ts[0], goal.t - 2)); else toast("In questa partita non ci sono gol");
    } else done = false;
    if (done) e.preventDefault();
  },

  async open(id) {
    let data;
    try { data = await api("GET", "/api/match/poses?id=" + encodeURIComponent(id)); } catch (e) { data = null; }
    this.close();
    if (!data || data.t.length < 2) {
      pitch.show(false, "Replay 2D non disponibile", "Questa partita non ha le posizioni (poses.csv): le partite nuove le salvano sempre.");
      return;
    }
    this.data = data;
    this.heat = null;
    const t0 = data.t[0], t1 = data.t[data.t.length - 1];
    Object.assign($("rp-time"), { min: t0, max: t1 });
    $("rp-marks").replaceChildren(...data.events.map((e) => el("i", {
      class: e.event === "goal" ? "goal" : e.event === "half_time" ? "half" : null,
      style: `left:${(100 * (e.t - t0) / (t1 - t0)).toFixed(2)}%`, title: `${num(e.t, 1)} s · ${eventText(e)}`,
      onclick: () => this.seek(Math.max(t0, e.t - 2)),
    })));
    $("rp-tel").replaceChildren(el("option", { value: "" }, "Telemetria a questo istante…"),
      ...data.telemetry.map((f) => el("option", { value: f }, f.slice(10, -4).replace("_", " "))));
    $("rp-tel").classList.toggle("hidden", !data.telemetry.length);
    $("replay").classList.remove("hidden");
    pitch.show(true);
    const first = data.phase.indexOf("play");
    this.seek(timeCursor.at(id) ?? data.t[Math.max(0, first)]);
  },

  close() {
    this.pause();
    this.data = null;
    $("replay").classList.add("hidden");
  },

  // Index of the last row at or before t.
  index(t) {
    const ts = this.data.t;
    let lo = 0, hi = ts.length - 1;
    if (t <= ts[0]) return 0;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (ts[mid] <= t) lo = mid; else hi = mid; }
    return ts[hi] <= t ? hi : lo;
  },

  seek(t, fromCursor) {
    if (!this.data) return;
    const ts = this.data.t;
    this.t = Math.min(Math.max(t, ts[0]), ts[ts.length - 1]);
    $("rp-time").value = this.t;
    this.render();
    if (!fromCursor) timeCursor.set(this.data.id, this.t, "replay");
  },

  toggle() { if (this.playing) this.pause(); else this.play(); },

  play() {
    if (!this.data) return;
    const ts = this.data.t;
    if (this.t >= ts[ts.length - 1]) this.t = ts[0];
    this.playing = true;
    $("rp-play").textContent = "❚❚ Ferma";
    let last = performance.now();
    const frame = (now) => {
      if (!this.playing || !this.data) return;
      const speed = Number($("rp-speed").querySelector("button.on").dataset.v);
      this.seek(this.t + (now - last) / 1000 * speed);
      last = now;
      if (this.t >= ts[ts.length - 1]) this.pause();
      else requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  },

  pause() {
    this.playing = false;
    $("rp-play").textContent = "▶ Avvia";
  },

  // Cells of the heat map of `key` (ball or a robot) in a half, positions in play only.
  heatCells(key, half) {
    const d = this.data, g = pitch.geo;
    const nx = HEAT_CELLS, ny = Math.round(HEAT_CELLS * g.hy / g.hx), w = 2 * g.hx / nx, h = 2 * g.hy / ny;
    const counts = new Array(nx * ny).fill(0);
    const xs = key === "ball" ? d.ball[0] : d.robots[key].x, ys = key === "ball" ? d.ball[1] : d.robots[key].y;
    for (let i = 0; i < d.t.length; i++) {
      if (d.half[i] !== half || d.phase[i] !== "play" || (key !== "ball" && d.robots[key].out[i])) continue;
      const cx = Math.floor((xs[i] + g.hx) / w), cy = Math.floor((ys[i] + g.hy) / h);
      if (cx >= 0 && cx < nx && cy >= 0 && cy < ny) counts[cy * nx + cx]++;
    }
    const max = Math.max(1, ...counts);
    const cells = [];
    counts.forEach((c, k) => { if (c) cells.push([-g.hx + (k % nx) * w, -g.hy + Math.floor(k / nx) * h, w, h, c / max]); });
    return cells;
  },

  render() {
    const d = this.data;
    if (!d || !pitch.setup()) return;
    const i = this.index(this.t), half = d.half[i];
    const names = Object.keys(d.robots);
    const state = {
      ball: [d.ball[0][i], d.ball[1][i]],
      robots: names.map((n) => ({ name: n, team: n[0] === "Y" ? "yellow" : "blue", x: d.robots[n].x[i], y: d.robots[n].y[i],
        yaw: d.robots[n].yaw[i], out: !!d.robots[n].out[i] })),
    };
    if ($("rp-trails").checked) {
      // The last TRAIL_S seconds of the same phase: a kick-off moves ball and robots at once.
      const first = this.index(this.t - TRAIL_S);
      let from = i;
      while (from > first && d.phase[from - 1] === d.phase[i] && d.half[from - 1] === half) from--;
      const points = (xs, ys, skip) => {
        const p = [];
        for (let k = from; k <= i; k++) if (!(skip && skip[k])) p.push([xs[k], ys[k]]);
        return p;
      };
      state.trails = [{ team: "ball", points: points(d.ball[0], d.ball[1]) },
        ...names.map((n) => ({ team: n[0] === "Y" ? "yellow" : "blue", points: points(d.robots[n].x, d.robots[n].y, d.robots[n].out) }))];
    }
    const key = $("rp-heat").value;
    if (key && (key === "ball" || d.robots[key])) {
      if (!this.heat || this.heat.key !== key || this.heat.half !== half) this.heat = { key, half, cells: this.heatCells(key, half) };
      state.heat = this.heat.cells;
    }
    pitch.draw(state);
    let score = { yellow: 0, blue: 0 }, near = null;
    for (const e of d.events) {
      if (e.t > this.t) break;
      if (e.score) score = e.score;
      if (this.t - e.t < 3) near = e;
    }
    const ts = d.t;
    $("rp-clock").textContent = `${fmtClock(this.t - ts[0])} / ${fmtClock(ts[ts.length - 1] - ts[0])}`;
    $("pitch-info").textContent = `${half}° tempo · ${num(this.t, 1)} s · gialli ${score.yellow} – ${score.blue} blu · `
      + (PHASE_TEXT[d.phase[i]] || d.phase[i]) + (near ? " · " + eventText(near) : "");
  },
};

// ---- Serie (fase 17): many fast matches, version A (yellow card) against B (blue card) ----------

const VERDICT_CLASS = { a: "a", b: "b", pari: "pari", more: "more" };
const pct = (v) => (v === null || v === undefined ? "—" : num(100 * v, 0) + "%");

// ---- Referee settings (Partita: "Regole dell'arbitro") ----------------------------------------
// The form comes from the status (rcj_rules.describe_settings()): a preset to start from, then
// the settings changed by hand, kept in the browser. half_length is the "Durata di un tempo" above.
const refereeRules = {
  info: null,
  state: null,   // {preset, settings: {key: value}} (only the changed ones)
  inputs: {},    // key -> {row, input, spec}

  init() {
    this.state = store.get("referee-rules", { preset: "ufficiale", settings: {} });
    $("rules-reset").addEventListener("click", () => { this.state.settings = {}; this.save(); this.fill(); });
    $("rules-export").addEventListener("click", () => this.export());
    $("rules-import").addEventListener("change", (ev) => this.import(ev.target));
  },

  render(st) {
    if (!st.referee || this.info) return;
    this.info = st.referee;
    if (!this.info.presets[this.state.preset]) this.state = { preset: "ufficiale", settings: {} };
    const seg = $("rules-preset");
    seg.replaceChildren(...Object.entries(this.info.presets).map(([key, p]) =>
      el("button", { "data-v": key, title: p.help, onclick: () => { this.state = { preset: key, settings: {} }; this.save(); this.fill(); } }, p.label)));
    const groups = new Map();
    for (const spec of this.info.settings) {
      if (spec.key === "half_length") continue;
      if (!groups.has(spec.group)) groups.set(spec.group, []);
      groups.get(spec.group).push(spec);
    }
    this.inputs = {};
    $("rules-groups").replaceChildren(...[...groups].map(([name, specs]) =>
      el("div", { class: "rules-group" }, el("h4", null, name), ...specs.map((spec) => this.item(spec)))));
    this.fill();
  },

  item(spec) {
    let input;
    if (spec.kind === "bool") input = el("input", { type: "checkbox" });
    else if (spec.kind === "choice") input = el("select", null, ...spec.choices.map(([c, text]) => el("option", { value: c }, text)));
    else input = el("input", { type: "number", min: spec.min, max: spec.max, step: spec.kind === "int" ? 1 : "any" });
    input.addEventListener("change", () => this.changed(spec, input));
    const row = el("label", { class: "rules-item", title: spec.help || null },
      spec.kind === "bool" ? input : null, el("span", { class: "name" }, spec.label),
      spec.kind === "bool" ? null : input, spec.kind === "bool" ? null : el("span", { class: "unit" }, spec.unit || ""));
    this.inputs[spec.key] = { row, input, spec };
    return row;
  },

  base() { return { ...this.info.defaults, ...this.info.presets[this.state.preset].settings }; },
  current() { return { ...this.base(), ...this.state.settings }; },

  changed(spec, input) {
    let v;
    if (spec.kind === "bool") v = input.checked;
    else if (spec.kind === "choice") v = input.value;
    else {
      v = Number(input.value);
      if (input.value === "" || !Number.isFinite(v) || v < spec.min || v > spec.max || (spec.kind === "int" && !Number.isInteger(v))) {
        toast(`${spec.label}: un numero tra ${spec.min} e ${spec.max}${spec.kind === "int" ? " (intero)" : ""}`, "bad");
        this.fill();
        return;
      }
    }
    if (v === this.base()[spec.key]) delete this.state.settings[spec.key];
    else this.state.settings[spec.key] = v;
    this.save();
    this.fill();
  },

  // Inputs from the state: changed values highlighted, settings of a rule that is off greyed.
  fill() {
    if (!this.info) return;
    const cur = this.current();
    for (const b of $("rules-preset").querySelectorAll("button")) b.classList.toggle("on", b.dataset.v === this.state.preset);
    for (const { row, input, spec } of Object.values(this.inputs)) {
      const v = cur[spec.key];
      if (spec.kind === "bool") input.checked = v; else input.value = v;
      row.classList.toggle("changed", v !== this.info.defaults[spec.key]);
      const off = spec.requires && !cur[spec.requires];
      row.classList.toggle("off", !!off);
      input.disabled = !!off;
    }
    $("rules-badge").textContent = "· " + this.text();
    $("rules-help").textContent = this.info.presets[this.state.preset].help;
    matchTab.summary();
  },

  // "Allenamento · 2 modifiche", for the badge and the summary next to Gioca.
  text() {
    if (!this.info || !this.state) return "Regolamento 2027";
    const n = Object.keys(this.state.settings).length;
    return this.info.presets[this.state.preset].label + (n ? ` · ${n} ${n === 1 ? "modifica" : "modifiche"}` : "");
  },

  save() { store.set("referee-rules", this.state); },

  // What a match or series sends (null: the official rules).
  value() {
    if (!this.state || (this.state.preset === "ufficiale" && !Object.keys(this.state.settings).length)) return null;
    return { preset: this.state.preset, ...this.state.settings };
  },

  export() {
    const data = JSON.stringify(this.value() || { preset: "ufficiale" }, null, 1);
    const a = el("a", { href: URL.createObjectURL(new Blob([data], { type: "application/json" })), download: "regole_arbitro.json" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },

  async import(input) {
    const file = input.files[0];
    input.value = "";
    if (!file || !this.info) return;
    try {
      const data = JSON.parse(await file.text());
      const { preset = "ufficiale", ...settings } = data;
      if (!this.info.presets[preset]) throw new Error("punto di partenza sconosciuto: " + preset);
      for (const [k, v] of Object.entries(settings)) {
        const spec = this.info.settings.find((s) => s.key === k);
        if (!spec) throw new Error("impostazione sconosciuta: " + k);
        const ok = spec.kind === "bool" ? typeof v === "boolean" : spec.kind === "choice" ? spec.choices.some(([c]) => c === v)
          : typeof v === "number" && v >= spec.min && v <= spec.max;
        if (!ok) throw new Error("valore non valido per " + spec.label);
      }
      delete settings.half_length;  // the "Durata di un tempo" above decides
      this.state = { preset, settings };
      this.save();
      this.fill();
      toast("Regole caricate da " + file.name);
    } catch (e) {
      toast("File di regole non valido: " + e.message, "bad");
    }
  },
};

const seriesTab = {
  init() {
    $("series-play").dataset.act = "1";
    $("series-play").addEventListener("click", () => this.play());
  },

  async play() {
    const body = matchTab.teamBody();
    if (body.yellow === FROM_FIELD || body.blue === FROM_FIELD) {
      toast("Una serie gioca più partite insieme: scegli uno sketch, non i programmi caricati", "bad");
      return;
    }
    Object.assign(body, { matches: Number(matchTab.seg("series-n")), parallel: Number(matchTab.seg("series-parallel")),
      half: Number(matchTab.seg("series-half")), rules: refereeRules.value() });
    const snap = await act(() => api("POST", "/api/series", body));
    if (snap) follow(snap);
  },

  started() {
    $("series-view").classList.remove("hidden");
    $("series-title").textContent = "Serie in preparazione…";
    for (const id of ["series-progress", "series-verdict"]) $(id).textContent = "";
    for (const id of ["series-numbers", "series-chart", "series-rows"]) $(id).replaceChildren();
    $("series-verdict").className = "verdict";
    $("series-bar").style.width = "0%";
  },

  // A series (series.json): summary, chart and one row per match.
  show(s, running) {
    $("series-view").classList.remove("hidden");
    $("series-title").textContent = `A ${s.a} contro B ${s.b}`;
    const played = s.matches.length;
    $("series-bar").style.width = (100 * Math.min(1, played / Math.max(1, s.planned))).toFixed(1) + "%";
    $("series-bar").parentNode.classList.toggle("running", !!running);
    const left = running && s.eta_s != null ? Math.round(s.eta_s / 60) : null;
    $("series-progress").textContent = `${played} di ${s.planned} partite da 2 × ${num(s.half, 0)} s`
      + (running ? " · in corso" : s.state === "stopped" ? " · fermata" : "")
      + (left === null ? "" : left <= 1 ? " · circa 1 min alla fine" : ` · circa ${left} min alla fine`);
    const sum = s.summary;
    $("series-verdict").textContent = sum ? sum.verdict_text : "";
    $("series-verdict").className = "verdict " + (sum ? VERDICT_CLASS[sum.verdict] || "" : "");
    $("series-numbers").replaceChildren(...(sum ? [
      el("li", null, "Vinte ", el("b", null, sum.wins), " · pari ", el("b", null, sum.draws), " · perse ", el("b", null, sum.losses)),
      el("li", null, "Gol ", el("b", null, `${sum.goals_for} – ${sum.goals_against}`)),
      el("li", { title: "Media della differenza reti A − B per partita, con l'intervallo al 95%" },
        "Differenza reti ", el("b", null, num(sum.goal_diff, 2)), ` (da ${num(sum.goal_diff_low, 2)} a ${num(sum.goal_diff_high, 2)})`),
      el("li", { title: "Partite decise vinte da A, con l'intervallo di Wilson al 95%" },
        "Decise vinte da A ", el("b", null, pct(sum.win_share)), ` (da ${pct(sum.win_share_low)} a ${pct(sum.win_share_high)})`),
      el("li", null, "Falli A ", el("b", null, sum.fouls_a), " · B ", el("b", null, sum.fouls_b)),
      el("li", null, "Possesso di A ", el("b", null, pct(sum.possession_a))),
    ] : []));
    $("series-chart").replaceChildren(this.chart(s));
    showProblems("series-problems", s.matches.flatMap((m) => m.problems || []));
    $("series-rows").replaceChildren(...s.matches.map((m) => {
      const score = m.score || {};
      return el("tr", null, el("td", null, m.number), el("td", null, m.seed),
        el("td", null, m.a_team === "yellow" ? "gialli" : "blu"),
        el("td", null, m.score ? `${score.yellow} – ${score.blue}` : "interrotta"),
        el("td", null, m.result ? el("b", null, `${m.for} – ${m.against}`) : "—"),
        el("td", null, m.result ? `${m.fouls_a} / ${m.fouls_b}` : "—"),
        el("td", null, m.result ? pct(m.possession_a) : "—"));
    }));
  },

  // Goal difference of each match (bars), its running mean (line) and the 95% interval of the
  // mean over the whole series (band).
  chart(s) {
    const W = 1000, H = 220, m = { l: 34, r: 10, t: 12, b: 12 };
    const rows = s.matches.filter((r) => r.result);
    const diffs = rows.map((r) => r.for - r.against);
    const sum = s.summary || {};
    const top = Math.ceil(Math.max(1, ...diffs.map(Math.abs), Math.abs(sum.goal_diff_low || 0), Math.abs(sum.goal_diff_high || 0)));
    const n = Math.max(s.planned, 1), step = (W - m.l - m.r) / n;
    const Y = (v) => m.t + (H - m.t - m.b) * (top - Math.max(-top, Math.min(top, v))) / (2 * top);
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Differenza reti di ogni partita" });
    if (sum.goal_diff_low !== null && sum.goal_diff_low !== undefined) {
      svg.append(svgEl("rect", { class: "band", x: m.l, width: W - m.l - m.r, y: Y(sum.goal_diff_high),
        height: Math.max(1, Y(sum.goal_diff_low) - Y(sum.goal_diff_high)) }));
    }
    svg.append(svgEl("line", { class: "zero", x1: m.l, x2: W - m.r, y1: Y(0), y2: Y(0) }));
    for (const v of [top, 0, -top]) {
      const t = svgEl("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end" });
      t.textContent = (v > 0 ? "+" : "") + num(v, 0);
      svg.append(t);
    }
    let total = 0;
    const points = [];
    rows.forEach((r, i) => {
      const d = diffs[i], x = m.l + (r.number - 1) * step;
      total += d;
      points.push(`${x + step / 2},${Y(total / (i + 1))}`);
      svg.append(svgEl("rect", { class: d > 0 ? "win" : d < 0 ? "loss" : "draw", x: x + step * 0.15, width: step * 0.7,
        y: Math.min(Y(d), Y(0)) - (d === 0 ? 1 : 0), height: Math.max(2, Math.abs(Y(d) - Y(0))) }));
    });
    if (points.length > 1) svg.append(svgEl("polyline", { class: "mean", points: points.join(" ") }));
    return svg;
  },

  history(list) {
    const rows = list.map((s) => el("tr", { class: "click", onclick: () => act(async () => {
      this.show(await api("GET", "/api/series?id=" + encodeURIComponent(s.id)), false);
      $("series-card").scrollIntoView({ behavior: "smooth", block: "start" });
    }) },
    el("td", { class: "small" }, stampText(s.stamp)), el("td", null, s.a), el("td", null, s.b),
    el("td", null, `${s.played} di ${s.planned}`),
    el("td", null, s.summary ? `${s.summary.wins} – ${s.summary.draws} – ${s.summary.losses}` : "—"),
    el("td", null, s.summary ? s.summary.verdict_text : (s.state === "running" ? "in corso" : "—"))));
    $("series-history").replaceChildren(...(rows.length ? rows
      : [el("tr", null, el("td", { colspan: 6, class: "empty" }, "Ancora nessuna serie: scegli quante partite e premi ", el("b", { style: "display:inline" }, "▶ Gioca la serie")))]));
  },
};

// ---- Sketch --------------------------------------------------------------------------------

const STATE_BADGE = { pronto: "ok", "da compilare": "warn", errori: "bad" };

const sketchTab = {
  init() {
    $("new-create").addEventListener("click", () => this.create());
    $("new-name").addEventListener("keydown", (e) => enterOnce(e, () => this.create()));
    $("libraries-open").addEventListener("click", () => act(() => api("POST", "/api/libraries/folder", {})));
    $("import-folder").value = store.get("import-folder", "");
    $("import-create").addEventListener("click", () => this.importProject(false));
    $("import-update").addEventListener("click", () => this.importProject(true));
  },

  // Importa progetto PlatformIO: a copy of the robot's project in sketches/ (matches, series).
  async importProject(update) {
    const name = $("import-name").value.trim(), folder = $("import-folder").value.trim();
    store.set("import-folder", folder);
    const res = await act(() => api("POST", "/api/sketch/import", { name, folder, update }));
    if (!res) return;
    const cams = res.cameras && res.cameras.length ? " · script della camera: " + res.cameras.join(", ") : "";
    toast((update ? "Aggiornato " : "Importato ") + name + ": compilalo e mettilo in campo" + cams, "ok");
    await refresh();
  },

  render(st) {
    fill($("new-template"), st.templates.map((t) => ({ value: t, label: t === "base" ? "Modello base" : "Copia di " + t })));
    const row = (s) => el("div", { class: "sketch" },
      el("div", null,
        el("div", { class: "row" }, el("span", { class: "name" }, s.name), el("span", { class: "badge " + STATE_BADGE[s.state] }, s.state)),
        el("div", { class: "mono muted small sketch-path", style: "margin-top:4px", title: s.path }, this.shortPath(s.path)),
        s.libraries.length ? el("div", { class: "muted small", style: "margin-top:2px" }, "Librerie: " + s.libraries.join(", ")) : null),
      el("div", { class: "row" },
        this.boardSelect(s, st.boards),
        el("button", { class: "btn small", "data-act": "1", disabled: job.polling, onclick: () => this.build(s.name) }, "Compila"),
        // Primary only for the project's sketch: one blue button per page, not one per row.
        el("button", { class: "btn small" + (s.name === store.get("project", "") ? " strong" : ""), "data-act": "1", disabled: job.polling,
          title: "Compila lo sketch e lo mette sul robot giallo 1 del campo di prova", onclick: () => this.tryIt(s.name) }, "Prova in campo"),
        el("button", { class: "btn small", onclick: () => act(() => api("POST", "/api/sketch/folder", { name: s.name })) }, "Apri cartella")));
    // The team's sketches first; those that come with ICARO (esempio_, prova_...) in their own group.
    const shipped = (s) => /^(esempio|prova|misura)_/.test(s.name) && s.name !== $("project-select").value;
    const own = st.sketches.filter((s) => !shipped(s)), examples = st.sketches.filter(shipped);
    const group = el("details", { class: "group sketch-group", open: store.get("sketch-examples", true) },
      el("summary", null, "Esempi e prove", el("span", { class: "muted small" }, " " + examples.length)), ...examples.map(row));
    group.addEventListener("toggle", () => store.set("sketch-examples", group.open));
    $("sketch-list").replaceChildren(...own.map(row), ...(own.every((s) => /^(esempio|prova|misura)_/.test(s.name))
      ? [el("p", { class: "muted small sketch-none" }, "Non c'è ancora uno sketch vostro: creane uno qui accanto, anche come copia di un esempio.")] : []), ...(examples.length ? [group] : []));
  },

  // sketches/<name>/... of an absolute path inside the project (the whole path in the tooltip).
  shortPath(path) {
    const i = String(path || "").replace(/\\/g, "/").lastIndexOf("/sketches/");
    return i >= 0 ? String(path).replace(/\\/g, "/").slice(i + 1) : path;
  },

  // Board of the sketch (sketch.yaml): the generic core of the icaro_hal.h sketches, or a real
  // board with its pins and its CPU time (docs/TEENSY_VIRTUALE.md). A PlatformIO project has
  // it in platformio.ini (board = ...), as for the real robot: shown, not chosen here.
  boardSelect(s, boards) {
    if (s.platformio) {
      const b = boards.find((x) => x.id === s.board);
      return el("span", { class: "badge", title: "Progetto PlatformIO: la scheda è board = ... del suo platformio.ini" },
        "PlatformIO · " + (b ? b.title : s.board));
    }
    const select = el("select", {
      class: "board-select", "data-act": "1", disabled: job.polling, "aria-label": "Scheda di " + s.name,
      title: "Scheda per cui si compila lo sketch: la generica per gli sketch con icaro_hal.h, " +
        "una vera per gli sketch scritti con i pin (collegamenti nel Costruttore)",
      onchange: async () => {
        const res = await act(() => api("POST", "/api/sketch/board", { name: s.name, board: select.value }));
        if (res) toast(`${s.name}: scheda ${select.selectedOptions[0].textContent}, da ricompilare`, "ok");
        await refresh();
      },
    });
    fill(select, boards.map((b) => ({ value: b.id, label: b.title })), s.board);
    return select;
  },

  async create() {
    const name = $("new-name").value.trim();
    const res = await act(() => api("POST", "/api/sketch/new", { name, template: $("new-template").value }));
    if (!res) return;
    $("new-name").value = "";
    toast("Creato " + name + ": modificalo con il tuo editor", "ok");
    await refresh();
  },

  async build(name) {
    const snap = await act(() => api("POST", "/api/build", { sketches: [name] }));
    if (snap) follow(snap);
  },

  async tryIt(name) {
    const snap = await act(() => api("POST", "/api/sketch/try", { name, robot: $("try-robot").value }));
    if (snap) { follow(snap); toast("Webots si apre con " + name + " in campo: chiudilo per finire la prova."); }
  },

  errors(list) {
    $("build-errors").replaceChildren(...(list || []).map((e) =>
      el("li", { class: e.kind }, `${e.file}:${e.line}${e.col ? ":" + e.col : ""}  ${e.kind === "error" ? "errore" : "attenzione"}: ${e.message}`)));
  },
};

// ---- Campo di prova ------------------------------------------------------------------------

const FIELD_ROBOTS = { giallo1: "Giallo 1", giallo2: "Giallo 2", blu1: "Blu 1", blu2: "Blu 2" };
const IO_PERIOD_MS = 250;  // the HAL rewrites the live file every 0.25 s of real time (hal_webots.cpp)
const IO_STALE_S = 2;      // older than this: the program (or Webots) is not running
const PIN_MODES = { in: "INPUT", out: "OUTPUT", in_pullup: "INPUT_PULLUP", in_pulldown: "INPUT_PULLDOWN",
  out_od: "OUTPUT_OPENDRAIN", off: "spento" };

const fieldTab = {
  state: null, timer: null, serial: { robot: null, next: 0, timer: null }, io: { timer: null, reading: false, max: {} },

  init() {
    $("field-fast").checked = store.get("field-fast", false);
    const where = () => $("field-view3d").classList.toggle("hidden", $("field-fast").checked);
    $("field-fast").addEventListener("change", () => { store.set("field-fast", $("field-fast").checked); where(); });
    where();
    const seg = $("field-view3d"), saved = store.get("field-view3d", null);
    for (const b of seg.querySelectorAll("button")) {
      if (saved !== null) b.classList.toggle("on", b.dataset.v === saved);
      b.addEventListener("click", () => {
        for (const o of seg.querySelectorAll("button")) o.classList.toggle("on", o === b);
        store.set("field-view3d", b.dataset.v);
      });
    }
    view3d.init("field-3d");
    $("field-start").addEventListener("click", () => this.start());
    $("field-stop").addEventListener("click", () => act(async () => { await api("POST", "/api/campo/stop", {}); this.poll(); }));
    $("field-ball").addEventListener("click", () => this.place({ cosa: "palla", pos: [0, 0] }));
    $("field-all").addEventListener("click", () => this.place({ cosa: "tutto" }));
    $("field-model").addEventListener("change", () => store.set("field-model", $("field-model").value));
    const robots = Object.entries(FIELD_ROBOTS).map(([value, label]) => ({ value, label }));
    fill($("serial-robot"), robots, store.get("serial-robot", "giallo1"));
    fill($("pio-robot"), robots, store.get("pio-robot", "giallo1"));
    fill($("io-robot"), robots, store.get("io-robot", "giallo1"));
    $("io-robot").addEventListener("change", () => {
      store.set("io-robot", $("io-robot").value);
      this.io.max = {};
      this.readIo();
    });
    this.renderIo(null);
    $("pio-folder").value = store.get("pio-folder", "");
    $("serial-robot").addEventListener("change", () => { store.set("serial-robot", $("serial-robot").value); this.serialRobot(); });
    $("pio-robot").addEventListener("change", () => store.set("pio-robot", $("pio-robot").value));
    $("serial-open").addEventListener("change", () => this.monitor($("serial-open").checked));
    $("serial-clear").addEventListener("click", () => $("serial-text").replaceChildren());
    $("serial-send").addEventListener("click", () => this.send());
    $("serial-input").addEventListener("keydown", (e) => { if (e.key === "Enter") this.send(); });
    $("pio-link").addEventListener("click", () => this.linkPlatformio());
    $("ard-sketchbook").value = store.get("ard-sketchbook", "");
    $("ard-sketchbook").addEventListener("change", () => {
      store.set("ard-sketchbook", $("ard-sketchbook").value.trim());
      this.arduinoState();
    });
    $("ard-install").addEventListener("click", () => this.installArduino());
  },

  show() {
    this.poll();
    if (!this.timer) this.timer = setInterval(() => { if (!document.hidden) this.poll(); }, 1000);
    this.serialRobot();
    if (!this.io.timer) this.io.timer = setInterval(() => { if (!document.hidden) this.readIo(); }, IO_PERIOD_MS);
    this.arduinoState();
  },

  hide() {
    view3d.hide("field-3d");
    clearInterval(this.timer);
    this.timer = null;
    clearInterval(this.io.timer);
    this.io.timer = null;
    clearInterval(this.serial.timer);
    this.serial.timer = null;
  },

  async poll() {
    const st = await api("GET", "/api/campo").catch(() => null);
    if (st) this.render(st);
  },

  render(st) {
    this.state = st;
    const badge = $("field-badge");
    badge.textContent = st.pronto ? "acceso" : st.acceso ? "si accende…" : "spento";
    badge.className = "badge " + (st.pronto ? "ok" : st.acceso ? "warn" : "");
    $("field-time").textContent = st.acceso && st.t !== null && st.t !== undefined ? `simulazione ${num(st.t, 1)} s`
      : st.partita ? "i robot sono in partita con i programmi caricati: Serial qui sotto" : (!st.acceso && st.fine ? st.fine : "");
    $("field-stop").disabled = !st.acceso;
    if (st.acceso && st.stream) view3d.show("field-3d", st.stream);
    else view3d.hide("field-3d");
    $("field-ball").disabled = $("field-all").disabled = !st.pronto;
    $("field-start").disabled = !!st.acceso;
    this.renderModel(st);
    const robots = st.robot.length ? st.robot : Object.keys(FIELD_ROBOTS).map((robot) => ({ robot, porta: st.porte[robot] }));
    // Rebuilt only when something but the poses changed: the page polls every second, and a
    // rebuild would close an open sketch list and lose the keyboard focus.
    const sig = JSON.stringify([robots.map((r) => Object.assign({}, r, { posa: null })), st.pronto, st.acceso,
      st.caricati, job.polling, STATUS ? STATUS.sketches.map((x) => x.name) : []]);
    if (sig === this.cardsSig) {
      for (const r of robots) {
        const line = $("field-robots").querySelector(`[data-pose="${r.robot}"]`);
        if (line) line.textContent = this.poseText(r);
      }
      return;
    }
    this.cardsSig = sig;
    $("field-robots").replaceChildren(...robots.map((r) => this.robotCard(r, st)));
  },

  // The robot of the project, chosen for the next time the field is turned on.
  useModel(name) {
    store.set("field-model", name);
    this.modelSig = null;
    if (this.state) this.renderModel(this.state);
  },

  // The robot of the field: free to choose while it is off, what is on while it is on.
  renderModel(st) {
    const select = $("field-model"), names = ["standard", ...(STATUS ? STATUS.robots : [])];
    const sig = names.join() + st.acceso + st.modello;
    select.disabled = !!st.acceso;
    if (sig === this.modelSig) return;
    this.modelSig = sig;
    fill(select, names.map((n) => ({ value: n, label: n })), st.acceso ? st.modello : store.get("field-model", st.modello));
  },

  poseText(r) {
    const pose = r.posa ? `x ${num(r.posa[0], 2)} m · y ${num(r.posa[1], 2)} m · ${num(r.posa[2], 0)}°` : "";
    return pose + (r.monitor ? (pose ? " · " : "") + "monitor collegato" : "");
  },

  // The USB ports answer while the field is on or a match plays with the programs loaded.
  usable() { return !!this.state && (this.state.acceso || !!this.state.partita); },

  robotCard(r, st) {
    const team = r.robot.startsWith("giallo") ? "yellow" : "blue";
    const sketches = (STATUS ? STATUS.sketches : []).map((s) => ({ value: s.name, label: s.name }));
    const select = el("select", { "aria-label": "Sketch per " + FIELD_ROBOTS[r.robot] });
    fill(select, sketches, store.get("field-sketch-" + r.robot, store.get("project", (sketches[0] || {}).value)));
    select.addEventListener("change", () => store.set("field-sketch-" + r.robot, select.value));
    const on = !!st.pronto, off = !st.acceso && !st.partita;
    const kept = (st.caricati || {})[r.robot];
    const program = !st.acceso ? (kept ? "caricato: " + kept : "nessun programma") : !r.collegato ? "aspetta Webots"
      : r.programma === "teensy_vuoto" ? "nessun programma" : r.programma;
    const end = r.fine;
    return el("div", { class: "card team " + team },
      el("div", { class: "row" },
        el("h3", { style: "margin:0" }, el("i", { class: "swatch " + team }), " ", FIELD_ROBOTS[r.robot]),
        el("span", { class: "badge " + (r.acceso && r.programma !== "teensy_vuoto" ? "ok" : "") }, program),
        el("span", { class: "spacer" }),
        el("span", { class: "mono small muted", title: "Porta USB per il Serial Monitor (PlatformIO: monitor_port = socket://localhost:" + r.porta + ")" },
          "USB " + r.porta)),
      el("div", { class: "muted small", style: "margin-top:6px", "data-pose": r.robot }, this.poseText(r)),
      end ? el("ul", { class: "errors" },
        el("li", null, `${end.programma === "teensy_vuoto" ? "Il Teensy vuoto" : end.programma} si è fermato` +
          (end.uscita !== null && end.uscita !== undefined ? ` (codice ${end.uscita})` : "") +
          (end.dopo !== undefined ? ` dopo ${num(end.dopo, 1)} s` : "") + (end.errori.length ? ":" : "")),
        ...end.errori.map((e) => el("li", { class: "warning" }, e))) : null,
      el("div", { class: "row", style: "margin-top:10px" },
        select,
        el("button", { class: "btn small strong", "data-act": "1", "data-off": on || off ? "0" : "1", disabled: !(on || off) || job.polling,
          title: off ? "Accende il campo di prova, compila lo sketch e lo carica sul robot"
            : "Compila lo sketch e lo carica sul robot, che riparte da setup()",
          onclick: () => this.load(r.robot, select.value) }, off ? "Accendi e carica" : "Carica"),
        el("button", { class: "btn small", disabled: !on, title: "Apre il Serial di questo robot qui sotto", onclick: () => {
          $("serial-robot").value = r.robot;
          store.set("serial-robot", r.robot);
          this.serialRobot(true);
        } }, "Serial"),
        // The less frequent actions in a menu: two buttons per card instead of five.
        el("details", { class: "menu" },
          el("summary", { class: "btn small" + (on ? "" : " is-off"), title: "Altre azioni", "aria-label": "Altre azioni per " + FIELD_ROBOTS[r.robot] }, "⋯"),
          el("div", { class: "menu-list", role: "menu" },
            el("button", { role: "menuitem", disabled: !on, title: "Il tasto reset: il programma riparte da setup()",
              onclick: (e) => { e.target.closest("details").open = false; this.call("/api/campo/riavvia", { robot: r.robot }, FIELD_ROBOTS[r.robot] + " riparte"); } }, "Riavvia (reset)"),
            el("button", { role: "menuitem", disabled: !on, title: "Toglie il programma: il robot si ferma",
              onclick: (e) => { e.target.closest("details").open = false; this.call("/api/campo/svuota", { robot: r.robot }, FIELD_ROBOTS[r.robot] + " senza programma"); } }, "Togli il programma"),
            el("button", { role: "menuitem", disabled: !on, title: "Il robot dove è partito, fermo",
              onclick: (e) => { e.target.closest("details").open = false; this.place({ cosa: "robot", robot: r.robot }); } }, "Rimetti a posto")))));
  },

  // How the page turns the field on.
  choices() {
    return { fast: $("field-fast").checked, modello: $("field-model").value || "standard",
      view3d: $("field-view3d").querySelector("button.on").dataset.v };
  },

  async start() {
    const snap = await act(() => api("POST", "/api/campo/start", this.choices()));
    if (snap) { follow(snap); toast("Webots si apre con il campo di prova"); }
  },

  async load(robot, sketch) {
    if (!sketch) return toast("Nessuno sketch: creane uno nella sezione Codice", "bad");
    const snap = await act(() => api("POST", "/api/campo/carica", { robot, sketch, accendi: this.choices() }));
    if (snap) follow(snap);
  },

  async call(path, body, done) {
    const res = await act(() => api("POST", path, body));
    if (res) { toast(done, "ok"); this.poll(); }
  },

  place(body) { return this.call("/api/campo/posto", body, "Fatto"); },

  // The Serial view of one robot: the page reads what its program writes; "Porta aperta"
  // makes it a Serial Monitor (while (!Serial) goes on).
  async serialRobot(open) {
    const robot = $("serial-robot").value;
    if (this.serial.robot !== robot) {
      if (this.serial.robot && $("serial-open").checked) await this.monitor(false, this.serial.robot);
      this.serial.robot = robot;
      this.serial.next = 0;
      $("serial-text").replaceChildren();
      if (open) $("serial-open").checked = true;
      if ($("serial-open").checked) await this.monitor(true);
    } else if (open && !$("serial-open").checked) {
      $("serial-open").checked = true;
      await this.monitor(true);
    }
    if (!this.serial.timer) this.serial.timer = setInterval(() => { if (!document.hidden) this.readSerial(); }, 300);
  },

  async monitor(open, robot) {
    if (!this.usable()) { if (open) { $("serial-open").checked = false; toast("Accendi prima il campo di prova", "bad"); } return; }
    await act(() => api("POST", "/api/campo/monitor", { robot: robot || $("serial-robot").value, open }));
  },

  async readSerial() {
    if (!this.usable() || this.serial.reading) return;
    this.serial.reading = true;
    try {
      const robot = this.serial.robot;
      const res = await api("GET", `/api/campo/serial?robot=${robot}&since=${this.serial.next}`).catch(() => null);
      if (!res || robot !== this.serial.robot) return;
      this.serial.next = res.next;
      if (res.text) {
        const pre = $("serial-text");
        const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
        pre.append(res.text);
        if (pre.textContent.length > 60000) pre.textContent = pre.textContent.slice(-40000);
        if (atEnd) pre.scrollTop = pre.scrollHeight;
      }
    } finally {
      this.serial.reading = false;
    }
  },

  async send() {
    const text = $("serial-input").value + ($("serial-newline").checked ? "\n" : "");
    if (!text) return;
    const res = await act(() => api("POST", "/api/campo/serial", { robot: $("serial-robot").value, text }));
    if (res) $("serial-input").value = "";
  },

  // Sensors, actuators and pins of one robot, as its program last wrote them (GET /api/campo/live).
  async readIo() {
    if (this.io.reading) return;
    if (!this.state || !this.state.acceso) return this.renderIo(null);
    this.io.reading = true;
    try {
      const robot = $("io-robot").value;
      const res = await api("GET", `/api/campo/live?robot=${robot}`).catch(() => null);
      if (res && res.robot === $("io-robot").value) this.renderIo(res);
    } finally {
      this.io.reading = false;
    }
  },

  renderIo(res) {
    const live = res && res.live;
    $("io-age").textContent = !live ? "" : res.age > IO_STALE_S ? `fermo da ${num(res.age, 0)} s`
      : `simulazione ${num(live.t, 1)} s`;
    this.panel.render($("io-robot").value, live && res.age <= IO_STALE_S ? live.panel : null);
    if (!live) {
      $("io-body").replaceChildren(el("p", { class: "muted small", style: "margin:8px 0 0" }, !res || !res.acceso
        ? "Accendi il campo di prova: qui compare quello che il programma del robot legge e comanda, 4 volte al secondo."
        : "Il robot non ha ancora scritto niente: aspetta che il suo programma parta."));
      return;
    }
    const tile = (label, value, cls) => el("div", { class: "m " + (cls || "") }, el("b", null, value), label);
    const buzzer = live.buzzer > 1 ? `${num(live.buzzer, 0)} Hz` : live.buzzer ? "acceso" : "spento";
    const tiles = el("div", { class: "rules" },
      tile("arbitro", live.playing ? "gioca" : "fermo", live.playing ? "" : "bad"),
      tile("batteria", `${num(live.battery, 2)} V`),
      ...(isFinite(live.battery_current) ? [tile("corrente", `${num(live.battery_current, 1)} A`),
        tile("consumati", `${num(live.battery_used_mah, 0)} mAh`)] : []),
      tile("bussola", `${num(live.heading, 1)}°`),
      tile("giroscopio", `${num(live.gyro, 0)} °/s`),
      tile("palla in bocca", live.mouth ? "sì" : "no", live.mouth ? "ok" : ""),
      tile("kicker", live.kicker_ready ? "pronto" : "in carica"),
      tile("dribbler", `${num(live.dribbler.duty * 100, 0)} %`),
      tile("buzzer", buzzer),
      ...live.leds.map((on, i) => tile("LED " + i, on ? "acceso" : "spento", on ? "ok" : "")));
    const motors = el("table", { class: "compact", style: "margin-top:12px" },
      el("tr", null, el("th", null, "Motore"), el("th", null, "Comando"), el("th", null, "Ruota"), el("th", null, "Corrente"), el("th", null, "Encoder")),
      ...live.motors.map((m, i) => el("tr", null, el("td", null, i), el("td", null, `${num(m.duty * 100, 0)} %`),
        el("td", null, `${num(m.speed, 1)} rad/s`), el("td", null, isFinite(m.current) ? `${num(m.current, 1)} A` : "—"), el("td", { class: "mono" }, isFinite(m.encoder) ? String(Math.round(m.encoder)) : "—"))));
    const left = el("div", null, tiles, motors,
      this.ioBars("ir", "Sensori IR (larghezza dell'impulso, µs)", live.ir, "µs"),
      this.ioBars("line", "Sensori di linea (lettura)", live.line, ""),
      this.ioBars("us", "Ultrasuoni (cm)", live.us, "cm"));
    $("io-body").replaceChildren(el("div", { class: "io-grid" }, left, this.ioPins(live.pins)));
  },

  // Switches, buttons, potentiometers, display and LED strips of the wiring: moved and seen here
  // as on the robot's desk. Built again only when the devices change, not at every reading:
  // a slider being dragged must stay under the finger.
  panel: {
    sig: null, parts: [], held: null,

    render(robot, panel) {
      const box = $("io-panel");
      const some = panel && (panel.controls.length || panel.displays.length || panel.strips.length || panel.i2c.length);
      box.classList.toggle("hidden", !some);
      if (!some) { this.sig = null; return; }
      const sig = JSON.stringify([robot, panel.controls.map((c) => [c.kind, c.n, c.pin]),
        panel.displays.map((d) => [d.address, d.height]), panel.strips.map((s) => [s.n, s.colors.length]),
        panel.i2c.map((d) => [d.name, d.address, d.sda])]);
      if (sig !== this.sig) {
        this.sig = sig;
        this.parts = [];
        this.held = null;
        const group = (title, items, wide) => items.length ? el("div", { class: "io-dev" + (wide ? " wide" : "") }, el("div", { class: "muted small" }, title), items) : null;
        box.replaceChildren(...[
          group("Comandi", panel.controls.length ? [el("div", { class: "io-controls" }, panel.controls.map((c, i) => this.control(robot, c, i)))] : []),
          group("Display", panel.displays.map((d, i) => this.display(d, i))),
          group("Strisce LED", panel.strips.map((s, i) => this.strip(s, i))),
          group("Bus I2C", panel.i2c.length ? [this.bus(panel)] : [], true)].filter(Boolean));
      }
      for (const update of this.parts) update(panel);
    },

    async move(robot, c, value) {
      await act(() => api("POST", "/api/campo/comando", { robot, kind: c.kind, n: c.n, value }));
    },

    control(robot, c, i) {
      const where = el("span", { class: "muted small mono" }, "pin " + c.pin);
      if (c.kind === "pot") {
        const out = el("output", { class: "mono small" });
        const range = el("input", { type: "range", min: 0, max: 100, step: 1, "aria-label": "Potenziometro " + c.n });
        const show = () => { out.textContent = range.value + " %"; };
        // One request at a time while dragging, the last position always sent.
        let sending = false, next = null;
        const send = async () => {
          next = range.value / 100;
          if (sending) return;
          sending = true;
          while (next !== null) { const v = next; next = null; await this.move(robot, c, v); }
          sending = false;
        };
        let until = 0;
        range.addEventListener("input", () => { until = Date.now() + 1500; show(); send(); });
        this.parts.push((p) => { if (Date.now() > until && !sending) { range.value = Math.round(100 * p.controls[i].value); show(); } });
        return el("label", { class: "io-control" }, el("span", null, "Potenziometro " + c.n + " ", where), range, out);
      }
      if (c.kind === "switch") {
        const box = el("input", { type: "checkbox", role: "switch", "aria-label": "Interruttore " + c.n });
        let until = 0;
        box.addEventListener("change", () => { until = Date.now() + 1500; this.move(robot, c, box.checked ? 1 : 0); });
        this.parts.push((p) => { if (Date.now() > until) box.checked = p.controls[i].value > 0.5; });
        return el("label", { class: "io-control" }, el("span", null, "Interruttore " + c.n + " ", where), box);
      }
      const b = el("button", { class: "btn small io-push", type: "button", title: "Tieni premuto: il pulsante resta premuto" }, "Premi");
      let down = false, since = 0;
      const press = () => { if (down) return; down = true; since = Date.now(); b.classList.add("on"); this.move(robot, c, 1); };
      // A quick click too stays down long enough for the program to see it (and to debounce it).
      const release = () => {
        if (!down) return;
        down = false;
        setTimeout(() => { if (!down) { b.classList.remove("on"); this.move(robot, c, 0); } }, Math.max(0, 200 - (Date.now() - since)));
      };
      b.addEventListener("pointerdown", (e) => { b.setPointerCapture(e.pointerId); press(); });
      for (const what of ["pointerup", "pointercancel", "blur"]) b.addEventListener(what, release);
      b.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); press(); } });
      b.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") release(); });
      return el("div", { class: "io-control" }, el("span", null, "Pulsante " + c.n + " ", where), b);
    },

    display(d, i) {
      const canvas = el("canvas", { width: d.width, height: d.height, class: "io-oled", role: "img", "aria-label": "Display SSD1306" });
      const note = el("div", { class: "small muted" });
      let last = null;
      this.parts.push((p) => {
        const now = p.displays[i], key = now.rows + now.on + now.pump;
        if (key === last) return;
        last = key;
        note.textContent = !now.on ? "Spento: lo sketch non ha ancora mandato il comando di accensione (0xAF)"
          : !now.pump ? "Acceso ma buio: manca la pompa di carica (0x8D 0x14, in Adafruit: SSD1306_SWITCHCAPVCC)" : "";
        note.className = "small " + (now.on && !now.pump ? "warn-text" : "muted");
        const ctx = canvas.getContext("2d"), img = ctx.createImageData(now.width, now.height);
        const lit = now.on && now.pump, stride = now.width / 4;
        for (let y = 0; y < now.height; y++) {
          for (let x = 0; x < now.width; x++) {
            const bit = lit && parseInt(now.rows[y * stride + (x >> 2)], 16) >> (3 - (x & 3)) & 1;
            img.data.set(bit ? [190, 232, 255, 255] : [6, 12, 18, 255], 4 * (y * now.width + x));
          }
        }
        ctx.putImageData(img, 0, 0);
      });
      return el("div", null, canvas, note);
    },

    strip(s, i) {
      const row = el("div", { class: "io-leds", role: "img", "aria-label": "Striscia LED " + s.n });
      const note = el("div", { class: "small muted" });
      let last = null;
      this.parts.push((p) => {
        const now = p.strips[i];
        if (now.colors + now.sent === last) return;
        last = now.colors + now.sent;
        // An LED at 40 of 255 is already bright to the eye: the screen gets the same impression.
        const seen = (c) => "rgb(" + [0, 2, 4].map((k) => Math.round(255 * (parseInt(c.slice(k, k + 2), 16) / 255) ** 0.45)).join() + ")";
        const colors = now.colors.match(/.{6}/g) || [];
        row.replaceChildren(...colors.map((c, k) => el("i", { style: `background:${seen(c)}` + (c === "000000" ? "" : `;box-shadow:0 0 8px ${seen(c)}`),
          title: `LED ${k}: ` + [0, 2, 4].map((j) => parseInt(c.slice(j, j + 2), 16)).join(", ") })));
        note.textContent = now.sent ? "" : "Lo sketch non ha ancora mandato i colori: serve show()";
      });
      return el("div", null, el("div", { class: "small" }, `Striscia ${s.n} `, el("span", { class: "muted mono" }, "pin " + s.pin)), row, note);
    },

    bus(panel) {
      const cells = [];
      const table = el("table", { class: "compact" },
        el("tr", null, el("th", null, "Indirizzo"), el("th", null, "Chi risponde"), el("th", null, "Pin SDA/SCL"), el("th", null, "Messaggi")),
        ...panel.i2c.map((d) => {
          const uses = el("td", { class: "mono" });
          cells.push(uses);
          return el("tr", null, el("td", { class: "mono" }, "0x" + d.address.toString(16).padStart(2, "0")),
            el("td", null, d.name || el("span", { class: "warn-text" }, "nessuno (lo sketch lo cerca, ma manca nei Collegamenti)")),
            el("td", { class: "mono" }, `${d.sda}/${d.scl}`), uses);
        }));
      this.parts.push((p) => p.i2c.forEach((d, i) => { cells[i].textContent = num(d.uses, 0); }));
      return el("div", { class: "table-wrap" }, table);
    },
  },

  // Bars on a scale that only grows (the largest value seen for this robot), the value below.
  ioBars(key, title, values, unit) {
    if (!values || !values.length) return null;
    const max = this.io.max[key] = Math.max(this.io.max[key] || 0, ...values.filter((v) => isFinite(v)));
    return el("div", { class: "io-bars" }, el("div", { class: "muted small" }, title),
      el("div", { class: "io-strip", style: `grid-template-columns:repeat(${values.length},1fr)` },
        ...values.map((v, i) => el("div", { class: "io-col", title: `${i}: ${num(v, 1)} ${unit}` },
          el("div", { class: "io-well" }, el("div", { class: "io-fill",
            style: `height:${max > 0 && isFinite(v) ? Math.round(100 * v / max) : 0}%` })),
          num(v, 0)))));
  },

  ioPins(pins) {
    if (!pins) {
      return el("p", { class: "note small", style: "margin:0" }, "Questo programma non usa il Teensy virtuale ",
        "(è scritto con le funzioni dell'HAL): non ha pin da mostrare.");
    }
    const value = (p) => {
      if (p.out === undefined) {
        return `${p.in ? "HIGH" : "LOW"} · ` + (p.free ? "nessun segnale" : `analogRead ${Math.round(p.analog * 1023)}`);
      }
      if (p.servo_us) return `servo ${num(p.servo_us, 0)} µs`;
      if (p.tone_hz) return `tone ${num(p.tone_hz, 0)} Hz`;
      return p.out === 0 || p.out === 1 ? (p.out ? "HIGH" : "LOW") : `PWM ${num(p.out * 100, 0)} %`;
    };
    return el("div", null, el("div", { class: "muted small" }, "Pin del Teensy virtuale (cablaggio del robot, campo wiring)"),
      el("div", { class: "io-pins" }, el("table", { class: "compact" },
        el("tr", null, el("th", null, "Pin"), el("th", null, "Collegato a"), el("th", null, "Modo"), el("th", null, "Valore")),
        ...pins.map((p) => el("tr", null, el("td", { class: "mono" }, p.pin), el("td", null, p.use || "—"),
          el("td", { class: "mono" }, PIN_MODES[p.mode] || p.mode),
          el("td", { class: "mono" + (p.out !== undefined ? " drive" : "") }, value(p)))))));
  },

  async linkPlatformio() {
    const folder = $("pio-folder").value.trim();
    store.set("pio-folder", folder);
    const res = await act(() => api("POST", "/api/campo/platformio", { folder, robot: $("pio-robot").value }));
    if (!res) return;
    $("pio-result").textContent = res.message + "\n\n" + res.env;
    toast("PlatformIO collegato: scegli env:sim e premi Upload", "ok");
  },

  showArduino(st) {
    $("ard-sketchbook").placeholder = st.rilevata || "";
    $("ard-state").textContent = !st.installata ? "Non installata in " + st.sketchbook
      : st.aggiornata ? "Installata in " + st.cartella
      : "Installata per un'altra cartella del simulatore (" + st.simulatore + "): installala di nuovo";
  },

  async arduinoState() {
    const sketchbook = $("ard-sketchbook").value.trim();
    try {
      this.showArduino(await api("GET", "/api/campo/arduino" + (sketchbook ? "?sketchbook=" + encodeURIComponent(sketchbook) : "")));
    } catch (e) {
      $("ard-state").textContent = e.message;
    }
  },

  async installArduino() {
    const sketchbook = $("ard-sketchbook").value.trim();
    store.set("ard-sketchbook", sketchbook);
    const res = await act(() => api("POST", "/api/campo/arduino", { sketchbook }));
    if (!res) return;
    this.showArduino(res);
    $("ard-result").textContent = res.message;
    toast("Piattaforma installata: riavvia l'Arduino IDE", "ok");
  },
};

// ---- Robot ---------------------------------------------------------------------------------

// Label, unit shown, factor from the PROTO unit to the unit shown, presets.
const LABELS = {
  bodyRadius: ["Raggio del corpo", "cm", 100], bodyHeight: ["Altezza del corpo", "cm", 100],
  groundClearance: ["Distanza da terra", "cm", 100], mass: ["Massa totale", "kg"], centerOfMassX: ["Baricentro in avanti", "cm", 100], centerOfMassY: ["Baricentro a sinistra", "cm", 100], bodyInertia: ["Inerzia del corpo (vuota: cilindro pieno)", "kg m²"],
  centerOfMassHeight: ["Altezza del baricentro", "cm", 100], bodyColor: ["Colore del corpo", ""],
  wheelAngles: ["Angoli delle ruote", "°", 1, { "3 ruote": [60, 180, 300], "4 ruote": [45, 135, 225, 315] }],
  wheelRadius: ["Raggio della ruota", "cm", 100], wheelDistance: ["Distanza ruota–centro", "cm", 100],
  wheelWidth: ["Larghezza della ruota", "cm", 100], wheelMass: ["Massa di una ruota", "kg"],
  motorNoLoadSpeed: ["Velocità a vuoto (alla ruota)", "giri/min", 60 / (2 * Math.PI)],
  motorStallTorque: ["Coppia di stallo", "N·m"], motorMaxTorque: ["Limite di coppia del driver", "N·m"],
  motorNominalVoltage: ["Tensione nominale motori", "V"], motorFrictionTorque: ["Attrito del riduttore", "N·m"],
  motorRotorInertia: ["Inerzia del rotore", "kg·m²"], encoderCountsPerTurn: ["Impulsi encoder per giro", ""],
  batteryVoltage: ["Tensione a inizio partita", "V"], batteryDropPerMinute: ["Calo della batteria", "V/min"],
  batteryResistance: ["Resistenza interna (con cavi e connettori)", "mΩ", 1000], batteryCapacity: ["Capacità (0 = non si scarica)", "mAh", 1000],
  batteryEmptyVoltage: ["Tensione da scarica (0 = come all'inizio)", "V"], electronicsCurrent: ["Consumo dell'elettronica", "A"],
  motorStallCurrent: ["Corrente di stallo", "A"], motorGains: ["Forza misurata di ogni motore (1 = datasheet)", ""],
  motorTolerance: ["Differenza tra i motori", "%", 100], dribblerStallCurrent: ["Corrente di stallo", "A"],
  irSensorAngles: ["Angoli dei sensori IR", "°", 1, "even:8,12,16,24"], irRingRadius: ["Raggio dell'anello IR", "cm", 100],
  irRingHeight: ["Altezza da terra", "cm", 100], irRange: ["Portata", "m"], irSoftness: ["Morbidezza dei gradini", ""],
  irNoise: ["Rumore", "µs"], irChannel: ["Canale della palla", ""], irResponseAngles: ["Risposta: angoli", "°"],
  irResponseGains: ["Risposta: guadagni", ""],
  lineSensorAngles: ["Angoli dei sensori di linea", "°", 1, "even:8,12,16,24"], lineSensorRadius: ["Distanza dal centro", "cm", 100],
  lineSensorHeight: ["Altezza da terra", "cm", 100], lineSensorRange: ["Portata", "cm", 100], lineSensorNoise: ["Rumore relativo", ""],
  ultrasonicAngles: ["Angoli degli ultrasuoni", "°", 1, "even:4"], ultrasonicHeight: ["Altezza da terra", "cm", 100],
  ultrasonicAperture: ["Apertura del cono", "°", 180 / Math.PI], ultrasonicMaxRange: ["Portata massima", "m"],
  ultrasonicNoise: ["Rumore relativo", ""],
  imuHeadingNoise: ["Rumore della bussola", "°"], imuDrift: ["Deriva", "°/min"], gyroNoise: ["Rumore del giroscopio", "°/s"],
  mouthDepth: ["Profondità della bocca", "cm", 100], mouthHeight: ["Altezza della bocca", "cm", 100],
  kickerForce: ["Forza del kicker", "N"], kickerStroke: ["Corsa del kicker", "cm", 100], kickerMass: ["Massa del pistone", "kg"],
  kickerPulse: ["Durata della spinta", "s"], kickerReturnForce: ["Molla di ritorno", "N"], kickerRecharge: ["Ricarica", "s"],
  dribblerRadius: ["Raggio del rullo", "cm", 100], dribblerMass: ["Massa del rullo", "kg"],
  dribblerStallTorque: ["Coppia di stallo", "N·m"], dribblerNoLoadSpeed: ["Velocità a vuoto", "giri/min", 60 / (2 * Math.PI)],
  dribblerMaxTorque: ["Limite di coppia", "N·m"], dribblerRotorInertia: ["Inerzia del rullo", "kg·m²"],
  dribblerSqueeze: ["Schiacciamento della palla", "mm", 1000],
  camera: ["Camera frontale", ""], cameraWidth: ["Larghezza immagine", "px"], cameraHeight: ["Altezza immagine", "px"],
  cameraFov: ["Campo visivo", "°", 180 / Math.PI], cameraTilt: ["Inclinazione verso il basso", "°", 180 / Math.PI],
  ledColors: ["Colori dei LED", ""],
  wiring: ["Collegamenti ai pin della scheda (Teensy 4.1)", ""],
  omniCamera: ["Camera omnidirezionale (OpenMV e specchio)", ""], omniCameraModel: ["Modello OpenMV", ""],
  omniLensFov: ["Campo visivo dell'obiettivo", "°", 1, { "2,8 mm (standard)": 70.8, "Grandangolo": 115 }],
  omniLensProjection: ["Proiezione dell'obiettivo", ""], omniLensK1: ["Distorsione k1", ""], omniLensK2: ["Distorsione k2", ""],
  omniLensFocus: ["Messa a fuoco", "mm"], omniLensAperture: ["Apertura (numero f)", ""], omniLensVignetting: ["Vignettatura (0–1)", ""],
  omniCameraHeight: ["Obiettivo sopra il robot", "mm"], omniCameraOffsetX: ["Obiettivo spostato in avanti", "mm"],
  omniCameraOffsetY: ["Obiettivo spostato a sinistra", "mm"], omniCameraTilt: ["Camera inclinata in avanti", "°"],
  omniCameraRotation: ["Camera ruotata (0 = davanti in alto)", "°"],
  omniUartPort: ["Porta dello sketch (SerialN)", ""], omniUartBuffer: ["Buffer di ricezione", "byte"],
  omniMirrorShape: ["Forma", ""], omniMirrorDiameter: ["Diametro", "mm"], omniMirrorDistance: ["Distanza obiettivo–punta", "mm"],
  omniMirrorConeAngle: ["Semi-apertura del cono", "°"], omniMirrorA: ["Iperbole: a", "mm"], omniMirrorB: ["Iperbole: b", "mm"],
  omniMirrorRadius: ["Raggio della sfera", "mm"], omniMirrorFocal: ["Fuoco della parabola", "mm"],
  omniMirrorProfile: ["Profilo misurato (r, z, r, z…)", "mm"], omniMirrorOffsetX: ["Specchio spostato in avanti", "mm"],
  omniMirrorOffsetY: ["Specchio spostato a sinistra", "mm"], omniMirrorTilt: ["Specchio inclinato in avanti", "°"],
  omniMass: ["Massa di camera, specchio e supporto", "kg"],
  omniMirrorColor: ["Colore e riflettanza", ""], omniMirrorFinish: ["Finitura", ""], omniMirrorRoughness: ["Rugosità", "°"],
  omniMirrorRipplePeriod: ["Passo dei solchi", "mm"], omniMirrorRippleDepth: ["Profondità dei solchi", "µm"],
  omniMirrorDirt: ["Sporco (0–1)", ""], omniMirrorScratches: ["Graffi (0–1)", ""],
  omniSupport: ["Tipo di supporto", ""], omniSupportDiameter: ["Diametro esterno (in basso)", "mm"],
  omniSupportTopDiameter: ["Diametro esterno in alto", "mm"], omniSupportThickness: ["Spessore della parete", "mm"],
  omniSupportIndex: ["Indice di rifrazione", "", 1, { PMMA: 1.49, Policarbonato: 1.58, PETG: 1.57 }],
  omniSupportColor: ["Tinta (luce che passa)", ""], omniSupportDirt: ["Sporco (0–1)", ""],
  omniSupportPillars: ["Numero di colonnine", ""], omniSupportPillarWidth: ["Larghezza delle colonnine", "mm"],
  omniEnvResolution: ["Risoluzione delle viste (0 = 192)", "px"], omniParallax: ["Correzione della parallasse", ""],
};
const GROUPS = [
  ["Corpo", ["bodyRadius", "bodyHeight", "groundClearance", "mass", "centerOfMassHeight", "centerOfMassX", "centerOfMassY", "bodyInertia", "bodyColor"]],
  ["Ruote e motori", ["wheelAngles", "wheelRadius", "wheelDistance", "motorNoLoadSpeed", "motorStallTorque", "motorMaxTorque",
    "motorNominalVoltage", "encoderCountsPerTurn", "wheelWidth", "wheelMass", "motorFrictionTorque", "motorRotorInertia", "motorStallCurrent",
    "motorTolerance", "motorGains"]],
  ["Batteria", ["batteryVoltage", "batteryResistance", "batteryCapacity", "batteryEmptyVoltage", "electronicsCurrent",
    "batteryDropPerMinute"]],
  ["Sensori IR (palla)", ["irSensorAngles", "irRingRadius", "irRingHeight", "irRange", "irSoftness", "irNoise", "irChannel",
    "irResponseAngles", "irResponseGains"]],
  ["Sensori di linea", ["lineSensorAngles", "lineSensorRadius", "lineSensorHeight", "lineSensorRange", "lineSensorNoise"]],
  ["Ultrasuoni", ["ultrasonicAngles", "ultrasonicHeight", "ultrasonicAperture", "ultrasonicMaxRange", "ultrasonicNoise"]],
  ["Bussola e giroscopio", ["imuHeadingNoise", "imuDrift", "gyroNoise"]],
  ["Kicker e bocca", ["kickerForce", "kickerRecharge", "kickerStroke", "kickerPulse", "kickerMass", "kickerReturnForce",
    "mouthDepth", "mouthHeight"]],
  ["Dribbler", ["dribblerNoLoadSpeed", "dribblerStallTorque", "dribblerMaxTorque", "dribblerRadius", "dribblerMass",
    "dribblerRotorInertia", "dribblerStallCurrent", "dribblerSqueeze"]],
  ["Camera e LED", ["camera", "cameraWidth", "cameraHeight", "cameraFov", "cameraTilt", "ledColors"]],
  ["Collegamenti (sketch per Teensy)", ["wiring"]],
  ["Camera omnidirezionale", ["omniCamera", "omniCameraModel", "omniLensFov", "omniLensProjection", "omniLensK1", "omniLensK2",
    "omniLensFocus", "omniLensAperture", "omniLensVignetting", "omniCameraHeight", "omniCameraOffsetX", "omniCameraOffsetY",
    "omniCameraTilt", "omniCameraRotation", "omniUartPort", "omniUartBuffer"]],
  ["Specchio", ["omniMirrorShape", "omniMirrorDiameter", "omniMirrorDistance", "omniMirrorConeAngle", "omniMirrorA", "omniMirrorB",
    "omniMirrorRadius", "omniMirrorFocal", "omniMirrorProfile", "omniMirrorOffsetX", "omniMirrorOffsetY", "omniMirrorTilt", "omniMass"]],
  ["Superficie dello specchio", ["omniMirrorColor", "omniMirrorFinish", "omniMirrorRoughness", "omniMirrorRipplePeriod",
    "omniMirrorRippleDepth", "omniMirrorDirt", "omniMirrorScratches"]],
  ["Supporto dello specchio", ["omniSupport", "omniSupportDiameter", "omniSupportTopDiameter", "omniSupportThickness",
    "omniSupportIndex", "omniSupportColor", "omniSupportDirt", "omniSupportPillars", "omniSupportPillarWidth"]],
  ["Camera omni: avanzate", ["omniEnvResolution", "omniParallax"]],
];

// Shown names of the values of choice fields (SFString{...}); the value itself if missing.
const CHOICE_LABELS = {
  rettilineo: "Rettilineo", fisheye: "Fisheye", iperbole: "Iperbole", cono: "Cono", sfera: "Sfera", parabola: "Parabola",
  profilo: "Profilo misurato", tornito: "Tornito (alluminio)", lucido: "Lucido", spazzolato: "Spazzolato",
  stampato: "Stampato 3D e cromato", pellicola: "Pellicola a specchio", tubo: "Tubo trasparente", colonnine: "Colonnine",
  nessuno: "Nessuno (ideale)",
};
// Fields shown only when other fields have some values: name -> [[other field, [values]], ...].
const SHOW_IF = {};
for (const g of GROUPS.filter((g) => g[1][0].startsWith("omni")))
  for (const n of g[1]) if (n !== "omniCamera") SHOW_IF[n] = [["omniCamera", [true]]];
for (const [n, shape] of [["omniMirrorConeAngle", "cono"], ["omniMirrorA", "iperbole"], ["omniMirrorB", "iperbole"],
  ["omniMirrorRadius", "sfera"], ["omniMirrorFocal", "parabola"], ["omniMirrorProfile", "profilo"]])
  SHOW_IF[n].push(["omniMirrorShape", [shape]]);
for (const n of ["omniSupportDiameter", "omniSupportThickness", "omniSupportIndex", "omniSupportColor", "omniSupportDirt"])
  SHOW_IF[n].push(["omniSupport", ["tubo", "cono"]]);
SHOW_IF.omniSupportTopDiameter.push(["omniSupport", ["cono"]]);
SHOW_IF.omniSupportPillars.push(["omniSupport", ["colonnine"]]);
SHOW_IF.omniSupportPillarWidth.push(["omniSupport", ["colonnine"]]);
const SHOW_DEPENDS = new Set(Object.values(SHOW_IF).flatMap((c) => c.map((x) => x[0])));

const round = (v, digits) => Number(Number(v).toPrecision(digits));
function sameValue(a, b) {
  if (Array.isArray(a) || Array.isArray(b)) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => sameValue(x, b[i]));
  }
  if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
  if (a && b && typeof a === "object" && typeof b === "object") {  // e.g. "componenti": {slot: id}
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    return [...keys].every((k) => sameValue(a[k], b[k]));
  }
  return a === b;
}
const toHex = (c) => "#" + c.map((x) => Math.round(Math.max(0, Math.min(1, x)) * 255).toString(16).padStart(2, "0")).join("");
// The programs that ended by themselves during a match: [[controller, why], ...] (match.play).
function showProblems(id, problems) {
  const texts = new Map((problems || []).map((p) => [p.join(), p]));
  $(id).replaceChildren(...[...texts.values()].map(([name, why]) => el("p", null, el("b", null, name), ": " + why)));
  $(id).classList.toggle("hidden", !texts.size);
}

// An error of robots.limit_problems ("wheelRadius: 0 è fuori dai limiti, da 0,005 a 0,06") with
// the label and the unit of the form instead of the PROTO's.
function robotProblem(text) {
  const m = /^(\w+)( e \w+)?: (.*)$/.exec(text);
  if (!m || !LABELS[m[1]]) return text;
  const [label, unit, factor = 1] = LABELS[m[1]];
  const out = /^(\S+) è fuori dai limiti, da (\S+) a (\S+)$/.exec(m[3]);
  if (!out) return `${label}: ${m[3]}`;
  const show = (s) => String(round(Number(s.replace(",", ".")) * factor, 4)).replace(".", ",");
  return `${label}: ${show(out[1])} è fuori dai limiti, da ${show(out[2])} a ${show(out[3])}${unit ? " " + unit : ""}`;
}
const fromHex = (h) => [1, 3, 5].map((i) => round(parseInt(h.slice(i, i + 2), 16) / 255, 3));

// Ball radius (SPEC §3), for the mouth of the top view as IcaroRobot.proto cuts it.
const TOP_BALL_R = 0.0427 / 2;
// Pin map: device kinds of the wiring (boards.pin_usage), in the legend's order.
const PIN_KINDS = [["motor", "motori"], ["encoder", "encoder"], ["ir", "IR"], ["line", "linea"], ["mux", "multiplexer"],
  ["ultrasonic", "ultrasuoni"], ["kicker", "kicker e dribbler"], ["i2c", "I2C"], ["panel", "comandi e LED"], ["other", "altro"]];
function pinKind(use) {
  const k = use.split(" ")[0];
  if (k.startsWith("Wire")) return "i2c";
  if (k === "dribbler") return "kicker";
  if (["switch", "push", "pot", "strip", "led"].includes(k)) return "panel";
  return PIN_KINDS.some(([x]) => x === k) ? k : "other";
}

// Fields edited outside the groups of the form.
const WIRING_FIELDS = ["wiring"];
const UNDO_STEPS = 100, UNDO_JOIN_MS = 400;

const robotTab = {
  fields: null,
  selected: "standard",
  saved: {},   // configuration as saved
  edit: {},    // configuration being edited (only values different from the defaults)
  comps: null,      // GET /api/componenti: library, slots, parameters of each type
  compFields: {},   // {field: [value, slot]} given by the components of this.edit

  init() {
    $("robot-save").addEventListener("click", () => this.save());
    $("robot-delete").addEventListener("click", () => this.remove());
    $("robot-check").dataset.act = "1";
    $("robot-check").addEventListener("click", () => this.check());
    $("comp-import").addEventListener("click", () => $("comp-file").click());
    $("comp-new").addEventListener("click", () => compEditor.open({}));
    bomCard.init();
    $("comp-file").addEventListener("change", (e) => this.importComponent(e.target));
    $("pv-run").dataset.act = "1";
    $("pv-run").addEventListener("click", () => this.runPreview());
    for (const id of ["pv-x", "pv-y", "pv-h", "pv-bx", "pv-by"]) {
      $(id).value = store.get(id, $(id).value);
      $(id).addEventListener("change", () => store.set(id, $(id).value));
    }
    $("robot-filter").addEventListener("input", () => this.renderForm());
    $("robot-only-changed").addEventListener("change", () => this.renderForm());
    $("robot-revert").addEventListener("click", () => this.revert());
    $("robot-undo").addEventListener("click", () => this.undo());
    $("robot-redo").addEventListener("click", () => this.redo());
    document.addEventListener("keydown", (e) => this.key(e));
    // Closing the page with a robot not saved: the browser asks.
    window.addEventListener("beforeunload", (e) => { if (this.fields && this.dirty()) { e.preventDefault(); e.returnValue = ""; } });
    this.initSteps();
    $("rd-other").addEventListener("change", (e) => { store.set("robot-compare", e.target.value); this.loadDesign(); });
    $("rd-mini").addEventListener("click", () => $("rd-card").scrollIntoView({ behavior: "smooth", block: "start" }));
    $("robot-name").addEventListener("input", () => this.markDirty());
    $("robot-name").addEventListener("keydown", (e) => enterOnce(e, () => this.save()));
    $("rb-save-side").addEventListener("click", () => this.save());
    $("robot-open-all").addEventListener("click", () => this.openGroups(true));
    $("robot-close-all").addEventListener("click", () => this.openGroups(false));
  },

  // The steps of the page, always at hand under the header: a click goes there, and the step on
  // the screen is lit.
  initSteps() {
    const cards = [...document.querySelectorAll("#tab-robot .rb-step")].map((n) => [n, n.closest(".card")]);
    const buttons = cards.map(([n, card]) => el("button", { onclick: () => {
      card.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    } }, el("i", null, n.textContent), card.querySelector("h2").textContent));
    $("rb-steps").append(...buttons);
    let lit = -1;
    const light = () => {
      if ($("tab-robot").classList.contains("hidden")) return;
      const line = $("rb-steps").getBoundingClientRect().bottom + 40;
      const end = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
      let at = 0;
      cards.forEach(([, card], i) => { if (card.getBoundingClientRect().top <= line) at = i; });
      if (end) at = cards.length - 1;
      buttons.forEach((b, i) => { if (i === at) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current"); });
      if (at !== lit) {  // on a phone the bar is wider than the screen
        const bar = $("rb-steps"), b = buttons[at];
        bar.scrollTo({ left: b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2, behavior: "smooth" });
      }
      lit = at;
    };
    addEventListener("scroll", light, { passive: true });
    this.lightStep = light;
  },

  async show() {
    this.lightStep();
    if (!this.fields) {
      const res = await act(() => api("GET", "/api/robot/fields"));
      if (!res) return;
      this.fields = res.fields;
      await this.loadComponents();
      await this.select(store.get("robot", "standard"));
    }
  },

  renderList(st) {
    if (!st.robots.includes(this.selected)) this.selected = "standard";
    $("robot-list").replaceChildren(...st.robots.map((r) => el("li", null, el("button", {
      class: "rb-chip" + (r === this.selected ? " sel" : ""), "aria-pressed": String(r === this.selected),
      onclick: () => r !== this.selected && this.confirmLeave() && this.select(r) },
    r, r === "standard" ? el("span", { class: "rb-chip-tag" }, "default") : null))));
  },

  confirmLeave() {
    return !this.dirty() || confirm("Ci sono modifiche non salvate a questo robot. Le perdi?");
  },

  async select(name) {
    const res = await act(() => api("GET", "/api/robot?name=" + encodeURIComponent(name)));
    if (!res) return;
    this.selected = name;
    store.set("robot", name);
    this.saved = res.config;
    this.edit = JSON.parse(JSON.stringify(res.config));
    this.history = { back: [], next: [], now: JSON.stringify(this.edit), at: 0 };
    $("robot-title").textContent = name;
    $("robot-name").value = name === "standard" ? "" : name;
    this.markDirty();
    $("robot-delete").classList.toggle("hidden", name === "standard");
    $("rules").classList.add("hidden");
    $("rules-problems").replaceChildren();
    if (STATUS) this.renderList(STATUS);
    await this.componentsChanged();
  },

  // ---- Electronic components (scripts/components.py): a slot of the robot takes one -----
  async loadComponents() {
    const res = await act(() => api("GET", "/api/componenti"));
    if (res) this.comps = res;
  },

  slots() { return this.edit.componenti || {}; },

  async setSlot(slot, id) {
    const slots = { ...this.slots() };
    if (id) slots[slot] = id; else delete slots[slot];
    if (Object.keys(slots).length) this.edit.componenti = slots; else delete this.edit.componenti;
    this.markDirty();
    await this.componentsChanged();
  },

  // Step 3: the wiring editor above the pin map (not in the groups of step 4).
  renderWiring() {
    const f = this.fields && this.fields.find((x) => x.name === "wiring");
    $("rb-wiring").replaceChildren(f ? this.fieldInput(f) : el("p", { class: "muted small" }, "Questo robot non ha collegamenti."));
  },

  async componentsChanged() {
    $("comp-errors").replaceChildren();
    await this.loadGiven();
    bomCard.render();
    this.renderComponents();
    this.renderWiring();
    this.renderForm();
  },

  // The fields that the components and the parts list give, and the totals of the list.
  async loadGiven() {
    const parts = bomCard.parts;
    if (!Object.keys(this.slots()).length && !parts.length) { this.compFields = {}; bomCard.total = null; return; }
    const seq = (this.givenSeq = (this.givenSeq || 0) + 1);
    const res = await act(() => api("POST", "/api/componenti/campi", { componenti: this.slots(), config: this.edit }));
    if (seq !== this.givenSeq) return;
    this.compFields = res ? res.fields : {};
    bomCard.total = res ? res.distinta : null;
  },

  renderComponents() {
    if (!this.comps) return;
    const { components, slots, types, params } = this.comps;
    const ok = components.filter((c) => !c.errore);
    const used = this.comps.used_by || {};
    const slotCard = (s) => {
      const chosen = this.slots()[s.id] || "";
      const choices = ok.filter((c) => c.tipo === s.tipo);
      const sel = el("select", { "aria-label": s.label, onchange: (e) => this.setSlot(s.id, e.target.value) },
        el("option", { value: "", selected: !chosen }, s.id === "microcontrollore" ? "Teensy 4.1 (default)" : "nessuno"),
        choices.map((c) => el("option", { value: c.id, selected: c.id === chosen }, c.nome || c.id)));
      const info = ok.find((c) => c.id === chosen);
      const kind = types[s.tipo].toLowerCase();
      return el("div", { class: "f" + (chosen ? " changed" : ""), title: types[s.tipo] },
        el("div", { class: "lab" }, s.label),
        el("div", { class: "comp-pick" }, sel,
          info ? el("button", { class: "btn small ghost", title: "Modifica " + (info.nome || info.id),
            "aria-label": "Modifica " + (info.nome || info.id), onclick: () => compEditor.open({ id: info.id }) }, "✎") : null),
        el("div", { class: "def" }, info ? [info.codice || info.produttore || "",
          info.datasheet ? el("a", { href: info.datasheet, target: "_blank", rel: "noopener" }, "datasheet") : null]
          : el("button", { class: "linkish", title: "Crea un componente e sceglilo qui",
            onclick: () => compEditor.open({ tipo: s.tipo, slot: s.id }) }, "+ " + (NEW_COMPONENT[s.tipo] || "nuovo " + kind))));
    };
    // The slots in three groups; a slot the page does not know goes in the last one.
    const known = new Set(Object.values(SLOT_GROUPS).flat());
    $("comp-slots").replaceChildren(...Object.entries(SLOT_GROUPS).map(([title, ids], k, all) => {
      const members = slots.filter((s) => ids.includes(s.id) || (k === all.length - 1 && !known.has(s.id)));
      return members.length ? el("div", { class: "comp-group" }, el("h3", { class: "rb-sub" }, title),
        el("div", { class: "fields rb-slots" }, members.map(slotCard))) : null;
    }).filter(Boolean));
    $("comp-count").textContent = "· " + components.length;
    const summary = (c) => Object.entries(c.parametri).filter(([, v]) => typeof v !== "object").slice(0, 3).map(([k, v]) => {
      const p = (params[c.tipo] || []).find((x) => x.name === k);
      const label = p ? p.label.charAt(0).toLowerCase() + p.label.slice(1) : k;
      const value = typeof v === "number" ? num(v) : COMP_CHOICES[v] ? COMP_CHOICES[v].replace(/ \(.*\)$/, "") : String(v);
      return label + " " + value + (p && p.unit ? " " + p.unit : "");
    }).join(" · ");
    $("comp-list").replaceChildren(...(components.length ? components.map((c) => {
      const users = used[c.id] || [];
      return el("li", { class: "comp-item" + (c.errore ? " bad" : "") },
        el("button", { class: "comp-open", title: c.errore ? "Il file ha un errore: aprilo per correggerlo" : "Apri per modificare",
          onclick: () => c.errore ? toast("componenti/" + c.id + ".json: " + c.errore, "bad") : compEditor.open({ id: c.id }) },
          el("span", { class: "comp-name" }, c.nome || c.id,
            c.errore ? null : el("span", { class: "badge" }, types[c.tipo] || c.tipo),
            users.length ? el("span", { class: "badge ok", title: "Usato da " + users.join(", ") }, users.length === 1 ? "in " + users[0] : "in " + users.length + " robot") : null),
          el("span", { class: "muted small comp-sum" }, c.errore ? el("span", { class: "bad-text" }, c.errore)
            : [el("span", { class: "mono" }, c.id), summary(c) ? " · " + summary(c) : ""])),
        c.errore ? null : el("button", { class: "btn small ghost", title: "Duplica: un componente nuovo con gli stessi numeri",
          "aria-label": "Duplica " + c.id, onclick: () => compEditor.open({ copy: c.id }) }, "⧉"),
        el("button", { class: "btn small ghost danger", title: users.length ? "Usato da " + users.join(", ") + ": toglilo prima da quei robot" : "Elimina componenti/" + c.id + ".json",
          "aria-label": "Elimina " + c.id, disabled: users.length > 0, onclick: () => this.deleteComponent(c.id) }, "🗑"));
    }) : [el("li", { class: "empty" }, "Nessun componente: premi «+ Nuovo componente».")]));
  },

  async importComponent(input) {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    const text = await file.text();
    let res = null;
    try { res = await api("POST", "/api/componenti/importa", { text, filename: file.name }); }
    catch (e) {
      // Only an existing name is worth a second try; any other error is shown as it is.
      if (!/esiste già/.test(e.message)) return toast(e.message, "bad");
      if (!confirm(e.message.replace(/:.*$/, "") + ". Vuoi sostituirlo con il file importato?")) return;
      res = await act(() => api("POST", "/api/componenti/importa", { text, filename: file.name, replace: true }));
    }
    if (!res) return;
    toast("Importato " + res.id + " (" + this.comps.types[res.component.tipo].toLowerCase() + ")");
    await this.loadComponents();
    await this.componentsChanged();
  },

  async deleteComponent(id) {
    if (!confirm("Eliminare il componente " + id + "? Il file componenti/" + id + ".json viene tolto.")) return;
    if (!(await act(() => api("POST", "/api/componenti/elimina", { id })))) return;
    for (const [slot, c] of Object.entries(this.slots())) if (c === id) await this.setSlot(slot, "");
    await this.loadComponents();
    await this.componentsChanged();
  },

  // Unsaved changes: the badge, "Annulla modifiche", the Save box beside the preview.
  markDirty() {
    this.remember();
    const dirty = this.dirty();
    $("robot-dirty").classList.toggle("hidden", !dirty);
    $("robot-revert").classList.toggle("hidden", !dirty);
    $("rb-config").classList.toggle("dirty", dirty);
    $("rb-savebox").classList.toggle("hidden", !dirty);
    const name = $("robot-name").value.trim();
    $("rb-savebox-text").textContent = name && name !== "standard" ? " in " + name : " · scrivi un nome in «Salva come»";
  },

  // Annulla and Ripeti: every change goes through markDirty(), which keeps the robot as it was.
  // Changes that follow within UNDO_JOIN_MS (a slider, one gesture on more fields) are one step.
  history: { back: [], next: [], now: "{}", at: 0 },
  remember() {
    const h = this.history, now = JSON.stringify(this.edit);
    if (now !== h.now) {
      if (!h.back.length || Date.now() - h.at > UNDO_JOIN_MS) h.back.push(h.now);
      if (h.back.length > UNDO_STEPS) h.back.shift();
      h.next = [];
      h.now = now;
      h.at = Date.now();
    }
    $("robot-undo").disabled = !h.back.length;
    $("robot-redo").disabled = !h.next.length;
  },

  async undo(from = "back", to = "next") {
    const h = this.history;
    if (!h[from].length) return;
    h[to].push(h.now);
    h.now = h[from].pop();
    h.at = 0;
    this.edit = JSON.parse(h.now);
    this.markDirty();
    await this.componentsChanged();
  },
  redo() { return this.undo("next", "back"); },

  // Ctrl+Z, Ctrl+Shift+Z and Ctrl+Y (Cmd on a Mac); inside a text being written the browser's own.
  key(e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || !["z", "y"].includes(e.key.toLowerCase())) return;
    if ($("tab-robot").classList.contains("hidden") || document.querySelector(".fx-modal:not(.hidden)") || typing(e)) return;
    e.preventDefault();
    if (e.key.toLowerCase() === "y" || e.shiftKey) this.redo(); else this.undo();
  },

  async revert() {
    if (!this.dirty() || !confirm("Tornare ai valori salvati di " + this.selected + "?")) return;
    this.edit = JSON.parse(JSON.stringify(this.saved));
    this.markDirty();
    await this.componentsChanged();
  },

  openGroups(on) {
    store.set("robot-open", on ? GROUPS.map((g) => g[0]).concat(["Altro"]) : []);
    this.renderForm();
  },

  dirty() {
    const a = this.saved, b = this.edit;
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    return [...keys].some((k) => !sameValue(a[k], b[k]));
  },

  // A field set by hand wins over a component, a component over the PROTO default.
  base(f) { return f.name in this.compFields ? this.compFields[f.name][0] : f.default; },
  value(f) { return f.name in this.edit ? this.edit[f.name] : this.base(f); },

  setValue(f, v) {
    if (sameValue(v, this.base(f))) delete this.edit[f.name]; else this.edit[f.name] = v;
    this.markDirty();
    this.renderExtras();
  },

  renderForm() {
    const byName = Object.fromEntries(this.fields.map((f) => [f.name, f]));
    const used = new Set(GROUPS.flatMap((g) => g[1]));
    const inForm = (n) => !WIRING_FIELDS.includes(n);  // the wiring has its own card (step 3)
    const shown = (n) => !SHOW_IF[n] || SHOW_IF[n].every(([o, values]) => !byName[o] || values.includes(this.value(byName[o])));
    // "Cerca un campo": label, name or group title; "Solo cambiati": the values set by hand.
    const query = $("robot-filter").value.trim().toLowerCase();
    const onlyChanged = $("robot-only-changed").checked;
    const filtering = query !== "" || onlyChanged;
    const matches = (title, n) => (!onlyChanged || n in this.edit) && (!query || title.toLowerCase().includes(query)
      || n.toLowerCase().includes(query) || (LABELS[n] ? LABELS[n][0] : "").toLowerCase().includes(query));
    const other = this.fields.filter((f) => !used.has(f.name)).map((f) => f.name);
    const all = GROUPS.concat(other.length ? [["Altro", other]] : []);
    const groups = all.map(([title, names]) => [title, names.filter((n) => byName[n] && inForm(n) && shown(n) && matches(title, n))])
      .filter((g) => g[1].length);
    const count = groups.reduce((a, g) => a + g[1].length, 0);
    $("robot-filter-count").textContent = filtering ? (count === 1 ? "1 campo" : count + " campi") : "";
    const open = store.get("robot-open", ["Corpo", "Ruote e motori"]);
    if (filtering && !count) {
      $("robot-form").replaceChildren(el("p", { class: "muted rb-none" },
        onlyChanged && !query ? "Nessun campo cambiato a mano." : "Nessun campo trovato."));
    } else $("robot-form").replaceChildren(...groups.map(([title, names]) => {
      const changed = names.filter((n) => n in this.edit).length;
      // While filtering every group with a match is open (and the choice is not remembered).
      const d = el("details", { class: "group", open: filtering || open.includes(title) },
        el("summary", null, title, changed ? el("span", { class: "badge warn" }, changed + (changed === 1 ? " cambiato" : " cambiati")) : null),
        el("div", { class: "fields" }, names.map((n) => this.fieldInput(byName[n]))));
      d.addEventListener("toggle", () => {
        if (filtering) return;
        const now = new Set(store.get("robot-open", open));
        if (d.open) now.add(title); else now.delete(title);
        store.set("robot-open", [...now]);
      });
      return d;
    }));
    this.markDirty();
    const omni = byName.omniCamera;
    $("pv-card").classList.toggle("hidden", !omni || !this.value(omni));
    this.renderExtras();
  },

  // ---- Top view and pin map: redrawn on every change of the fields or the components -----
  renderExtras() {
    this.drawTop();
    this.renderSummary();
    clearTimeout(this.pinsTimer);
    this.pinsTimer = setTimeout(async () => {
      this.loadPins();
      if (bomCard.parts.length) {  // the wheels and their mass count in its totals
        await this.loadGiven();
        bomCard.refresh();
        this.renderSummary();
      }
      this.loadDesign();
    }, 250);
  },

  // ---- "Come andrà": POST /api/robot/progetto (scripts/design.py) with the edited robot ----
  async loadDesign() {
    if (!this.fields) return;
    const names = (STATUS && STATUS.robots) || ["standard"];
    let other = store.get("robot-compare", "standard");
    if (other && !names.includes(other)) other = "standard";
    $("rd-other").replaceChildren(el("option", { value: "", selected: !other }, "nessuno"),
      ...names.map((r) => el("option", { value: r, selected: r === other }, r)));
    const seq = (this.designSeq = (this.designSeq || 0) + 1);
    let res;
    try { res = await api("POST", "/api/robot/progetto", { config: this.edit, confronta: other }); }
    catch (e) { res = { robot: { errori: [e.message] } }; }
    if (seq === this.designSeq) this.renderDesign(res, other);
  },

  renderDesign(res, other) {
    const r = res.robot;
    const that = res.confronto && !res.confronto.errori ? res.confronto : null;
    const notes = r.errori ? r.errori.map((t) => ({ livello: "errore", testo: robotProblem(t) })) : r.avvisi;
    const kinds = { errore: "Errore", attenzione: "Attenzione", nota: "Nota" };
    const order = Object.keys(kinds);
    const sorted = [...notes].sort((a, b) => order.indexOf(a.livello) - order.indexOf(b.livello));
    if (res.confronto && res.confronto.errori) sorted.push({ livello: "nota", testo: `${other} ha valori impossibili: niente confronto.` });
    $("rd-notes").replaceChildren(...sorted.map((n) => el("li", { class: "rd-" + n.livello }, el("b", null, kinds[n.livello]), " ", n.testo)));
    $("rd-body").classList.toggle("hidden", !!r.errori);
    const bad = sorted.filter((n) => n.livello === "errore").length, warn = sorted.filter((n) => n.livello === "attenzione").length;
    const count = (n, one, many) => (n === 1 ? "1 " + one : n + " " + many);
    const state = bad ? count(bad, "errore", "errori") : warn ? count(warn, "avviso", "avvisi") : "nessun avviso";
    $("rd-mini").className = "rd-mini" + (bad ? " bad" : warn ? " warn" : "");
    $("rd-mini").replaceChildren(el("b", null, r.errori ? "Robot impossibile" : `${num(r.avanti, 2)} m/s · ${num(r.accelerazione, 1)} m/s²`),
      el("span", null, state));
    if (r.errori) return;
    this.drawRose(r, that, other);
    $("rd-head").replaceChildren(el("tr", null, el("th", null, ""), el("th", null, "Questo robot"), that ? el("th", null, other) : null));
    $("rd-rows").replaceChildren(...res.righe.map((row) => {
      const show = (v) => (v === null || v === undefined ? "—" : `${num(v * row.fattore, row.decimali)} ${row.unita}`);
      const a = r[row.id], b = that ? that[row.id] : null;
      const known = isFinite(a) && isFinite(b) && a !== null && b !== null && that;
      const same = !known || Math.abs(a - b) <= 0.005 * Math.max(Math.abs(a), Math.abs(b));
      const better = !same && (a > b) === (row.meglio > 0);
      return el("tr", null, el("td", null, row.nome),
        el("td", { class: same ? "" : better ? "rd-up" : "rd-down", title: same ? "" : better ? "meglio" : "peggio" },
          show(a), same ? null : el("span", { "aria-label": better ? "meglio" : "peggio" }, a > b ? " ▲" : " ▼")),
        that ? el("td", { class: "muted" }, show(b)) : null);
    }));
  },

  // Top speed in every direction, forward up and left on the left as in the top view.
  drawRose(r, that, other) {
    const top = Math.max(0.1, ...r.rosa, ...(that ? that.rosa : []));
    const step = top > 4 ? 2 : top > 2 ? 1 : top > 1 ? 0.5 : 0.25;
    const E = 1.12 * top;
    const at = (i, v) => { const a = i * 5 * Math.PI / 180; return [-v * Math.sin(a), -v * Math.cos(a)]; };
    const line = (rose, cls) => svgEl("polygon", { class: cls, points: rose.map((v, i) => at(i, v).join(",")).join(" ") });
    const svg = $("rd-rose");
    svg.setAttribute("viewBox", `${-E} ${-E} ${2 * E} ${2 * E}`);
    const parts = [...(that ? [line(that.rosa, "rd-line other")] : []), line(r.rosa, "rd-line")];
    for (let v = step; v <= top + 1e-9; v += step) {
      parts.push(svgEl("circle", { class: "rd-ring", cx: 0, cy: 0, r: v }));
      const t = svgEl("text", { class: "rd-tick", x: E / 60, y: v - E / 60, "font-size": E / 11 });
      t.textContent = num(v, 2);
      parts.push(t);
    }
    svg.replaceChildren(...parts);
    $("rd-legend").replaceChildren(...(that ? [el("span", null, el("i", { class: "sw rd-this" }), "questo robot"),
      el("span", null, el("i", { class: "sw rd-that" }), other)] : []));
  },

  // The effective value of a field by name (by hand, from a component, or the default).
  val(name) {
    const f = this.fields && this.fields.find((x) => x.name === name);
    return f ? this.value(f) : undefined;
  },

  // The strip above the top view: effective values (by hand, components, defaults).
  renderSummary() {
    if (!this.fields) return;
    const count = (k) => (Array.isArray(this.val(k)) ? this.val(k).length : 0);
    const mcu = this.slots().microcontrollore;
    const comp = mcu && this.comps && this.comps.components.find((c) => c.id === mcu);
    const items = [
      ["Massa", num(Number(this.val("mass")), 3) + " kg"],
      ["Diametro", num(200 * Number(this.val("bodyRadius")), 1) + " cm"],
      ["Altezza", num(100 * Number(this.val("bodyHeight")), 1) + " cm"],
      ["Ruote", String(count("wheelAngles"))],
      ["IR · linea", count("irSensorAngles") + " · " + count("lineSensorAngles")],
      ["Ultrasuoni", String(count("ultrasonicAngles"))],
      ["Scheda", comp ? comp.nome || comp.id : mcu || "Teensy 4.1"],
      ["Camera omni", this.val("omniCamera") ? "sì" : "no"],
    ];
    $("rb-summary").replaceChildren(...items.map(([k, v]) => el("div", { class: "rb-stat", title: k + ": " + v },
      el("span", null, k), el("b", null, v))));
  },

  // To scale from the PROTO fields; the robot frame (x forward, y left) is turned so that
  // forward is up. Marker sizes of the sensors are only drawing sizes.
  drawTop() {
    if (!this.fields) return;
    this.drawTopOf($("rb-top"), (name) => this.val(name));
    const items = [["rt-body", "corpo"], ["rt-wheel", "ruote"], ["rt-ir", "IR"], ["rt-line", "linea"],
      ["rt-us", "ultrasuoni"], ["rt-kicker", "kicker"], ["rt-led", "LED"]].concat(this.val("omniCamera") ? [["rt-omni", "camera omni"]] : []);
    $("rb-top-legend").replaceChildren(...items.map(([cls, text]) => el("span", null, el("i", { class: "sw " + cls }), text)));
  },

  // val(name): the value of a PROTO field of the robot to draw in `svg`.
  drawTopOf(svg, val) {
    const n = (k, d) => { const v = Number(val(k)); return isFinite(v) ? v : d; };
    const list = (k) => (Array.isArray(val(k)) ? val(k) : []);
    const R = n("bodyRadius", 0.1), wd = n("wheelDistance", 0), wr = n("wheelRadius", 0), ww = n("wheelWidth", 0);
    const irR = n("irRingRadius", 0), lineR = n("lineSensorRadius", 0), mouth = n("mouthDepth", 0);
    const E = Math.max(1.22 * Math.max(R, wd + ww / 2, irR, lineR, 0.05), mouth > 0 ? R - mouth + 2 * TOP_BALL_R + 0.004 : 0);
    svg.setAttribute("viewBox", `${-E} ${-E} ${2 * E} ${2 * E}`);
    const g = svgEl("g", { transform: "matrix(0 -1 -1 0 0 0)" });  // (x, y) -> (-y, -x): forward up, left left
    const rad = (a) => a * Math.PI / 180;
    const at = (a, r) => [r * Math.cos(rad(a)), r * Math.sin(rad(a))];
    const titled = (node, text) => { node.append(svgEl("title")); node.lastChild.textContent = text; return node; };
    const mk = R / 30;  // marker size
    const color = val("bodyColor");
    g.append(titled(svgEl("polygon", { class: "rt-body", points: prism(R),
      style: Array.isArray(color) ? "fill:" + toHex(color) : "" }), `corpo: Ø ${num(200 * R, 1)} cm`));
    // Mouth: the slot of IcaroRobot.proto, 1.5 mm wider than the ball on each side, cut
    // mouthDepth into the front face; the kicker plate at its bottom and a ball in it.
    const front = R * Math.cos(Math.PI / 12), half = TOP_BALL_R + 0.0015;
    if (mouth > 0) {
      g.append(titled(svgEl("rect", { class: "rt-mouth", x: front - mouth, y: -half, width: mouth + mk, height: 2 * half }),
        `bocca: profonda ${num(1000 * mouth, 1)} mm`));
      g.append(titled(svgEl("circle", { class: "rt-ball", cx: front - mouth + TOP_BALL_R, cy: 0, r: TOP_BALL_R }), "palla nella bocca"));
      g.append(titled(svgEl("rect", { class: "rt-kicker", x: front - mouth - mk, y: -half, width: mk, height: 2 * half }), "kicker"));
    }
    list("wheelAngles").forEach((a, i) => {
      const w = svgEl("g", { transform: `rotate(${a})`, class: "rt-wheel" });
      w.append(svgEl("rect", { x: wd - ww / 2, y: -wr, width: ww, height: 2 * wr, rx: ww / 6 }));
      g.append(titled(w, `ruota ${i} (motor ${i}): ${num(a, 1)}°`));
    });
    list("lineSensorAngles").forEach((a, i) => {
      const [x, y] = at(a, lineR);
      g.append(titled(svgEl("rect", { class: "rt-line", x: x - mk, y: y - mk, width: 2 * mk, height: 2 * mk }),
        `sensore di linea ${i}: ${num(a, 1)}°`));
    });
    list("irSensorAngles").forEach((a, i) => {
      const [x, y] = at(a, irR);
      g.append(titled(svgEl("circle", { class: "rt-ir", cx: x, cy: y, r: 1.3 * mk }), `sensore IR ${i}: ${num(a, 1)}°`));
    });
    list("ultrasonicAngles").forEach((a, i) => {
      const u = svgEl("g", { transform: `rotate(${a})`, class: "rt-us" });
      u.append(svgEl("rect", { x: R - 2 * mk, y: -3 * mk, width: 3 * mk, height: 6 * mk, rx: mk / 2 }));
      g.append(titled(u, `ultrasuoni ${i}: ${num(a, 1)}°`));
    });
    // LEDs along the back of the top plate, as IcaroRobot.proto puts them (at most 8).
    const leds = list("ledColors").slice(0, 8);
    leds.forEach((c, i) => {
      const a = 180 + (i - (leds.length - 1) / 2) * 0.22 * 180 / Math.PI;
      const [x, y] = at(a, 0.8 * R);
      g.append(titled(svgEl("circle", { class: "rt-led", cx: x, cy: y, r: 1.6 * mk, style: "fill:" + toHex(c) }), `led ${i}`));
    });
    if (val("omniCamera")) {
      const ox = n("omniCameraOffsetX", 0) / 1000, oy = n("omniCameraOffsetY", 0) / 1000;
      const md = n("omniMirrorDiameter", 0) / 1000;
      g.append(titled(svgEl("circle", { class: "rt-omni", cx: ox, cy: oy, r: md / 2 || 3 * mk }),
        `camera omnidirezionale: specchio Ø ${num(1000 * md, 0)} mm`));
    }
    const fs = E / 11;
    const arrow = svgEl("path", { class: "rt-arrow", d: `M${-E * 0.9} ${-E * 0.97} l${fs * 0.45} ${fs * 0.7} h${-fs * 0.9} z` });
    const label = svgEl("text", { class: "rt-text", x: -E * 0.9 + fs * 0.7, y: -E * 0.97 + fs * 0.7, "font-size": fs });
    label.textContent = "avanti";
    // Scale bar: 5 cm.
    const bar = svgEl("path", { class: "rt-scale", d: `M${-E * 0.95} ${E * 0.93} h0.05 m-0.05 ${-fs / 3} v${fs / 3} m0.05 0 v${-fs / 3}` });
    const barText = svgEl("text", { class: "rt-text", x: -E * 0.95 + 0.055 + fs / 4, y: E * 0.95, "font-size": fs });
    barText.textContent = "5 cm";
    svg.replaceChildren(g, arrow, label, bar, barText);
  },

  // "Pin della scheda": POST /api/robot/pins with the configuration being edited.
  async loadPins() {
    if (!this.fields) return;
    const seq = (this.pinsSeq = (this.pinsSeq || 0) + 1);
    let res;
    try { res = await api("POST", "/api/robot/pins", { config: this.edit }); }
    catch (e) { res = { error: e.message }; }
    if (seq === this.pinsSeq) this.renderPins(res);
  },

  renderPins(res) {
    const errors = res.error ? [res.error] : res.errors || [];
    // Errors of a wiring row are shown under that row (step 3): here only how many.
    const rowErrors = errors.filter((e) => /^riga \d+ /.test(e)).length;
    $("rb-pins-errors").replaceChildren(...errors.filter((e) => !/^riga \d+ /.test(e)).map((e) => el("li", null, e)),
      ...(rowErrors ? [el("li", null, (rowErrors === 1 ? "1 errore" : rowErrors + " errori") +
        " nei collegamenti: guarda le righe in rosso qui sotto")] : []));
    const b = res.board;
    if (!b) { $("rb-pins").replaceChildren(); $("rb-pins-board").textContent = ""; $("rb-pins-legend").replaceChildren(); return; }
    const pins = res.pins || {};
    const analog = new Map(b.analog_pins.map((p, i) => [p, "A" + i]));
    const pwm = new Set(b.pwm_pins || []);
    const i2c = new Map();
    for (const bus of b.i2c) {
      const wire = bus.wire ? "Wire" + bus.wire : "Wire";
      for (const [p, what] of [[bus.sda, "SDA"], [bus.scl, "SCL"]]) if (!i2c.has(p)) i2c.set(p, [what, wire]);
    }
    const all = [...new Set([...Array(b.digital_pins).keys(), ...b.analog_pins])].sort((x, y) => x - y);
    const kinds = new Set();
    $("rb-pins").replaceChildren(...all.map((p) => {
      const use = pins[String(p)];
      const kind = use ? pinKind(use) : null;
      if (kind) kinds.add(kind);
      const marks = [analog.get(p), pwm.has(p) ? "~" : null, i2c.has(p) ? i2c.get(p)[0] : null].filter(Boolean);
      const tip = [`pin ${p}`, analog.has(p) ? analog.get(p) : null, pwm.has(p) ? "PWM" : null,
        i2c.has(p) ? i2c.get(p).join(" di ") : null, use ? "→ " + use : "libero"].filter(Boolean).join(" · ");
      return el("div", { class: "rb-pin" + (kind ? " used pk-" + kind : ""), title: tip },
        el("b", null, String(p)), el("span", { class: "mk" }, marks.join(" ")), el("span", { class: "use" }, use || ""));
    }));
    const used = Object.keys(pins).length;
    $("rb-pins-board").textContent = `${b.title} · ${used} pin usati su ${all.length}`;
    $("rb-pins-legend").replaceChildren(...PIN_KINDS.filter(([k]) => kinds.has(k)).map(([k, text]) =>
      el("span", null, el("i", { class: "sw pk-" + k }), text)));
  },

  async runPreview() {
    const n = (id) => Number($(id).value);
    const body = { config: this.edit, pose: [n("pv-x"), n("pv-y"), n("pv-h")], ball: [n("pv-bx"), n("pv-by")],
      ...env.value("pv-env") };
    const snap = await act(() => api("POST", "/api/omni/preview", body));
    if (snap) { follow(snap); toast("Webots calcola l'anteprima, senza finestra: qualche secondo."); }
  },

  // The result of a preview job: the image with the floor circles, and its numbers.
  async preview(s) {
    if (s.state !== "done" || !s.result) return;
    const { image, info } = s.result;
    const img = await act(() => loadImage(logUrl(image)));
    if (!img) return;
    $("pv-result").classList.remove("hidden");
    const scale = img.width <= 400 ? 2 : 1;
    const ctx = drawScaled($("pv-canvas"), img, img.width, img.height, scale);
    const iso = info.iso || {};
    const colours = { "0.25": "#ff5c5c", "0.5": "#ffd23f", "1": "#3fd2ff", "1.5": "#b28dff" };
    const fontPx = 11 * scale / 2 + 6;
    ctx.lineWidth = 1.5;
    ctx.font = `${fontPx}px system-ui, sans-serif`;
    // From the nearest circle out; labels alternate above and below, so close circles do not
    // write on each other ("1" would come first in the object's own key order).
    const circles = Object.entries(iso).sort((a, b) => Number(a[0]) - Number(b[0]));
    circles.forEach(([d, pts], k) => {
      if (!pts.length) return;
      ctx.strokeStyle = ctx.fillStyle = colours[d] || "#fff";
      ctx.beginPath();
      pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * scale, y * scale) : ctx.moveTo(x * scale, y * scale)));
      ctx.closePath();
      ctx.stroke();
      const up = k % 2 === 0;
      const at = pts.reduce((a, b) => ((up ? b[1] < a[1] : b[1] > a[1]) ? b : a));
      ctx.fillText(`${Math.round(Number(d) * 100)} cm`, at[0] * scale + 4, at[1] * scale + (up ? -4 : fontPx));
    });
    const [cx, cy] = info.center;
    ctx.strokeStyle = "rgba(255,255,255,.7)";
    ctx.setLineDash([4, 4]);
    for (const r of info.ring) { ctx.beginPath(); ctx.arc(cx * scale, cy * scale, r * scale, 0, 2 * Math.PI); ctx.stroke(); }
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.moveTo((cx - 6) * scale, cy * scale); ctx.lineTo((cx + 6) * scale, cy * scale);
    ctx.moveTo(cx * scale, (cy - 6) * scale); ctx.lineTo(cx * scale, (cy + 6) * scale); ctx.stroke();
    const far = info.max_floor_m > 10 ? "fino all'orizzonte" : num(info.max_floor_m, 2) + " m";
    const rows = [
      ["Immagine", `${info.w} × ${info.h} px`],
      ["Centro dello specchio", `${num(cx, 1)}, ${num(cy, 1)} px (spostato di ${num(info.decenter_px, 1)} px)`],
      ["Anello utile", `da ${num(info.ring[0], 1)} a ${num(info.ring[1], 1)} px di raggio`],
      ["Pixel per cm a 1 m", num(info.px_per_cm_1m, 2)],
      ["Vede il pavimento", far],
      ["Fotogrammi al secondo", `${num(info.fps, 1)} (${info.frames} in ${num(info.sim_s, 1)} s simulati)`],
      ["Calcolo", `${num(info.wall_s, 1)} s, ${info.taps} raggi per pixel`],
    ];
    $("pv-numbers").replaceChildren(...rows.map(([k, v]) => el("tr", null, el("td", { class: "muted" }, k), el("td", null, v))));
    $("pv-table").replaceChildren(...(info.floor_table || []).map(([r, cm]) =>
      el("tr", null, el("td", { class: "mono" }, num(r, 1)), el("td", { class: "mono" }, num(cm, 0)))));
  },

  fieldInput(f) {
    const [label, unit, scale, presets] = LABELS[f.name] || [f.name, ""];
    const k = scale || 1;
    const box = el("div", { class: "f" + (f.name in this.edit ? " changed" : ""), title: f.comment || f.name });
    // A second "change" (e.g. on blur) may come after the box was already replaced.
    const rerender = () => { if (box.isConnected) box.replaceWith(this.fieldInput(f)); };
    const show = (v) => (typeof v === "number" ? round(v * k, 6) : v);
    const change = (v) => { this.setValue(f, v); rerender(); };
    let input;
    const v = this.value(f);
    if (f.type === "SFString" && f.choices) {
      input = el("select", { onchange: (e) => { change(e.target.value); this.renderForm(); } },
        f.choices.map((c) => el("option", { value: c, selected: c === v }, CHOICE_LABELS[c] || c)));
    } else if (f.type === "SFBool") {
      input = el("label", { class: "check" }, el("input", { type: "checkbox", checked: v, onchange: (e) => {
        change(e.target.checked);
        if (SHOW_DEPENDS.has(f.name)) this.renderForm();
      } }), "attiva");
    } else if (f.type === "SFColor") {
      input = el("input", { type: "color", value: toHex(v), onchange: (e) => change(fromHex(e.target.value)) });
    } else if (f.type === "MFColor") {
      input = el("div", { class: "colors" },
        v.map((c, i) => el("input", { type: "color", value: toHex(c), onchange: (e) => {
          const list = v.map((x) => x.slice()); list[i] = fromHex(e.target.value); change(list);
        } })),
        el("button", { class: "btn small", onclick: () => change(v.concat([[1, 1, 1]])) }, "+"),
        v.length > 1 ? el("button", { class: "btn small", onclick: () => change(v.slice(0, -1)) }, "−") : null);
    } else if (f.type === "MFString") {
      box.classList.add("wide");
      input = this.linesInput(v, change);
    } else if (f.type === "MFFloat") {
      input = el("input", { type: "text", value: v.map((x) => show(x)).join(", "), onchange: (e) => {
        const parts = e.target.value.split(/[,;\s]+/).filter((x) => x !== "").map((x) => Number(x.replace(",", ".")));
        if (parts.some((x) => !isFinite(x))) { toast(label + ": scrivi numeri separati da virgole", "bad"); rerender(); return; }
        change(parts.map((x) => round(x / k, 9)));
      } });
    } else {
      input = el("input", { type: "number", step: f.type === "SFInt32" ? "1" : "any", value: show(v), onchange: (e) => {
        const x = Number(e.target.value);
        if (e.target.value === "" || !isFinite(x)) { rerender(); return; }
        change(f.type === "SFInt32" ? Math.round(x) : round(x / k, 9));
      } });
    }
    // Screen readers and the browser's own "go to field" need a name on each control.
    const controls = f.type === "MFString" ? [] : input.matches("input, select") ? [input] : [...input.querySelectorAll("input, select")];
    controls.forEach((c, i) => c.setAttribute("aria-label", controls.length > 1 ? label + " " + (i + 1) : label));
    const presetButtons = [];
    if (presets && typeof presets === "object") {
      for (const [name, value] of Object.entries(presets)) {
        presetButtons.push(el("button", { class: "btn small", onclick: () => change(value) }, name));
      }
    } else if (typeof presets === "string" && presets.startsWith("even:")) {
      for (const n of presets.slice(5).split(",").map(Number)) {
        presetButtons.push(el("button", { class: "btn small", title: n + " sensori a distanza uguale",
          onclick: () => change(Array.from({ length: n }, (_, i) => round(i * 360 / n, 6))) }, String(n)));
      }
    }
    const def = f.type === "SFColor" || f.type === "MFColor" ? "" : f.type === "MFString" ? f.default.length + " righe" : f.choices ? CHOICE_LABELS[f.default] || f.default : Array.isArray(f.default)
      ? f.default.map((x) => show(x)).join(", ") : String(show(f.default));
    box.append(...[
      el("div", { class: "lab" }, label, unit ? el("span", { class: "unit" }, unit) : null),
      input,
      presetButtons.length ? el("div", { class: "presets" }, presetButtons) : null,
      el("div", { class: "def" }, def !== "" ? "default: " + (f.type === "SFBool" ? (f.default ? "sì" : "no") : def) : "",
        f.name in this.compFields ? el("span", { class: "muted" }, this.compFields[f.name][1] === "pezzi" ? " · dalla distinta dei pezzi"
          : " · dal componente " + this.slots()[this.compFields[f.name][1]]) : null,
        f.name in this.edit ? el("button", { class: "reset", onclick: () => change(this.base(f)) }, "ripristina") : null),
    ].filter(Boolean));
    if (f.name in this.compFields && this.compFields[f.name][1] === "pezzi") {  // computed: robots.check_config refuses it by hand
      for (const i of box.querySelectorAll("input, button")) i.disabled = true;
    }
    return box;
  },

  // The wiring (IcaroRobot field `wiring`, docs/TEENSY_VIRTUALE.md §3.2): one device per row;
  // the server checks the rows (robots.wiring_problems) and each error goes under its row.
  linesInput(v, change) {
    const rows = v.map((line, i) => el("div", { class: "line-row" },
      el("input", { type: "text", class: "mono", value: line, spellcheck: "false", "aria-label": "riga " + (i + 1),
        onchange: (e) => { const list = v.slice(); list[i] = e.target.value.trim(); change(list); } }),
      el("button", { class: "btn small", title: "Togli la riga", onclick: () => change(v.filter((_, k) => k !== i)) }, "−"),
      el("div", { class: "line-err bad-text small" })));
    const other = el("ul", { class: "errors" });
    const status = el("div", { class: "small muted" });
    this.checkLines(v, rows, other, status);
    return el("div", { class: "lines" }, rows,
      el("div", { class: "presets" }, this.addDevice(v, change), el("button", { class: "btn small", onclick: () => change(v.concat([""])) }, "+ riga"), status),
      other);
  },

  // "+ Dispositivo": the line of a device ready to use, with the next number and free pins.
  addDevice(v, change) {
    const chips = (this.comps ? this.comps.components : []).filter((c) => !c.errore && c.tipo === "dispositivo_i2c");
    const next = (kind) => {
      const used = new Set();
      for (const line of v) {
        const m = new RegExp(`^\\s*${kind}\\s+(\\d+)(?:\\s*-\\s*(\\d+))?\\s*=`, "i").exec(line);
        if (m) for (let k = +m[1]; k <= +(m[2] || m[1]) && k < 64; k++) used.add(k);
      }
      let n = 0;
      while (used.has(n)) n++;
      return `${kind} ${n}`;
    };
    const devices = {
      switch: ["Interruttore", "any", (p) => `${next("switch")} = ${p}`],
      push: ["Pulsante", "any", (p) => `${next("push")} = ${p}`],
      pot: ["Potenziometro", "analog", (p) => `${next("pot")} = ${p} value=0.5`],
      strip: ["Striscia di LED (WS2812)", "any", (p) => `${next("strip")} = ${p} count=8`],
      display: ["Display OLED SSD1306", null, () => "display = ssd1306 i2c=0x3c"],
    };
    for (const c of chips) devices["chip:" + c.id] = [c.nome || c.id, null, () => `sensor = ${c.id} i2c=${c.parametri.indirizzo}`];
    const option = ([key, [label]]) => el("option", { value: key }, label);
    const all = Object.entries(devices), isChip = ([k]) => k.startsWith("chip:");
    const select = el("select", { class: "add-device", "aria-label": "Aggiungi un dispositivo ai collegamenti" },
      el("option", { value: "" }, "+ Dispositivo…"),
      el("optgroup", { label: "Comandi, display e LED" }, all.filter((d) => !isChip(d)).map(option)),
      chips.length ? el("optgroup", { label: "Sensori I2C (componenti)" }, all.filter(isChip).map(option)) : null,
      el("option", { value: "new" }, "Nuovo sensore I2C dal datasheet…"));
    select.addEventListener("change", async () => {
      const key = select.value;
      select.value = "";
      if (key === "new") return compEditor.open({ tipo: "dispositivo_i2c" });
      const [label, need, line] = devices[key];
      let pin = null;
      if (need) {
        const res = await act(() => api("POST", "/api/robot/wiring", { lines: v, config: this.edit }));
        if (!res) return;
        const taken = new Set(res.pins), analog = res.board.analog_pins;
        const i2c = new Set(res.board.i2c.flatMap((b) => [b.sda, b.scl]));
        // Not the first pins of the I2C buses nor an analog one, while there are others.
        const free = (need === "analog" ? analog : [...Array(res.board.digital_pins).keys()]).filter((p) => !taken.has(p));
        if (!free.length) {
          return toast(`${label}: sulla ${res.board.title} non c'è più un pin ${need === "analog" ? "analogico " : ""}libero. Togli o sposta un altro dispositivo`, "bad");
        }
        pin = need === "analog" ? free.find((p) => !i2c.has(p)) ?? free[0]
          : free.find((p) => p > 1 && !i2c.has(p) && !analog.includes(p)) ?? free.find((p) => p > 1) ?? free[0];
      }
      change(v.concat([line(pin)]));
      toast(`Aggiunto: ${label}` + (pin === null ? "" : ` sul pin ${pin}`) + (key.startsWith("chip:") ? ". Lo sketch lo legge con Wire" : ". Lo trovi nel Campo di prova"), "ok");
    });
    return select;
  },

  async checkLines(v, rows, other, status) {
    const res = await act(() => api("POST", "/api/robot/wiring", { lines: v, config: this.edit }));
    if (!res) return;
    for (const w of res.warnings || []) other.append(el("li", { class: "warn" }, w));
    const byRow = new Map();
    for (const e of res.errors) {
      const m = /^riga (\d+) \((.*?)\): (.*)$/.exec(e);
      const row = m && rows[Number(m[1]) - 1];
      if (row) {
        if (!byRow.has(row)) byRow.set(row, []);
        byRow.get(row).push(m[3]);
      } else {
        other.append(el("li", null, e));
      }
    }
    // Many errors on one row (e.g. 16 pins missing on a smaller board): the first two and a count.
    for (const [row, list] of byRow) {
      row.classList.add("bad");
      const shown = list.length > 3 ? list.slice(0, 2) : list;
      row.querySelector(".line-err").append(...shown.map((t) => el("div", null, t)),
        list.length > shown.length ? el("div", { title: list.join("\n") }, `e altri ${list.length - shown.length} errori`) : "");
    }
    const n = res.errors.length;
    status.textContent = n ? (n === 1 ? "1 errore" : n + " errori") + ": lo sketch non vedrà quei dispositivi"
      : "Collegamenti corretti per la " + res.board.title;
    status.className = "small " + (res.errors.length ? "bad-text" : "muted");
  },

  // The project moved to another robot: the Costruttore too, unless it has something to save.
  follow(name) {
    if (name === this.selected) return;
    if (!this.fields) store.set("robot", name);
    else if (!this.dirty()) this.select(name);
  },

  async save() {
    const name = $("robot-name").value.trim();
    if (!name) { toast("Scrivi un nome per salvare (es. robot_2026)", "bad"); $("robot-name").focus(); return; }
    if (name === "standard") { toast("«standard» è il robot di default: salva con un altro nome", "bad"); $("robot-name").focus(); return; }
    const res = await act(() => api("POST", "/api/robot/save", { name, config: this.edit }));
    if (!res) return;
    // The project's robot saved with a new name: the project goes on with that one.
    const adopt = name !== this.selected && this.selected === $("project-robot").value;
    this.saved = res.config;
    await refresh();
    await this.select(name);
    if (adopt) project.chooseRobot(name);
    toast("Salvato " + name + (adopt ? ": ora è il robot del progetto" : ""), "ok");
  },

  async remove() {
    if (this.selected === "standard" || !confirm("Eliminare la configurazione " + this.selected + "?")) return;
    const res = await act(() => api("POST", "/api/robot/delete", { name: this.selected }));
    if (!res) return;
    toast("Eliminata " + this.selected);
    this.edit = this.saved;  // nothing left to lose
    await refresh();
    await this.select("standard");
  },

  async check() {
    const snap = await act(() => api("POST", "/api/robot/check", { config: this.edit }));
    if (snap) { follow(snap); $("rules").classList.add("hidden"); }
  },

  rules(s) {
    const r = s.result;
    if (!r) return;
    const bad = (word) => r.problems.some((p) => p.includes(word));
    const tile = (title, value, word) => el("div", { class: "m " + (value === null ? "" : bad(word) ? "bad" : "ok") },
      el("span", { class: "small muted" }, title), el("b", null, value === null ? "—" : value), bad(word) ? "fuori regola" : "ok");
    $("rules").replaceChildren(
      tile("Diametro", r.diameter === null ? null : num(r.diameter * 100, 1) + " cm", "diameter"),
      tile("Altezza", r.height === null ? null : num(r.height * 100, 1) + " cm", "height"),
      tile("Massa", r.mass === null ? null : num(r.mass, 3) + " kg", "mass"),
      tile("Zona di cattura", r.capture == null ? null : num(r.capture * 1000, 1) + " mm", "capture"));
    $("rules").classList.remove("hidden");
    $("rules-problems").replaceChildren(...r.problems.map((p) => el("li", null, p)),
      ...(r.warnings || []).map((w) => el("li", { class: "warn" }, w)));
    toast(r.ok ? "Il robot rispetta il regolamento" : "Il robot non rispetta il regolamento", r.ok ? "ok" : "bad");
  },
};

// ---- Componente elettronico: nuovo, modifica, duplica (scripts/components.py) -------------

// How the component form calls the values of a choice parameter.
const COMP_CHOICES = { no: "no", si: "sì", pwm_dir: "PWM + direzione (un pin PWM e uno DIR)", in1_in2: "IN1 / IN2 (due pin PWM)",
  8: "8 canali (s0-s2)", 16: "16 canali (s0-s3)" };

// "+ nuovo …" under an empty slot, with the right article.
const NEW_COMPONENT = { microcontrollore: "nuovo microcontrollore", solenoide: "nuovo solenoide", motore: "nuovo motoriduttore",
  driver_motori: "nuova scheda driver", multiplexer: "nuova scheda multiplexer", sensore_ir: "nuovo sensore IR",
  sensore_linea: "nuovo sensore di linea", ultrasuoni: "nuovo sensore a ultrasuoni", imu: "nuova IMU",
  batteria: "nuova batteria", ruota: "nuova ruota", dispositivo_i2c: "nuovo dispositivo I2C" };
// The slots of components.SLOTS in the Costruttore, by group.
const SLOT_GROUPS = {
  "Scheda ed elettronica": ["microcontrollore", "driver_motori", "multiplexer", "batteria"],
  "Movimento e tiro": ["motori", "ruote", "kicker", "dribbler"],
  "Sensori": ["sensori_ir", "sensori_linea", "ultrasuoni", "imu"],
};

// ---- Palestra (fase 40): a situation drawn on the field, tried many times (scripts/scenarios.py) --
// Autotuning (fase 42, scripts/tune.py): which numbers of a sketch may change, the search, its winner.
const TUNE_SIZES = { veloce: [8, 6, 30], normale: [16, 6, 40], fondo: [32, 10, 100] };  // candidates, tries, final tries

const tuneCard = {
  info: null,      // GET /api/regola of the sketch chosen
  picked: {},      // {name: [min, max] as written} of the numbers ticked

  init() {
    $("tn-run").dataset.act = "1";
    $("tn-run").addEventListener("click", () => this.run());
    $("tn-sketch").addEventListener("change", () => { store.set("tn-sketch", $("tn-sketch").value); this.load(); });
    $("tn-parallel").value = store.get("tn-parallel", "2");
    $("tn-parallel").addEventListener("change", () => store.set("tn-parallel", $("tn-parallel").value));
    const size = $("tn-size"), pick = (v) => { for (const b of size.querySelectorAll("button")) b.classList.toggle("on", b.dataset.v === v); };
    pick(store.get("tn-size", "normale") in TUNE_SIZES ? store.get("tn-size", "normale") : "normale");
    size.addEventListener("click", (e) => {
      const v = e.target.dataset.v;
      if (!v) return;
      pick(v);
      store.set("tn-size", v);
      this.cost();
    });
  },

  // Palestra opened: the sketches and situations may have changed.
  open() {
    const names = (STATUS ? STATUS.sketches : []).map((s) => s.name);
    const want = store.get("tn-sketch", store.get("project", ""));
    $("tn-sketch").replaceChildren(...names.map((n) => el("option", { value: n }, n)));
    $("tn-sketch").value = names.includes(want) ? want : names[0] || "";
    this.exams();
    return this.load();
  },

  exams() {
    const list = drillTab.info ? drillTab.info.situazioni.filter((s) => !s.errore) : [];
    const on = store.get("tn-on", [drillTab.name || (list[0] || {}).nome]);  // one alone at first: each makes the search longer
    $("tn-exams").replaceChildren(...list.map((s) => el("label", { class: "check", title: s.descrizione },
      el("input", { type: "checkbox", value: s.nome, checked: on.includes(s.nome), onchange: () => {
        store.set("tn-on", this.chosen());
        this.cost();
      } }), el("span", null, s.nome.replace(/_/g, " ")))));
    this.cost();
  },

  async load() {
    const name = $("tn-sketch").value;
    if (!name) return;
    const res = await act(() => api("GET", "/api/regola?sketch=" + encodeURIComponent(name)));
    if (!res || $("tn-sketch").value !== name) return;
    if (!this.info || this.info.sketch !== name) this.picked = Object.fromEntries(res.costanti.filter((r) => r.min !== null && r.min !== undefined && !r.errore).map((r) => [r.nome, [r.da, r.a]]));
    this.info = res;
    const known = res.costanti.filter((r) => r.valore !== undefined && !r.doppio);
    for (const n of Object.keys(this.picked)) if (!known.some((r) => r.nome === n)) delete this.picked[n];
    const first = known.filter((r) => r.dichiarato), others = known.filter((r) => !r.dichiarato);
    const wrong = res.costanti.filter((r) => r.dichiarato && r.errore);
    $("tn-params").replaceChildren(...first.map((r) => this.param(r)),
      ...wrong.map((r) => el("p", { class: "small muted" }, `${r.file}, riga ${r.riga}: ${r.errore}`)),
      ...(first.length ? [] : [el("p", { class: "muted small" }, known.length ? "Scegline qualcuno qui sotto, con il minimo e il massimo da provare."
        : "Questo sketch non ha numeri con un nome: scrivili come const float NOME = 0.5f; e tornano qui.")]));
    $("tn-more").classList.toggle("hidden", !others.length);
    $("tn-more").open = $("tn-more").open || !first.length;
    $("tn-more-title").textContent = `${first.length ? "Altri numeri" : "I numeri"} dello sketch (${others.length})`;
    $("tn-others").replaceChildren(...others.map((r) => this.param(r)));
    this.cost();
    this.past();
  },

  param(r) {
    const range = this.picked[r.nome] || [r.da, r.a];
    const text = (v) => String(v).replace(".", ",");
    const box = (i, label) => el("input", { type: "text", inputmode: "decimal", value: text(range[i]), "aria-label": `${label} di ${r.nome}`,
      oninput: (e) => {
        range[i] = e.target.value;
        if (!tick.checked) { tick.checked = true; this.picked[r.nome] = range; this.cost(); }
      } });
    const tick = el("input", { type: "checkbox", checked: r.nome in this.picked, onchange: () => {
      if (tick.checked) this.picked[r.nome] = range; else delete this.picked[r.nome];
      this.cost();
    } });
    return el("div", { class: "tn-param", title: `${r.file}, riga ${r.riga}` },
      el("label", { class: "check" }, tick, el("span", null, r.nome, el("span", { class: "muted" }, " = " + text(r.valore)))),
      box(0, "Minimo"), el("span", { class: "muted small" }, "–"), box(1, "Massimo"));
  },

  size() { return TUNE_SIZES[$("tn-size").querySelector("button.on").dataset.v]; },
  chosen() { return [...$("tn-exams").querySelectorAll("input:checked")].map((i) => i.value); },

  // How many tries the search asks for (tune.rounds()).
  cost() {
    const [n, tries, final] = this.size(), exams = this.chosen().length, params = Object.keys(this.picked).length;
    let who = n, each = tries, total = 2 * final;
    for (;;) {
      total += (who + 1) * each;
      if (who <= 2) break;
      who = Math.max(2, Math.ceil(who / 3));
      each = Math.min(2 * each, 50);
    }
    $("tn-cost").textContent = !params ? "Scegli almeno un numero." : !exams ? "Scegli almeno una situazione."
      : `${n} versioni, circa ${num(total * exams, 0)} prove in tutto` + this.howLong(total * exams) + "." + (params > 3 ? " Con tanti numeri insieme conviene «A fondo»." : "");
  },

  // From the speed of the last search on this computer.
  howLong(tries) {
    const t = ((this.info || {}).ricerche || []).find((r) => r.fatte >= 20 && r.secondi);
    return t ? `: su questo computer ${Math.max(1, Math.round(tries * t.secondi / t.fatte / 60))} min o giù di lì` : "";
  },

  async run() {
    const parametri = {};
    for (const [n, range] of Object.entries(this.picked)) {
      const [lo, hi] = range.map((v) => (String(v).trim() === "" ? NaN : Number(String(v).replace(",", "."))));
      if (!isFinite(lo) || !isFinite(hi)) return toast(`${n}: minimo e massimo devono essere numeri`, "bad");
      parametri[n] = [lo, hi];
    }
    const [candidati, prove, finale] = this.size();
    this.follow(await act(() => api("POST", "/api/regola/avvia", { sketch: $("tn-sketch").value, parametri, situazioni: this.chosen(),
      candidati, prove, finale, insieme: Number($("tn-parallel").value), blu: $("dr-blue").value, robot: $("dr-robot").value })));
  },

  async resume(id) { this.follow(await act(() => api("POST", "/api/regola/avvia", { riprendi: id, insieme: Number($("tn-parallel").value) }))); },

  follow(snap) {
    if (!snap) return;
    $("tn-results").replaceChildren(el("p", { class: "muted" }, "Preparo la copia di prova e la compilo…"));
    follow(snap);
  },

  // A search, running or over (tune.view()).
  show(t, running) {
    const best = t.migliore, last = t.giri[t.giri.length - 1];
    const lead = best ? best.valori : last ? (t.candidati[(last.ordine.find((o) => o.candidato) || {}).candidato] || null) : null;
    const share = t.chieste ? t.fatte / t.chieste : 0, good = best && ["meglio", "veloce"].includes(best.verdetto);
    const text = (v) => String(v).replace(".", ",");
    const parts = [];
    if (running) {
      parts.push(el("h3", null, `Cerco i valori di ${t.sketch}`), el("div", { class: "tn-bar", role: "progressbar", "aria-label": "Prove fatte", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(100 * share)) }, el("i", { style: `width:${100 * share}%` })),
        el("p", { class: "muted small" }, (t.fase ? `${t.fase} · ${t.fatte} prove su ${t.chieste}` : "Preparo la copia di prova: compilarla prende circa mezzo minuto") + (t.mancano ? ` · ${t.mancano < 90 ? "circa 1 min" : `circa ${Math.round(t.mancano / 60)} min`} alla fine` : "")));
    } else if (t.stato === "finita") {
      parts.push(el("p", { class: "verdict " + (good ? "a" : "more") }, t.testo + "."));
    } else {
      parts.push(el("p", null, `Ricerca su ${t.sketch} fermata a ${t.fatte} prove su ${t.chieste}. `), el("button", { class: "btn", "data-act": "1", disabled: job.polling && running, onclick: () => this.resume(t.id) }, "Riprendi da qui"));
    }
    if (lead && !t.inutile) {
      parts.push(el("h3", null, best ? "I valori trovati" : "I migliori finora"), ...t.parametri.map((p) => {
        const at = (v) => `left:${100 * (v - p.min) / (p.max - p.min)}%`;
        return el("div", { class: "tn-value" }, el("span", { class: "mono" }, p.nome), el("span", null, el("span", { class: "muted" }, text(p.valore) + " → "), el("b", null, text(lead[p.nome]))),
          el("div", { class: "tn-range", title: `da ${text(p.min)} a ${text(p.max)}` }, el("i", { style: at(p.valore) }), el("i", { class: "now", style: at(lead[p.nome]) })));
      }));
    }
    if (best) {
      parts.push(el("table", { class: "compact" }, el("thead", null, el("tr", null, el("th", null, "Prove mai viste"), el("th", null, "Prima"), el("th", null, "Con i valori nuovi"))),
        el("tbody", null, Object.entries(best.per_situazione).map(([n, r]) => el("tr", null, el("td", null, n.replace(/_/g, " ")),
          el("td", null, `${r.originale.riuscite} su ${r.originale.n}`), el("td", null, `${r.nuovo.riuscite} su ${r.nuovo.n}`))))));
      const name = el("input", { type: "text", value: this.freeName(t.sketch), maxlength: "31", spellcheck: "false", "aria-label": "Nome dello sketch nuovo" });
      const save = el("button", { class: "btn" + (good ? " strong" : ""), onclick: () => this.save(t.id, name.value.trim()) }, "Crea lo sketch");
      name.addEventListener("keydown", (e) => enterOnce(e, () => save.click()));
      parts.push(el("div", { class: "row dr-save" }, el("label", { class: "field" }, el("span", null, "Sketch nuovo con questi valori"), name), save));
    }
    $("tn-results").replaceChildren(...parts);
  },

  freeName(sketch) {
    if (this.info && this.info.sketch === sketch) return this.info.nome;
    return (sketch.slice(0, 22) + "_regolato");
  },

  async save(id, nome) {
    const res = await act(() => api("POST", "/api/regola/crea", { id, nome }));
    if (!res) return;
    toast(`Creato ${res.sketch}: compilalo e mettilo in campo dalla sezione Codice`, "ok");
    await refresh();
    this.open();
  },

  finished(s) {
    if (s.tune) this.show(s.tune, false); else $("tn-results").replaceChildren();
    this.load();
  },

  past() {
    const list = this.info.ricerche;
    if (!list.length) {
      if (!$("tn-results").childNodes.length) $("tn-results").replaceChildren(el("p", { class: "muted" }, "Qui compaiono i valori trovati, prima e dopo, e il pulsante per farne uno sketch nuovo."));
      $("tn-past").replaceChildren();
      return;
    }
    const said = (t) => (t.stato !== "finita" ? `fermata a ${t.fatte} su ${t.chieste}` : t.inutile ? "parametri senza effetto"
      : { meglio: "migliore", veloce: "più veloce", peggio: "peggiore", incerto: "nessuna differenza sicura" }[t.migliore.verdetto]);
    $("tn-past").replaceChildren(el("h3", null, "Ultime ricerche"), el("ul", { class: "tn-list" }, list.map((t) => el("li", null,
      el("b", null, t.sketch), el("span", { class: "muted small" }, t.parametri.map((p) => p.nome).join(", ")), el("span", { class: "spacer" }),
      el("span", { class: "small" }, said(t)), el("button", { class: "btn small", onclick: () => this.show(t, false) }, "Apri")))));
  },
};

const drillTab = {
  info: null,      // GET /api/situazioni
  name: "",        // the saved situation shown, "" for a new one
  s: null,         // the situation being edited
  drag: null,

  init() {
    $("dr-run").dataset.act = "1";
    $("dr-run").addEventListener("click", () => this.run(false));
    $("dr-all").dataset.act = "1";
    $("dr-all").addEventListener("click", () => this.run(true));
    $("dr-new").addEventListener("click", () => this.open("", this.blank()));
    $("dr-save").addEventListener("click", () => this.save());
    $("dr-name").addEventListener("keydown", (e) => enterOnce(e, () => this.save()));
    $("dr-delete").addEventListener("click", () => this.remove());
    $("rp-train").addEventListener("click", () => this.fromReplay());
    for (const id of ["dr-sketch", "dr-against", "dr-blue", "dr-robot", "dr-tries"]) $(id).addEventListener("change", () => store.set(id, $(id).value));
    if (store.get("dr-tries", null)) $("dr-tries").value = store.get("dr-tries");
    const field = (id, set) => $(id).addEventListener("input", () => { set($(id)); this.changed(); });
    field("dr-goal", (n) => { this.s.obiettivo = n.value; });
    field("dr-time", (n) => { this.s.tempo = Number(n.value); });
    field("dr-var", (n) => { this.s.variazione.posizione = Number(n.value) / 100; });
    field("dr-turn", (n) => { this.s.variazione.direzione = Number(n.value); });
    field("dr-text", (n) => { this.s.descrizione = n.value; });
    const svg = $("dr-pitch");
    svg.addEventListener("pointerdown", (e) => {
      const node = e.target.closest("[data-grab]");
      if (!node) return;
      this.drag = node.dataset.grab;
      svg.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    svg.addEventListener("pointermove", (e) => this.drag && this.move(e));
    for (const end of ["pointerup", "pointercancel"]) svg.addEventListener(end, () => { this.drag = null; });
    // From the keyboard: arrows move what has the focus by a centimetre.
    svg.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: [-0.01, 0], ArrowRight: [0.01, 0], ArrowUp: [0, 0.01], ArrowDown: [0, -0.01] }[e.key];
      const what = e.target.dataset && e.target.dataset.grab;
      if (!step || !what || what.includes(":")) return;
      e.preventDefault();
      const p = what === "palla" ? this.s.palla : this.s.robot[what];
      this.put(what, p.x + step[0], p.y + step[1]);
      svg.querySelector(`[data-grab="${what}"]`).focus();
    });
  },

  blank() {
    return { descrizione: "", obiettivo: "gol", tempo: 8, palla: { x: 0.3, y: 0, vx: 0, vy: 0 },
      robot: { Y1: { x: -0.2, y: 0, direzione: 0, fermo: false } }, variazione: { posizione: 0.03, direzione: 10, velocita: 0.1 } };
  },

  async show() {
    this.selects(STATUS);
    if (!this.info) await this.load(this.name || store.get("dr-open", ""));
    else this.draw();
    tuneCard.open();
  },

  // The saved situations; opens `name`, or the first one if nothing is open.
  async load(name) {
    const res = await act(() => api("GET", "/api/situazioni"));
    if (!res) return;
    this.info = res;
    $("dr-goal").replaceChildren(...Object.entries(res.obiettivi).map(([k, v]) => el("option", { value: k }, v)));
    const good = res.situazioni.filter((s) => !s.errore);
    const found = good.find((s) => s.nome === name) || (this.s ? null : good[0]);
    if (found) this.open(found.nome, found); else if (!this.s) this.open("", this.blank()); else this.render();
  },

  selects(st) {
    if (!st) return;
    const names = st.sketches.map((s) => s.name);
    const fill = (id, list, fallback, none) => {
      const saved = store.get(id, fallback), all = none ? [["", none]].concat(list.map((n) => [n, n])) : list.map((n) => [n, n]);
      $(id).replaceChildren(...all.map(([v, t]) => el("option", { value: v }, t)));
      $(id).value = all.some(([v]) => v === saved) ? saved : all.some(([v]) => v === fallback) ? fallback : (all[0] || [""])[0];
    };
    fill("dr-sketch", names, store.get("sketch", "esempio_attaccante"));
    fill("dr-against", names, "", "nessuno");
    fill("dr-blue", names, "esempio_portiere");
    fill("dr-robot", st.robots, "standard");
  },

  open(name, s) {
    const { nome, ...data } = JSON.parse(JSON.stringify(s));
    this.name = name;
    this.s = data;
    if (name) store.set("dr-open", name);
    this.render();
  },

  render() {
    const s = this.s;
    $("dr-list").replaceChildren(...this.info.situazioni.map((x) => el("button", {
      class: "btn small" + (x.nome === this.name ? " dr-sel" : ""), "aria-pressed": String(x.nome === this.name), title: x.errore || x.descrizione,
      onclick: () => x.errore ? toast(x.errore, "bad") : this.open(x.nome, x) }, x.nome.replace(/_/g, " "), x.errore ? " ⚠" : "")));
    $("dr-goal").value = s.obiettivo;
    $("dr-time").value = s.tempo;
    $("dr-var").value = round(100 * s.variazione.posizione, 4);
    $("dr-turn").value = s.variazione.direzione;
    $("dr-text").value = s.descrizione;
    $("dr-name").value = this.name;
    $("dr-delete").disabled = !this.name;
    this.changed();
  },

  changed() {
    this.robots();
    this.draw();
    clearTimeout(this.timer);
    this.timer = setTimeout(async () => {
      try {
        const res = await api("POST", "/api/situazioni/controlla", { situazione: this.s });
        showProblems("dr-error", res.ok ? [] : [["Così non si può provare", res.errore]]);
      } catch (e) { /* the run says it */ }
    }, 200);
  },

  // One line per robot: in play or not, still, its numbers.
  robots() {
    const spots = { Y1: [-0.2, 0], Y2: [-0.8, 0.3], B1: [0.7, 0], B2: [0.5, 0.5] };
    const rows = Object.keys(spots).map((n) => {
      const r = this.s.robot[n];
      return el("div", { class: "dr-robot" },
        el("label", { class: "check" }, el("input", { type: "checkbox", checked: !!r, onchange: (e) => {
          if (e.target.checked) this.s.robot[n] = { x: spots[n][0], y: spots[n][1], direzione: n[0] === "Y" ? 0 : 180, fermo: false };
          else delete this.s.robot[n];
          this.changed();
        } }), " " + robotName(n)),
        r ? el("label", { class: "check muted" }, el("input", { type: "checkbox", checked: !!r.fermo, onchange: (e) => { r.fermo = e.target.checked; this.changed(); } }), " fermo (ostacolo)") : null,
        r ? el("span", { class: "muted small dr-at" }, `${num(Math.round(100 * r.x) || 0, 0)}, ${num(Math.round(100 * r.y) || 0, 0)} cm · ${num(Math.round(r.direzione) || 0, 0)}°`) : null);
    });
    $("dr-robots").replaceChildren(...rows);
  },

  draw() {
    const g = STATUS && STATUS.field, s = this.s, svg = $("dr-pitch");
    if (!g || !s) return;
    const m = 0.06;
    svg.setAttribute("viewBox", `${-g.hx - m} ${-g.hy - m} ${2 * (g.hx + m)} ${2 * (g.hy + m)}`);
    const goal = (side) => svgEl("rect", { class: "goal " + (side < 0 ? "yellow" : "blue"), x: side < 0 ? -g.goal_back : g.goal_mouth,
      y: -g.goal_half_w, width: g.goal_back - g.goal_mouth, height: 2 * g.goal_half_w });
    const focused = document.activeElement && svg.contains(document.activeElement) ? document.activeElement.dataset.grab : null;
    const nodes = [svgEl("rect", { class: "carpet", x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy }),
      svgEl("image", { href: "/field.png", x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy, preserveAspectRatio: "none" }),
      goal(-1), goal(1), svgEl("rect", { class: "walls", x: -g.hx, y: -g.hy, width: 2 * g.hx, height: 2 * g.hy })];
    for (const [n, r] of Object.entries(s.robot)) {
      const a = r.direzione * Math.PI / 180, R = 0.1085, far = 0.19;
      const grp = svgEl("g", { class: `robot ${n[0] === "Y" ? "yellow" : "blue"}${r.fermo ? " out" : ""}`, transform: `translate(${r.x} ${-r.y})` });
      const body = svgEl("g", { transform: `rotate(${-r.direzione})` });
      body.append(svgEl("polygon", { class: "body", points: prism(R) }));
      const label = svgEl("text", { class: "num" });
      label.textContent = n.slice(1);
      grp.append(body, svgEl("circle", { class: "disc", r: 0.36 * R }), label,
        svgEl("circle", { class: "dr-hit", r: R, "data-grab": n, tabindex: 0, role: "button", "aria-label": robotName(n) + ": trascina, o frecce" }),
        svgEl("line", { class: "dr-line", x1: 0.8 * R * Math.cos(a), y1: -0.8 * R * Math.sin(a), x2: far * Math.cos(a), y2: -far * Math.sin(a) }),
        svgEl("circle", { class: "dr-handle", cx: far * Math.cos(a), cy: -far * Math.sin(a), r: 0.026, "data-grab": n + ":gira" }));
      nodes.push(grp);
    }
    const b = s.palla, k = 0.2;  // a metre per second is drawn 20 cm long
    const tip = Math.hypot(b.vx, b.vy) > 0.01 ? [b.x + k * b.vx, b.y + k * b.vy] : [b.x + 0.075, b.y + 0.075];
    nodes.push(svgEl("line", { class: "dr-line ball", x1: b.x, y1: -b.y, x2: tip[0], y2: -tip[1] }),
      svgEl("circle", { class: "dr-ball", cx: b.x, cy: -b.y, r: 0.03, "data-grab": "palla", tabindex: 0, role: "button", "aria-label": "Palla: trascina, o frecce" }),
      svgEl("circle", { class: "dr-handle ball", cx: tip[0], cy: -tip[1], r: 0.02, "data-grab": "palla:tira" }));
    svg.replaceChildren(...nodes);
    if (focused) { const n = svg.querySelector(`[data-grab="${focused}"]`); if (n) n.focus(); }
  },

  put(what, x, y) {
    const g = STATUS.field, room = (what === "palla" ? g.ball_r : 0.11) + 0.001;  // within the limits of drill.check after rounding
    const inside = (v, top) => round(Math.max(room - top, Math.min(top - room, v)), 4);
    Object.assign(what === "palla" ? this.s.palla : this.s.robot[what], { x: inside(x, g.hx), y: inside(y, g.hy) });
    this.changed();
  },

  move(e) {
    const m = $("dr-pitch").getScreenCTM();
    if (!m) return;
    const at = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse()), x = at.x, y = -at.y;
    const [what, how] = this.drag.split(":");
    if (!how) return this.put(what, x, y);
    if (how === "gira") {
      const r = this.s.robot[what];
      r.direzione = Math.round(Math.atan2(y - r.y, x - r.x) * 180 / Math.PI);
    } else {
      const b = this.s.palla, vx = (x - b.x) / 0.2, vy = (y - b.y) / 0.2, v = Math.hypot(vx, vy);
      const keep = v < 0.3 ? 0 : Math.min(1, 5 / v);  // on the ball: still
      b.vx = round(vx * keep, 3);
      b.vy = round(vy * keep, 3);
    }
    this.changed();
  },

  // The moment shown by the replay (fase 19) as a new situation.
  fromReplay() {
    const d = replay.data;
    if (!d) return;
    replay.pause();
    const i = Math.max(0, replay.index(replay.t)), s = this.blank();
    s.robot = {};
    for (const n of ["Y1", "Y2", "B1", "B2"]) {
      const r = d.robots[n];
      if (r && !r.out[i]) s.robot[n] = { x: r.x[i], y: r.y[i], direzione: Math.round(r.yaw[i] * 180 / Math.PI), fermo: false };
    }
    const k = Math.min(i + 1, d.t.length - 1), dt = d.t[k] - d.t[i];
    s.palla = { x: d.ball[0][i], y: d.ball[1][i], vx: 0, vy: 0 };
    if (dt > 0) {
      const vx = (d.ball[0][k] - d.ball[0][i]) / dt, vy = (d.ball[1][k] - d.ball[1][i]) / dt;
      if (Math.hypot(vx, vy) < 5) Object.assign(s.palla, { vx: round(vx, 3), vy: round(vy, 3) });  // faster: the referee moved it
    }
    s.descrizione = `Da ${d.id}, ${num(replay.t, 1)} s`;
    this.name = "";
    this.s = s;
    showTab("palestra");
    if (this.info) { this.render(); for (const n of Object.keys(s.robot)) this.put(n, s.robot[n].x, s.robot[n].y); this.put("palla", s.palla.x, s.palla.y); }
  },

  async save() {
    const nome = $("dr-name").value.trim();
    if (!nome) { toast("Scrivi un nome per la situazione", "bad"); $("dr-name").focus(); return; }
    const there = this.info.situazioni.some((x) => x.nome === nome);
    if (there && nome !== this.name && !confirm(`La situazione «${nome}» c'è già: la sostituisco?`)) return;
    const res = await act(() => api("POST", "/api/situazioni/salva", { nome, situazione: this.s, replace: true }));
    if (!res) return;
    toast("Situazione salvata in situazioni/" + nome + ".json", "ok");
    await this.load(nome);
  },

  async remove() {
    if (!this.name || !confirm(`Eliminare la situazione «${this.name}»?`)) return;
    if (!(await act(() => api("POST", "/api/situazioni/elimina", { nome: this.name })))) return;
    this.name = "";
    this.s = null;
    await this.load("");
  },

  async run(tutte) {
    const snap = await act(() => api("POST", "/api/situazioni/prova", { tutte, nome: this.name, situazione: this.s, sketch: $("dr-sketch").value,
      contro: $("dr-against").value, blu: $("dr-blue").value, robot: $("dr-robot").value, prove: Number($("dr-tries").value) }));
    if (snap) { $("dr-results").replaceChildren(el("p", { class: "muted" }, "Compilo e accendo Webots…")); follow(snap); }
  },

  results(all, running) {
    $("dr-results").replaceChildren(...all.giri.map((r) => this.turn(r, running)));
  },

  // The tries of one situation, one block per version of the sketch.
  turn(r, running) {
    const row = (v) => {
      const won = v.prove.filter((p) => p.ok).length, n = v.prove.length, done = v.risultato;
      const dots = Array.from({ length: r.chieste }, (_, i) => {
        const p = v.prove.find((x) => x.try === i + 1);
        return el("i", { class: "dr-dot" + (p ? p.ok ? " ok" : " bad" : ""), title: `Prova ${i + 1}` + (p ? `: ${p.ok ? "riuscita" : "fallita"}, ${DRILL_WHY[p.why] || p.why}, ${num(p.time, 1)} s` : "") });
      });
      const why = {};
      for (const p of v.prove) why[p.why] = (why[p.why] || 0) + 1;
      return el("div", { class: "dr-result" },
        el("div", { class: "dr-head" }, el("b", null, v.sketch), el("span", { class: "dr-score" }, `${won} su ${n}`),
          v.id ? el("button", { class: "btn small", onclick: () => matchTab.review(v.id) }, "Rivedi") : null),
        el("div", { class: "dr-dots" }, dots),
        el("p", { class: "muted small" }, Object.entries(why).sort((a, b) => b[1] - a[1]).map(([k, c]) => `${DRILL_WHY[k] || k} ${c}`).join(" · ")),
        done && done.n ? el("p", { class: "small" }, `Riesce nel ${num(100 * done.quota, 0)}% dei casi (probabile tra ${num(100 * done.da, 0)}% e ${num(100 * done.a, 0)}%)`
          + (done.tempo !== null ? `, di solito in ${num(done.tempo, 1)} s.` : ".")) : null,
        ...(v.problemi || []).map(([who, w]) => el("p", { class: "sb-problems" }, el("b", null, who), ": " + w)));
    };
    const c = r.confronto;
    return el("div", { class: "dr-turn" }, el("h3", null, r.nome.replace(/_/g, " ") + (running && !r.versioni.every((v) => v.risultato) ? " · in corso…" : "")), ...r.versioni.map(row),
      ...(c ? [el("p", { class: "verdict " + (c.verdetto === "incerto" ? "more" : c.verdetto) }, c.testo + ".")] : []));
  },
};

// ---- Parts list of the robot (scripts/parts.py, fase 37): this.edit.pezzi, metres and kg --------
const bomCard = {
  total: null,   // parts.summary() of the server, or {errore}
  picked: -1,

  get parts() { return (robotTab.edit && robotTab.edit.pezzi) || []; },

  init() {
    $("bom-add").addEventListener("click", () => this.add([{ nome: "Pezzo " + (this.parts.length + 1), massa: 0.01, z: 0.03 }]));
    $("bom-comps").addEventListener("click", () => this.addComponents());
    $("bom-csv").addEventListener("click", () => this.csv());
    for (const [id, up] of [["bom-top", false], ["bom-side", true]]) {
      const svg = $(id);
      svg.addEventListener("pointerdown", (e) => {
        const node = e.target.closest("[data-part]");
        if (!node) return;
        this.drag = { i: Number(node.dataset.part), up };
        this.pick(this.drag.i);
        svg.setPointerCapture(e.pointerId);
        e.preventDefault();
      });
      svg.addEventListener("pointermove", (e) => this.drag && this.move(svg, e));
      for (const end of ["pointerup", "pointercancel"]) svg.addEventListener(end, () => {
        if (!this.drag) return;
        this.drag = null;
        this.render();
      });
    }
  },

  // The computed fields leave the hand-written ones (the server refuses both).
  add(rows) {
    const byHand = ["mass", "centerOfMassX", "centerOfMassY", "centerOfMassHeight", "bodyInertia"].filter((k) => k in robotTab.edit);
    if (!this.parts.length && byHand.length) {
      if (!confirm("Con la distinta, massa e baricentro si calcolano dai pezzi: i numeri scritti a mano nella scheda 4 si perdono. Continuo?")) return;
      for (const k of byHand) delete robotTab.edit[k];
    }
    robotTab.edit.pezzi = this.parts.concat(rows);
    this.picked = this.parts.length - 1;
    robotTab.componentsChanged();
  },

  addComponents() {
    const all = (robotTab.comps && robotTab.comps.components) || [];
    const rows = [], missing = [];
    for (const [slot, id] of Object.entries(robotTab.slots())) {
      const c = all.find((x) => x.id === id);
      if (!c || c.errore || this.parts.some((p) => p.nome === (c.nome || id))) continue;
      if (["kicker", "ruote"].includes(slot)) continue;  // already in the robot (wheelMass, kickerMass)
      if (!c.massa) { missing.push(c.nome || id); continue; }
      const row = { nome: c.nome || id, massa: c.massa, z: 0.03 };
      if (c.costo) row.costo = c.costo;
      if (/^https?:/.test(c.datasheet || "")) row.link = c.datasheet;
      if (slot === "motori") Object.assign(row, { ruote: true, x: round(Math.max(0, robotTab.val("wheelDistance") - 0.04), 6), z: robotTab.val("wheelRadius") });
      rows.push(row);
    }
    if (missing.length) toast("Senza massa nel loro file, quindi non aggiunti: " + missing.join(", ") + ". Scrivila con ✎ nella scheda 2.", "bad");
    else if (!rows.length) toast("Nessun componente nuovo da aggiungere: sceglili nella scheda 2.");
    if (rows.length) this.add(rows);
  },

  changed() {
    robotTab.markDirty();
    robotTab.renderExtras();
    this.draw();
  },

  remove(i) {
    const left = this.parts.filter((_, k) => k !== i);
    if (left.length) robotTab.edit.pezzi = left; else delete robotTab.edit.pezzi;
    this.picked = -1;
    robotTab.componentsChanged();
  },

  pick(i) {
    this.picked = i;
    [...$("bom-rows").children].forEach((tr, k) => tr.classList.toggle("sel", k === i));
    this.draw();
  },

  // The rows are built again only when a part comes, goes or was dragged: typing keeps the focus.
  render() {
    const parts = this.parts;
    $("bom-body").classList.toggle("hidden", !parts.length);
    $("bom-csv").disabled = !parts.length;
    const set = (i, key, v) => {
      const p = parts[i] = { ...parts[i], [key]: v };
      if (v === "" || v === false || v === null || (v === 0 && key !== "massa" && key !== "quantita")) delete p[key];
      this.changed();
    };
    const number = (i, key, factor, more, fallback = 0) => el("input", { type: "number", step: "any", ...more,
      value: String(round((parts[i][key] ?? fallback) * factor, 6)), oninput: (e) => set(i, key, round(Number(e.target.value) / factor, 9)) });
    $("bom-rows").replaceChildren(...parts.map((p, i) => {
      const named = (what) => ({ "aria-label": what + " di " + p.nome });
      const size = p.dimensioni ? p.dimensioni.map((v) => round(v * 1000, 5)).join(" × ") : "";
      return el("tr", { class: i === this.picked ? "sel" : "", onfocusin: () => this.picked !== i && this.pick(i) },
        el("td", null, el("input", { type: "text", class: "bom-name", maxlength: "120", value: p.nome, "aria-label": "Nome del pezzo", oninput: (e) => set(i, "nome", e.target.value) })),
        el("td", null, number(i, "massa", 1000, { min: "0", ...named("Massa") })),
        el("td", null, p.ruote ? el("span", { class: "muted" }, String((robotTab.val("wheelAngles") || []).length))
          : el("input", { type: "number", min: "0", step: "1", value: String(p.quantita ?? 1), ...named("Quantità"),
            oninput: (e) => set(i, "quantita", Math.max(0, Math.round(Number(e.target.value)))) })),
        el("td", null, el("input", { type: "checkbox", checked: !!p.ruote, ...named("Uno per ruota"), onchange: (e) => { set(i, "ruote", e.target.checked); this.render(); } })),
        el("td", null, number(i, "x", 1000, named("X"))),
        el("td", null, p.ruote ? el("span", { class: "muted" }, "—") : number(i, "y", 1000, named("Y"))),
        el("td", null, number(i, "z", 1000, { min: "0", ...named("Z") })),
        el("td", null, el("input", { type: "text", class: "bom-size", placeholder: "—", value: size, ...named("Misure"), onchange: (e) => {
          const v = (e.target.value.replace(/,/g, ".").match(/[\d.]+/g) || []).map((x) => round(Number(x) / 1000, 9));
          set(i, "dimensioni", v.length ? v : null);
        } })),
        el("td", null, number(i, "costo", 1, { min: "0", ...named("Costo") })),
        el("td", null, el("input", { type: "url", class: "bom-link", placeholder: "https://…", maxlength: "400", value: p.link || "", ...named("Link"), onchange: (e) => set(i, "link", e.target.value.trim()) })),
        el("td", null, el("button", { class: "btn small", title: "Togli il pezzo", ...named("Togli"), onclick: () => this.remove(i) }, "−")));
    }));
    this.refresh();
  },

  refresh() {
    const t = this.total, bad = t && t.errore;
    showProblems("bom-error", bad ? [["Distinta", t.errore]] : []);
    this.draw();
    if (!t || bad || !this.parts.length) return;
    const c = t.campi, left = t.massimo - c.mass, mm = (v) => num(1000 * v, 0);
    const items = [["Massa totale", num(1000 * c.mass, 0) + " g"], [left < 0 ? "Oltre il limite di" : "Margine sul limite", num(1000 * Math.abs(left), 0) + " g"],
      ["Baricentro da terra", mm(c.centerOfMassHeight) + " mm"], ["Baricentro avanti · sinistra", `${mm(c.centerOfMassX)} · ${mm(c.centerOfMassY)} mm`],
      ["Costo", num(t.costo, 2) + " €"]];
    if (!("mass" in c)) return;
    $("bom-totals").replaceChildren(...items.map(([k, v], i) => el("div", { class: "rb-stat" + (i === 1 && left < 0 ? " bad" : "") }, el("span", null, k), el("b", null, v))));
    $("bom-auto").textContent = "Aggiunti da soli: " + t.da_soli.map((r) => `${r.nome.toLowerCase()} ${r.quantita > 1 ? r.quantita + " × " : ""}${num(1000 * r.massa, 0)} g`).join(", ") + ".";
  },

  // Metres to the drawings: from above (x up, y left) and from the side (x right, z up).
  draw() {
    if (!this.parts.length || !robotTab.fields) return;
    const R = Number(robotTab.val("bodyRadius")) || 0.1, H = Number(robotTab.val("bodyHeight")) || 0.15, E = 1.15 * R;
    const c = this.total && this.total.campi;
    const angles = robotTab.val("wheelAngles") || [];
    const sizeOf = (p) => (p.dimensioni && p.dimensioni.length === 3 ? p.dimensioni : [0.02, 0.02, 0.02]);
    const top = $("bom-top"), side = $("bom-side");
    top.setAttribute("viewBox", `${-E} ${-E} ${2 * E} ${2 * E}`);
    side.setAttribute("viewBox", `${-E} ${-H * 1.08} ${2 * E} ${H * 1.16}`);
    const cls = (i) => "bom-part" + (i === this.picked ? " sel" : "");
    const titled = (node, text) => { node.append(svgEl("title")); node.lastChild.textContent = text; return node; };
    const cross = (x, y) => svgEl("path", { class: "bom-com", d: `M${x - 0.006} ${y}h0.012M${x} ${y - 0.006}v0.012` });
    const above = svgEl("g", { transform: "matrix(0 -1 -1 0 0 0)" });
    above.append(svgEl("circle", { class: "bom-body", r: R }));
    const flank = svgEl("g");
    flank.append(svgEl("rect", { class: "bom-body", x: -R, y: -H, width: 2 * R, height: H }),
      svgEl("path", { class: "bom-floor", d: `M${-E} 0H${E}` }));
    // The big ones first: a plate must not cover the parts on it.
    const volume = (p) => sizeOf(p).reduce((a, v) => a * v, 1);
    const order = this.parts.map((p, i) => [p, i]).sort((a, b) => volume(b[0]) - volume(a[0]));
    order.forEach(([p, i]) => {
      const [l, w, h] = sizeOf(p), x = p.x || 0, y = p.y || 0, z = p.z || 0;
      for (const a of p.ruote ? angles : [0]) {
        above.append(titled(svgEl("rect", { class: cls(i), "data-part": i, x: x - l / 2, y: y * !p.ruote - w / 2, width: l, height: w, transform: `rotate(${a})` }), p.nome));
        const t = a * Math.PI / 180, wide = Math.abs(l * Math.cos(t)) + Math.abs(w * Math.sin(t));
        flank.append(titled(svgEl("rect", { class: cls(i), "data-part": i, x: x * Math.cos(t) - wide / 2, y: -z - h / 2, width: wide, height: h }), p.nome));
      }
    });
    if (c && "mass" in c) { above.append(cross(c.centerOfMassX, c.centerOfMassY)); flank.append(cross(c.centerOfMassX, -c.centerOfMassHeight)); }
    top.replaceChildren(above);
    side.replaceChildren(flank);
  },

  // Dragging, to the millimetre; a part "per ruota" moves along the axles (from above) or in height.
  move(svg, e) {
    const m = svg.getScreenCTM();
    if (!m) return;
    const at = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    const mm = (v, lo, hi) => Math.round(1000 * Math.min(hi, Math.max(lo, v))) / 1000;
    const { i, up } = this.drag, p = { ...this.parts[i] };
    if (up) { p.z = mm(-at.y, 0, 0.25); if (!p.ruote) p.x = mm(at.x, -0.15, 0.15); }
    else if (p.ruote) p.x = mm(Math.hypot(at.x, at.y), 0, 0.15);
    else { p.x = mm(-at.y, -0.15, 0.15); p.y = mm(-at.x, -0.15, 0.15); }
    this.parts[i] = p;
    this.changed();
  },

  csv() {
    const n = (robotTab.val("wheelAngles") || []).length;
    const text = (v) => { v = String(v); return '"' + (/^[=+@-]/.test(v) ? "'" + v : v).replace(/"/g, '""') + '"'; };  // no formulas in Excel
    const it = (v) => String(round(v, 9)).replace(".", ",");
    const rows = this.parts.map((p) => {
      const q = p.ruote ? n : p.quantita ?? 1;
      return [text(p.nome), q, it(1000 * p.massa), it(p.costo || 0), it(q * (p.costo || 0)), text(p.link || "")].join(";");
    });
    const file = new Blob(["\ufeff" + ["Pezzo;Quantità;Massa di uno (g);Costo di uno (€);Costo totale (€);Link", ...rows].join("\r\n") + "\r\n"], { type: "text/csv" });
    const a = el("a", { href: URL.createObjectURL(file), download: `distinta_${robotTab.selected}.csv` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
};

// The registers of an I2C device (components.py "dispositivo_i2c"): one row each, as in the
// table of a datasheet.
const registerTable = {
  build(id, inp, list, changed) {
    const rows = el("div", { class: "rt-rows" });
    const add = (r) => { rows.append(this.row(inp, r, changed)); };
    list.forEach(add);
    return el("div", { id, class: "rt" }, rows,
      el("button", { type: "button", class: "btn small", onclick: () => {
        add({ registro: "", grandezza: inp.quantities[0].name });
        rows.lastChild.querySelector("input").focus();
        changed();
      } }, "+ Registro"));
  },

  row(inp, r, changed) {
    const field = (label, node, cls) => el("label", { class: "rt-f " + (cls || "") }, el("span", null, label), node);
    const text = (key, v, more) => el("input", { type: "text", "data-k": key, value: v === undefined ? "" : String(v), spellcheck: "false", oninput: changed, ...more });
    const what = el("select", { "data-k": "grandezza" }, el("option", { value: "" }, "un valore fisso"),
      inp.quantities.map((q) => el("option", { value: q.name }, q.label + (q.unit ? ` (${q.unit})` : ""))));
    what.value = r.grandezza || "";
    const format = el("select", { "data-k": "formato", onchange: changed }, el("option", { value: "" }, "di base"),
      inp.formats.map((f) => el("option", { value: f }, formatLabel(f))));
    format.value = r.formato || "";
    const rw = el("input", { type: "checkbox", "data-k": "scrivibile", checked: !!r.scrivibile, onchange: changed });
    const row = el("div", { class: "rt-row" },
      field("Registro", text("registro", r.registro, { class: "mono", placeholder: "0x02" }), "rt-reg"),
      field("Nome (facoltativo)", text("nome", r.nome, { maxlength: 60 }), "rt-name"),
      field("Contiene", what, "rt-what"),
      field("Valore", text("valore", r.valore, { inputmode: "decimal", placeholder: "0" }), "rt-value"),
      field("Numero", text("numero", r.numero, { inputmode: "numeric", placeholder: "0" }), "rt-many"),
      field("Formato", format),
      field("Scala", text("scala", r.scala, { inputmode: "decimal", placeholder: "1" }), "rt-measure"),
      field("Zero", text("zero", r.zero, { inputmode: "decimal", placeholder: "0" }), "rt-measure"),
      field("Sposta (bit)", text("sposta", r.sposta, { inputmode: "numeric", placeholder: "0" })),
      field("Scrivibile", rw, "rt-value rt-check"),
      el("button", { type: "button", class: "btn small ghost", title: "Togli questo registro", "aria-label": "Togli questo registro",
        onclick: () => { row.remove(); changed(); } }, "−"));
    const show = () => {
      const q = inp.quantities.find((x) => x.name === what.value);
      row.classList.toggle("fixed", !q);
      row.classList.toggle("many", !!q && q.many);
    };
    what.addEventListener("change", () => { show(); changed(); });
    show();
    return row;
  },

  // {list} as in the file, or {error}; the server checks the rest.
  read(box) {
    const list = [];
    for (const row of box.querySelectorAll(".rt-row")) {
      const get = (k) => row.querySelector(`[data-k="${k}"]`), text = (k) => get(k).value.trim();
      const r = { registro: text("registro") }, fixed = row.classList.contains("fixed");
      if (!r.registro) return { error: "scrivi l'indirizzo di ogni registro, es. 0x02" };
      if (text("nome")) r.nome = text("nome");
      const numbers = fixed ? ["valore"] : ["scala", "zero"].concat(row.classList.contains("many") ? ["numero"] : []);
      if (fixed) r.valore = 0; else r.grandezza = get("grandezza").value;
      for (const k of numbers.concat("sposta")) {
        if (!text(k)) continue;
        const v = Number(text(k).replace(",", "."));
        if (!isFinite(v)) return { error: `${r.registro}, ${k}: serve un numero` };
        r[k] = v;
      }
      if (get("formato").value) r.formato = get("formato").value;
      if (fixed && get("scrivibile").checked) r.scrivibile = true;
      list.push(r);
    }
    return list.length ? { list } : { error: "aggiungi almeno un registro" };
  },
};

// "i16be" -> "16 bit con segno, prima il byte alto".
function formatLabel(f) {
  const [, sign, bits, order] = /^([ui])(\d+)(be|le)?$/.exec(f);
  return `${bits} bit ` + (sign === "i" ? "con segno" : "senza segno") + (order ? order === "be" ? ", prima il byte alto" : ", prima il byte basso" : "");
}

const compEditor = {
  mode: "new",   // "new" or "edit" (the id cannot change: duplicate instead)
  slot: null,    // the robot slot that asked for a new component: it gets it once saved
  seq: 0,
  timer: null,

  init() {
    $("ce-close").addEventListener("click", () => this.close());
    $("ce-cancel").addEventListener("click", () => this.close());
    $("ce-save").addEventListener("click", () => this.save());
    $("ce-export").addEventListener("click", () => this.download());
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("ce-modal").classList.contains("hidden")) { e.stopPropagation(); this.close(); }
    });
    $("ce-modal").addEventListener("mousedown", (e) => { if (e.target === $("ce-modal")) this.close(); });
    $("ce-type").addEventListener("change", () => { this.fillFrom(); this.applyFrom(); });
    $("ce-from").addEventListener("change", () => this.applyFrom());
    $("ce-name").addEventListener("input", () => {
      if (this.mode === "new" && !this.idTouched) $("ce-id").value = this.idFrom($("ce-name").value);
      this.changed();
    });
    $("ce-id").addEventListener("input", () => { this.idTouched = true; this.changed(); });
    for (const id of ["ce-maker", "ce-code", "ce-datasheet", "ce-note", "ce-mass", "ce-cost"]) $(id).addEventListener("input", () => this.changed());
  },

  get comps() { return robotTab.comps; },

  // {id}: edit it; {copy}: a new one with its numbers; {tipo, slot}: a new one for that slot.
  async open(how) {
    if (!this.comps) await robotTab.loadComponents();
    if (!this.comps) return;
    const { types } = this.comps;
    const source = how.id || how.copy ? this.comps.components.find((c) => c.id === (how.id || how.copy)) : null;
    this.mode = how.id ? "edit" : "new";
    this.slot = how.slot || null;
    this.idTouched = !!how.id;
    $("ce-type").replaceChildren(...Object.entries(types).map(([k, label]) => el("option", { value: k }, label)));
    $("ce-type").value = source ? source.tipo : how.tipo || "solenoide";
    $("ce-type").disabled = this.mode === "edit";
    $("ce-id").disabled = this.mode === "edit";
    $("ce-from").parentElement.classList.toggle("hidden", this.mode === "edit");
    $("ce-title").textContent = this.mode === "edit" ? "Modifica " + (source.nome || source.id)
      : source ? "Copia di " + (source.nome || source.id) : "Nuovo componente";
    this.fillFrom();
    const meta = source || {};
    $("ce-name").value = source && !how.id ? (meta.nome || meta.id) + " (copia)" : meta.nome || "";
    $("ce-id").value = how.id ? how.id : source ? this.freeId(source.id + "_copia") : "";
    $("ce-maker").value = meta.produttore || "";
    $("ce-code").value = meta.codice || "";
    $("ce-datasheet").value = meta.datasheet || "";
    $("ce-note").value = meta.note || "";
    $("ce-mass").value = meta.massa ? round(meta.massa * 1000, 6) : "";
    $("ce-cost").value = meta.costo || "";
    this.renderParams(source ? source.parametri : {});
    this.show(true);
    this.changed(true);
  },

  show(on) {
    $("ce-modal").classList.toggle("hidden", !on);
    document.body.classList.toggle("fx-open", on);
    if (on) {
      this.back = document.activeElement;
      (this.mode === "edit" ? $("ce-params").querySelector("input, select") || $("ce-name") : $("ce-name")).focus();
    } else if (this.back && this.back.focus && document.contains(this.back)) this.back.focus();
  },

  close() { clearTimeout(this.timer); this.show(false); },

  kind() { return $("ce-type").value; },

  idFrom(name) {
    let n = name.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    if (n && !/^[a-z]/.test(n)) n = "c_" + n;
    return this.freeId(n.slice(0, 31).replace(/_+$/, ""));
  },

  freeId(base) {
    if (!base) return "";
    const taken = new Set(this.comps.components.map((c) => c.id));
    if (!taken.has(base)) return base;
    for (let k = 2; ; k++) {
      const n = base.slice(0, 31 - String(k).length - 1) + "_" + k;
      if (!taken.has(n)) return n;
    }
  },

  // "Parti da": empty, the standard robot's numbers, a component of the same type, a board's pins.
  fillFrom() {
    const kind = this.kind();
    const opts = [el("option", { value: "" }, "— vuoto —")];
    if (Object.keys(this.comps.fields[kind] || {}).some((p) => this.comps.fields[kind][p].some((f) => f.default !== null && f.default !== undefined && f.field !== "motorMaxTorque")))
      opts.push(el("option", { value: "standard" }, "valori del robot standard"));
    if (kind === "microcontrollore") {
      for (const b of this.comps.boards) opts.push(el("option", { value: "board:" + b.id }, "pin della " + b.title));
    }
    for (const c of this.comps.components.filter((x) => !x.errore && x.tipo === kind))
      opts.push(el("option", { value: "comp:" + c.id }, "copia di " + (c.nome || c.id)));
    $("ce-from").replaceChildren(...opts);
    $("ce-params-hint").textContent = "";
  },

  applyFrom() {
    const kind = this.kind(), v = $("ce-from").value;
    let params = {};
    if (v === "standard") {
      for (const [p, fields] of Object.entries(this.comps.fields[kind] || {})) {
        const f = fields.find((x) => x.default !== null && x.default !== undefined && x.field !== "motorMaxTorque");
        if (f) params[p] = f.default;
      }
    } else if (v.startsWith("board:")) {
      params = { ...this.comps.boards.find((b) => "board:" + b.id === v).parametri };
    } else if (v.startsWith("comp:")) {
      params = JSON.parse(JSON.stringify(this.comps.components.find((c) => "comp:" + c.id === v).parametri));
    }
    this.renderParams(params);
    $("ce-params-hint").textContent = v ? "· riempiti da «" + $("ce-from").selectedOptions[0].textContent + "»: mettici i tuoi" : "";
    this.changed();
  },

  // One row per parameter: label, unit, input; what it becomes in the robot underneath.
  renderParams(values) {
    const kind = this.kind();
    const spec = this.comps.params[kind] || [];
    const fields = this.comps.fields[kind] || {};
    $("ce-params").replaceChildren(...spec.map((p) => {
      const v = values[p.name];
      const into = (fields[p.name] || []).filter((f) => f.field !== "motorMaxTorque");
      const std = into.find((f) => f.default !== null && f.default !== undefined);
      return el("div", { class: "ce-p", "data-param": p.name },
        el("label", { class: "ce-lab", for: "ce-p-" + p.name }, p.label, p.required ? el("b", { class: "req", title: "obbligatorio" }, " *") : null,
          p.unit ? el("span", { class: "unit" }, p.unit) : null),
        this.input(p, v, std ? std.default : undefined),
        el("div", { class: "ce-into muted" }, el("span", { class: "mono" }, p.name),
          into.length ? " → " + into.map((f) => f.field).join(", ") + (std ? " (standard " + num(std.default, 4) + ")" : "") : ""));
    }));
  },

  input(p, v, std) {
    const id = "ce-p-" + p.name, inp = p.input || {};
    const on = () => this.changed();
    if (inp.kind === "choice") {
      return el("select", { id, onchange: on },
        el("option", { value: "" }, p.required ? "— scegli —" : "— non indicato —"),
        inp.choices.map((c) => el("option", { value: String(c), selected: v !== undefined && String(v) === String(c) }, COMP_CHOICES[c] || String(c))));
    }
    if (inp.kind === "costs") {
      const box = el("div", { id, class: "ce-costs" }, inp.keys.map((k) => el("label", { class: "ce-cost" },
        el("span", { class: "mono" }, k), el("input", { type: "number", min: 0, step: 1, "data-key": k, value: v ? v[k] : "", oninput: on }))));
      return el("details", { class: "ce-costs-box", open: v ? true : null },
        el("summary", null, v ? "tempi indicati" : "non indicati: le chiamate non costano tempo"), box);
    }
    if (inp.kind === "registers") return registerTable.build(id, inp, v || [{ registro: "0x00", grandezza: inp.quantities[0].name }], on);
    const text = inp.kind === "pins" ? (v || []).join(", ")
      : inp.kind === "names" ? (v || []).join(", ")
      : inp.kind === "i2c" ? (v || []).map((b) => `${b.wire}:${b.sda}/${b.scl}`).join(", ")
      : v === undefined || v === null ? "" : String(v);
    const placeholder = inp.kind === "pins" ? "es. 3, 5, 6, 9" : inp.kind === "i2c" ? "Wire:SDA/SCL, es. 0:18/19, 1:17/16"
      : inp.kind === "names" ? "es. ARDUINO_AVR_NANO" : inp.kind === "text" ? "es. " + (inp.example || "")
      : std !== undefined ? "standard " + num(std, 4) : "";
    const numeric = inp.kind === "number" || inp.kind === "int";
    return el("input", { id, type: numeric ? "number" : "text", value: text, placeholder, spellcheck: "false",
      step: inp.kind === "int" ? 1 : "any", min: numeric && inp.min !== undefined ? inp.min : null,
      max: numeric && inp.max !== undefined ? inp.max : null, inputmode: numeric ? "decimal" : null, oninput: on });
  },

  // The component as the form has it; {error} for a value the form itself cannot read.
  collect() {
    const kind = this.kind(), params = {};
    for (const p of this.comps.params[kind] || []) {
      const box = $("ce-params").querySelector(`[data-param="${p.name}"]`);
      const inp = p.input || {};
      if (inp.kind === "costs") {
        const vals = [...box.querySelectorAll("input[data-key]")].map((i) => [i.dataset.key, i.value.trim()]);
        if (vals.every(([, x]) => x === "")) continue;
        if (vals.some(([, x]) => x === "")) return { error: p.name + ": servono tutti i tempi, o nessuno", param: p.name };
        params[p.name] = Object.fromEntries(vals.map(([k, x]) => [k, Number(x)]));
        continue;
      }
      if (inp.kind === "registers") {
        const got = registerTable.read(box);
        if (got.error) return { error: p.name + ": " + got.error, param: p.name };
        params[p.name] = got.list;
        continue;
      }
      const field = box.querySelector("input, select");
      const raw = field.value.trim();
      if (raw === "") continue;
      if (inp.kind === "number" || inp.kind === "int") {
        const x = Number(raw.replace(",", "."));
        if (!isFinite(x)) return { error: p.name + ": serve un numero", param: p.name };
        params[p.name] = x;
      } else if (inp.kind === "choice") {
        params[p.name] = inp.choices.find((c) => String(c) === raw);
      } else if (inp.kind === "pins") {
        const list = raw.split(/[\s,;]+/).filter(Boolean).map(Number);
        if (list.some((x) => !Number.isInteger(x))) return { error: p.name + ": numeri di pin separati da virgole", param: p.name };
        params[p.name] = list;
      } else if (inp.kind === "names") {
        params[p.name] = raw.split(/[\s,;]+/).filter(Boolean);
      } else if (inp.kind === "i2c") {
        const buses = [];
        for (const part of raw.split(/[,;]+/).map((x) => x.trim()).filter(Boolean)) {
          const m = /^(\d+)\s*:\s*(\d+)\s*\/\s*(\d+)$/.exec(part);
          if (!m) return { error: p.name + ": scrivi Wire:SDA/SCL, es. 0:18/19", param: p.name };
          buses.push({ wire: +m[1], sda: +m[2], scl: +m[3] });
        }
        params[p.name] = buses;
      } else params[p.name] = raw;
    }
    const data = { formato: 1, tipo: kind, nome: $("ce-name").value.trim() };
    for (const [key, id] of [["produttore", "ce-maker"], ["codice", "ce-code"], ["datasheet", "ce-datasheet"], ["note", "ce-note"]]) {
      const v = $(id).value.trim();
      if (v) data[key] = v;
    }
    if (Number($("ce-mass").value)) data.massa = round(Number($("ce-mass").value) / 1000, 9);
    if (Number($("ce-cost").value)) data.costo = Number($("ce-cost").value);
    data.parametri = params;
    return { id: $("ce-id").value.trim(), data };
  },

  // Every change: the JSON, what the robot gets, and the server's check (debounced).
  changed(now) {
    clearTimeout(this.timer);
    $("ce-id-show").textContent = $("ce-id").value.trim() || "…";
    const c = this.collect();
    this.mark(c.param, c.error);
    if (c.error) { this.message(c.error, "bad"); $("ce-save").disabled = true; return; }
    $("ce-json").textContent = JSON.stringify(c.data, null, 2);
    this.effect(c.data);
    this.timer = setTimeout(() => this.check(c), now ? 0 : 250);
  },

  async check(c) {
    const seq = ++this.seq;
    if (!c.data.nome) { this.message("Dai un nome al componente", "warn"); $("ce-save").disabled = true; return; }
    if (!c.id) { this.message("Scegli il nome del file", "warn"); $("ce-save").disabled = true; return; }
    const res = await act(() => api("POST", "/api/componenti/controlla", { id: c.id, component: c.data }));
    if (!res || seq !== this.seq) return;
    const param = res.ok ? null : (/manca il parametro (\w+)/.exec(res.error) || /^(\w+)[ :]/.exec(res.error) || [])[1];
    this.mark(param, res.error);
    if (!res.ok) { this.message(res.error, "bad"); $("ce-save").disabled = true; return; }
    $("ce-save").disabled = false;
    if (res.exists && this.mode === "new") this.message("C'è già componenti/" + c.id + ".json: salvando lo sostituisci", "warn");
    else this.message(this.mode === "edit" ? "Pronto: salva per aggiornare i robot che lo usano" : "Pronto da salvare", "ok");
  },

  message(text, kind) {
    const m = $("ce-msg");
    m.textContent = text;
    m.className = "ce-msg small " + (kind === "bad" ? "bad-text" : kind === "warn" ? "warn-text" : kind === "ok" ? "ok-text" : "");
  },

  mark(param, error) {
    for (const row of $("ce-params").querySelectorAll(".ce-p")) {
      const bad = !!param && row.dataset.param === param;
      row.classList.toggle("bad", bad);
      const old = row.querySelector(".ce-err");
      if (old) old.remove();
      if (bad) row.append(el("div", { class: "ce-err bad-text" }, /^manca/.test(error) ? "obbligatorio" : error.replace(/^\w+:\s*/, "")));
    }
  },

  // "Nel robot diventa": the slots that take this type, the fields it sets with value and unit.
  effect(data) {
    const kind = data.tipo, fields = this.comps.fields[kind] || {};
    const spec = Object.fromEntries((this.comps.params[kind] || []).map((p) => [p.name, p]));
    const slots = this.comps.slots.filter((s) => s.tipo === kind).map((s) => s.label);
    const rows = [];
    for (const [p, into] of Object.entries(fields)) {
      for (const f of into) {
        if (f.field === "motorMaxTorque") continue;
        const v = data.parametri[p];
        rows.push(el("tr", null, el("td", { class: "mono" }, f.field),
          el("td", { class: "fx-val" }, v === undefined ? el("span", { class: "muted" }, num(f.default, 4)) : el("b", null, num(v, 4)),
            spec[p] && spec[p].unit ? " " + spec[p].unit : ""),
          el("td", { class: "muted small" }, v === undefined ? "standard" : "dal componente")));
      }
    }
    const notes = {
      microcontrollore: "Diventa una scheda del core simulato: i collegamenti e la mappa dei pin usano i suoi pin, e lo sketch la sceglie con l'FQBN o la board di PlatformIO.",
      driver_motori: "Con un motore che dà la corrente di stallo, limita la coppia: motorMaxTorque = coppia di stallo × corrente massima / corrente di stallo. Gli ingressi decidono come si scrivono le righe «motor» dei collegamenti.",
      multiplexer: "Decide quanti pin di selezione (s0…) vogliono le righe con «mux» dei collegamenti.",
      dispositivo_i2c: "Lo sketch lo legge con Wire o con la libreria vera del chip. Copia dal datasheet i registri che lo sketch usa: gli altri rispondono 0. Valore nel registro = (misura + zero) × scala.",
      motore: "Le ruote usano tutti i parametri; il dribbler solo coppia, velocità e inerzia.",
    };
    $("ce-effect").replaceChildren(...[
      kind === "dispositivo_i2c"
        ? el("p", { class: "small", style: "margin:0 0 8px" }, "Si aggiunge nei Collegamenti (passo 3): ", el("b", null, "+ Dispositivo"), ", cioè la riga ",
          el("code", null, `sensor = ${$("ce-id").value.trim() || "nome"} i2c=${data.parametri.indirizzo || "0x.."}`))
        : el("p", { class: "small", style: "margin:0 0 8px" }, "Si sceglie in: ", el("b", null, slots.join(", ") || "—")),
      rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "compact fx-table" }, el("tbody", null, rows))) : null,
      notes[kind] ? el("p", { class: "muted small", style: "margin:8px 0 0" }, notes[kind]) : null].filter(Boolean));
  },

  async save() {
    const c = this.collect();
    if (c.error) return;
    let replace = this.mode === "edit";
    if (!replace && this.comps.components.some((x) => x.id === c.id)) {
      if (!confirm("C'è già componenti/" + c.id + ".json. Sostituirlo?")) return;
      replace = true;
    }
    $("ce-save").disabled = true;
    const res = await act(() => api("POST", "/api/componenti/salva", { id: c.id, component: c.data, replace }));
    $("ce-save").disabled = false;
    if (!res) return;
    toast((this.mode === "edit" ? "Aggiornato " : "Salvato ") + "componenti/" + res.id + ".json", "ok");
    const slot = this.slot;
    this.close();
    await robotTab.loadComponents();
    if (slot) await robotTab.setSlot(slot, res.id);
    else await robotTab.componentsChanged();
  },

  download() {
    const c = this.collect();
    if (c.error) return toast(c.error, "bad");
    const blob = new Blob([JSON.stringify(c.data, null, 2) + "\n"], { type: "application/json" });
    const a = el("a", { href: URL.createObjectURL(blob), download: (c.id || "componente") + ".json" });
    document.body.append(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  },
};

// ---- Importa da Fusion (scripts/fusion_import.py, docs/FUSION.md) ---------------------------

const FUSION_MAX = 64 << 20;  // MAX_UPLOAD of icaro_app.py
const ROBOT_NAME = /^[a-z][a-z0-9_]{0,30}$/;  // NAME of scripts/sketches.py
// Drawing order of the top view (the body under everything) and the colour class of each role.
const FUSION_ROLES = ["scocca", "elettronica", "motore", "imu", "camera", "dribbler", "kicker", "ultrasuoni", "linea", "ir", "ruota"];

const fusion = {
  file: null,     // name of the chosen file
  data: null,     // its bytes (ArrayBuffer), sent again on every analysis and to create the robot
  options: {},    // {alto, rotazione, ruoli: {indice: ruolo}}
  result: null,   // the last answer of /api/robot/fusion/analizza
  seq: 0,

  init() {
    $("fx-import").addEventListener("click", () => this.choose());
    $("fx-file").addEventListener("change", (e) => this.open(e.target));
    $("fx-script").addEventListener("click", () => this.scriptFolder());
    $("fx-close").addEventListener("click", () => this.close());
    $("fx-cancel").addEventListener("click", () => this.close());
    $("fx-create").addEventListener("click", () => this.create());
    $("fx-name").addEventListener("input", () => this.checkName());
    $("fx-name").addEventListener("keydown", (e) => enterOnce(e, () => this.create()));
    $("fx-modal").addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); this.close(); }
      e.stopPropagation();  // Alt+N and the replay keys stay out of the dialog
    });
    for (const b of $("fx-alto").querySelectorAll("button")) {
      b.addEventListener("click", () => this.change(() => { this.options.alto = b.dataset.v || null; }));
    }
    for (const b of $("fx-rot").querySelectorAll("button")) {
      b.addEventListener("click", () => this.change(() => { this.options.rotazione = Number(b.dataset.v); }));
    }
  },

  choose() { $("fx-file").click(); },

  async scriptFolder() {
    $("fx-steps").open = true;
    const res = await act(() => api("POST", "/api/robot/fusion/cartella", {}));
    if (res) toast("Aperta la cartella dello script: aggiungila in Fusion (passo 1)", "ok");
  },

  // The suggested robot name: the file name in lower case, letters, digits and _ only.
  nameFrom(file) {
    let n = file.replace(/\.(icaro\.zip|zip|obj|stl)$/i, "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "");
    if (!/^[a-z]/.test(n)) n = "robot_" + n;
    n = n.slice(0, 31).replace(/_+$/, "");
    return n === "standard" ? "standard_fusion" : n;
  },

  async open(input) {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    if (!/\.(zip|obj|stl)$/i.test(file.name)) { toast("Scegli un file .icaro.zip, .obj o .stl", "bad"); return; }
    if (file.size > FUSION_MAX) { toast("File troppo grande (massimo 64 MB)", "bad"); return; }
    this.file = file.name;
    this.data = await file.arrayBuffer();
    this.options = {};
    this.result = null;
    $("fx-filename").textContent = file.name + " · " + (file.size < 1048576 ? num(file.size / 1024, 0) + " kB"
      : num(file.size / 1048576, 1) + " MB");
    $("fx-name").value = this.nameFrom(file.name);
    this.render();
    this.checkName();
    if (await this.analyze()) this.show(true);
  },

  show(on) {
    $("fx-modal").classList.toggle("hidden", !on);
    document.body.classList.toggle("fx-open", on);
    if (on) { this.back = document.activeElement; $("fx-name").focus(); $("fx-name").select(); }
    else if (this.back && this.back.focus && document.contains(this.back)) this.back.focus();
  },

  close() {
    this.show(false);
    this.data = null;
    this.result = null;
  },

  query(extra) {
    return "?name=" + encodeURIComponent(this.file) + "&opzioni=" + encodeURIComponent(JSON.stringify(this.options)) + (extra || "");
  },

  // A change of the options; if the analysis refuses it, the options go back to what they were.
  async change(how) {
    const before = JSON.parse(JSON.stringify(this.options));
    how();
    if ((await this.analyze()) === false) { this.options = before; this.render(); }
  },

  // POST /api/robot/fusion/analizza: nothing is written; a newer analysis wins over an older
  // one. true: done; false: refused (toast); null: overtaken by a newer one.
  async analyze() {
    if (!this.data) return false;
    const seq = ++this.seq;
    this.busy(true);
    let res = null;
    try { res = await api("POST", "/api/robot/fusion/analizza" + this.query(), undefined, this.data); }
    catch (e) { toast(e.message, "bad"); }
    if (seq !== this.seq) return null;
    this.busy(false);
    if (!res) return false;
    this.result = res;
    this.render();
    return true;
  },

  busy(on) {
    $("fx-spin").classList.toggle("hidden", !on);
    $("fx-body").classList.toggle("fx-busy", on);
    this.checkName();
  },

  roleLabel(id) {
    const r = this.result && (this.result.ruoli || []).find((x) => x.id === id);
    return r ? r.label : id;
  },

  setRole(index, role) {
    this.change(() => { this.options.ruoli = { ...(this.options.ruoli || {}), [String(index)]: role }; });
  },

  highlight(role) {
    for (const p of $("fx-top").querySelectorAll("[data-role]")) p.classList.toggle("dim", !!role && p.dataset.role !== role);
  },

  render() {
    const r = this.result;
    for (const b of $("fx-alto").querySelectorAll("button")) b.classList.toggle("on", (this.options.alto || "") === b.dataset.v);
    const rot = r ? r.rotazione : this.options.rotazione || 0;
    for (const b of $("fx-rot").querySelectorAll("button")) b.classList.toggle("on", Number(b.dataset.v) === rot);
    $("fx-alto-auto").textContent = r && !this.options.alto ? "riconosciuto: " + String(r.alto || "?").toUpperCase() : "";
    this.drawTop();
    $("fx-warnings").replaceChildren(...((r && r.avvisi) || []).map((w) => el("li", { class: "warn" }, w)));
    this.renderGroups();
    this.renderSlots();
    this.renderFields();
    this.checkName();
  },

  // Top view: the outlines of each group in the robot frame (x forward, y left), forward up.
  drawTop() {
    const svg = $("fx-top");
    const prev = this.result && this.result.anteprima;
    if (!prev) { svg.replaceChildren(); $("fx-legend").replaceChildren(); return; }
    const E = 1.22 * Math.max(Number(prev.raggio) || 0, 0.05);
    svg.setAttribute("viewBox", `${-E} ${-E} ${2 * E} ${2 * E}`);
    const g = svgEl("g", { transform: "matrix(0 -1 -1 0 0 0)" });  // as robotTab.drawTop
    const order = (role) => { const i = FUSION_ROLES.indexOf(role); return i < 0 ? 1 : i; };
    const outlines = [...(prev.contorni || [])].sort((a, b) => order(a.ruolo) - order(b.ruolo));
    const roles = [];
    for (const c of outlines) {
      if (!c.punti || c.punti.length < 2) continue;
      if (!roles.includes(c.ruolo)) roles.push(c.ruolo);
      const shape = svgEl("polygon", { class: "fx-r fx-r-" + c.ruolo, "data-role": c.ruolo,
        points: c.punti.map((p) => p[0] + "," + p[1]).join(" ") });
      shape.append(svgEl("title"));
      shape.lastChild.textContent = this.roleLabel(c.ruolo);
      g.append(shape);
    }
    const fs = E / 11;
    const arrow = svgEl("path", { class: "rt-arrow", d: `M0 ${-E * 0.99} l${fs * 0.45} ${fs * 0.7} h${-fs * 0.9} z` });
    const label = svgEl("text", { class: "rt-text", x: fs * 0.7, y: -E + fs * 0.65, "font-size": fs });
    label.textContent = "avanti";
    const bar = svgEl("path", { class: "rt-scale", d: `M${-E * 0.95} ${E * 0.93} h0.05 m-0.05 ${-fs / 3} v${fs / 3} m0.05 0 v${-fs / 3}` });
    const barText = svgEl("text", { class: "rt-text", x: -E * 0.95 + 0.055 + fs / 4, y: E * 0.95, "font-size": fs });
    barText.textContent = "5 cm";
    svg.replaceChildren(g, arrow, label, bar, barText);
    $("fx-legend").replaceChildren(...roles.sort((a, b) => order(a) - order(b)).map((role) => el("span", {
      onmouseenter: () => this.highlight(role), onmouseleave: () => this.highlight(null) },
    el("i", { class: "sw fx-r fx-r-" + role }), this.roleLabel(role))));
  },

  renderGroups() {
    const r = this.result;
    const groups = (r && r.gruppi) || [];
    const roles = (r && r.ruoli) || [];
    $("fx-groups").replaceChildren(...groups.map((g) => {
      const sel = el("select", { "aria-label": "Ruolo di " + g.nome, onchange: (e) => this.setRole(g.indice, e.target.value) },
        roles.map((x) => el("option", { value: x.id, selected: x.id === g.ruolo }, x.label)));
      return el("tr", { class: "fx-g", title: g.percorso || g.nome,
        onmouseenter: () => this.highlight(g.ruolo), onmouseleave: () => this.highlight(null) },
      el("td", null, el("div", { class: "fx-gname" }, el("i", { class: "sw fx-r fx-r-" + g.ruolo }), el("b", null, g.nome)),
        el("div", { class: "muted small" }, g.parti === 1 ? "1 corpo" : g.parti + " corpi",
          g.centro ? ` · ${num(100 * g.centro[0], 1)}, ${num(100 * g.centro[1], 1)} cm` : "")),
      el("td", null, sel, g.automatico ? null : el("div", { class: "small muted" }, "scelto da te")),
      el("td", null, g.componente ? el("span", { class: "badge ok mono" }, g.componente) : el("span", { class: "muted small" }, "—")));
    }));
    if (!groups.length) $("fx-groups").append(el("tr", null, el("td", { colspan: 3, class: "muted" }, "Nessuna parte nel file.")));
  },

  // The components {slot: id} the robot gets (and those the import creates in componenti/).
  renderSlots() {
    const r = this.result;
    const slots = Object.entries((r && r.componenti) || {});
    const fresh = new Map(((r && r.nuovi_componenti) || []).map((c) => [c.id, c]));
    const comps = robotTab.comps;
    const slotLabel = (s) => { const x = comps && comps.slots.find((y) => y.id === s); return x ? x.label : s; };
    const typeLabel = (t) => (comps && comps.types[t]) || t;
    const known = (id) => comps && comps.components.find((c) => c.id === id);
    const rows = slots.map(([slot, id]) => {
      const c = fresh.get(id) || known(id);
      return el("div", { class: "fx-slot" }, el("span", { class: "fx-lab" }, slotLabel(slot)),
        el("span", null, el("span", { class: "mono" }, id), c && c.nome ? " · " + c.nome : ""),
        fresh.has(id) ? el("span", { class: "badge warn", title: "Il file componenti/" + id + ".json viene creato con l'import" }, "nuovo") : null);
    });
    const newOnly = [...fresh.values()].filter((c) => !slots.some(([, id]) => id === c.id)).map((c) =>
      el("div", { class: "fx-slot" }, el("span", { class: "fx-lab" }, typeLabel(c.tipo)),
        el("span", null, el("span", { class: "mono" }, c.id), c.nome ? " · " + c.nome : ""), el("span", { class: "badge warn" }, "nuovo")));
    $("fx-slots").replaceChildren(...rows, ...newOnly);
    if (!rows.length && !newOnly.length) {
      $("fx-slots").append(el("p", { class: "muted small", style: "margin:0" }, "Nessun componente riconosciuto: l'elettronica " +
        "resta quella standard (Teensy 4.1). Metti nel Codice parte di Fusion l'id di un componente, o scegli dopo nel riquadro " +
        "Componenti elettronici."));
    }
  },

  renderFields() {
    const campi = (this.result && this.result.campi) || {};
    const byName = Object.fromEntries((robotTab.fields || []).map((f) => [f.name, f]));
    const names = Object.keys(campi);
    $("fx-fields-n").textContent = names.length;
    const show = (name, v) => {
      const lab = LABELS[name];
      const factor = lab && typeof lab[2] === "number" ? lab[2] : 1;
      const one = (x) => (typeof x === "number" ? num(x * factor, 3) : Array.isArray(x) ? "(" + x.map((y) => num(y, 3)).join(", ") + ")" : String(x));
      if (Array.isArray(v) && v.every((x) => typeof x === "number")) return v.map(one).join(", ") + (lab && lab[1] ? " " + lab[1] : "");
      if (Array.isArray(v)) return v.map(one).join("; ");
      if (typeof v === "boolean") return v ? "sì" : "no";
      return one(v) + (typeof v === "number" && lab && lab[1] ? " " + lab[1] : "");
    };
    $("fx-fields").replaceChildren(...names.map((n) => {
      const label = LABELS[n] ? LABELS[n][0] : byName[n] && byName[n].comment ? byName[n].comment : n;
      return el("tr", null, el("td", null, label, el("div", { class: "mono muted" }, n)), el("td", { class: "fx-val" }, show(n, campi[n])));
    }));
  },

  checkName() {
    const name = $("fx-name").value.trim();
    let msg = "", bad = false;
    if (!name) { msg = "Scrivi un nome"; bad = true; }
    else if (!ROBOT_NAME.test(name)) { msg = "Solo lettere minuscole, cifre e _, inizia con una lettera"; bad = true; }
    else if (name === "standard") { msg = "«standard» è il robot di default"; bad = true; }
    else if (STATUS && STATUS.robots.includes(name)) msg = "Esiste già: verrà sostituito";
    $("fx-name-msg").textContent = msg;
    $("fx-name-msg").className = "small " + (bad ? "bad-text" : msg ? "warn-text" : "muted");
    $("fx-name").classList.toggle("invalid", bad);
    $("fx-create").disabled = bad || !this.result || !$("fx-spin").classList.contains("hidden");
    return bad ? null : name;
  },

  // POST /api/robot/fusion/importa: robots/<nome>.json, its meshes and the new components.
  async create() {
    const name = this.checkName();
    if (!name || $("fx-create").disabled) return;
    if (STATUS && STATUS.robots.includes(name) && !confirm("Il robot " + name + " esiste già. Sostituirlo?")) return;
    $("fx-create").disabled = true;
    const res = await act(() => api("POST", "/api/robot/fusion/importa" + this.query("&robot=" + encodeURIComponent(name)),
      undefined, this.data));
    this.checkName();
    if (!res) return;
    this.close();
    toast("Creato il robot " + res.robot + " da Fusion", "ok");
    for (const w of res.avvisi || []) toast(w);
    await refresh();
    await robotTab.loadComponents();  // the import may have added components
    if (robotTab.confirmLeave()) await robotTab.select(res.robot);
    else robotTab.renderComponents();
  },
};

// ---- Omni camera: shared helpers -----------------------------------------------------------

// URL of a file of logs/ (every part of the path encoded), never from the cache.
const logUrl = (rel) => "/logs/" + rel.split("/").map(encodeURIComponent).join("/") + "?ts=" + Date.now();

function loadImage(src) {
  return new Promise((ok, fail) => {
    const img = new Image();
    img.onload = () => ok(img);
    img.onerror = () => fail(new Error("immagine non trovata"));
    img.src = src;
  });
}

// Draws `source` (w x h pixels) on `canvas` at an integer scale without smoothing; returns its context.
function drawScaled(canvas, source, w, h, scale) {
  canvas.width = w * scale;
  canvas.height = h * scale;
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(source, 0, 0, w * scale, h * scale);
  return ctx;
}

function b64bytes(text) {
  const bin = atob(text);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function hexBytes(hex) {
  const out = new Uint8Array(hex.length >> 1);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(2 * i, 2), 16);
  return out;
}

// Packets of openmv/icaro_base and openmv/polare, as decode_packets() in app/omni_app.py.
const TARGETS = ["ball", "yellow", "blue", "obstacle"];
const TARGET_NAMES = { ball: "Palla", yellow: "Porta gialla", blue: "Porta blu", obstacle: "Ostacolo" };
function decodePackets(bytes) {
  const out = [];
  for (let i = 0; i + 21 <= bytes.length;) {
    if (bytes[i] !== 0xa5 || bytes[i + 1] !== 0x5a) { i++; continue; }
    let sum = 0;
    for (let k = 2; k < 20; k++) sum += bytes[i + k];
    if ((sum & 255) !== bytes[i + 20]) { i++; continue; }
    const v = new DataView(bytes.buffer, bytes.byteOffset + i + 2, 18);
    const p = { seq: v.getUint8(0) };
    const flags = v.getUint8(1);
    TARGETS.forEach((name, k) => {
      p[name] = { seen: !!((flags >> k) & 1), angle: v.getInt16(2 + 4 * k, true) / 10, cm: v.getUint16(4 + 4 * k, true) / 10 };
    });
    out.push(p);
    i += 21;
  }
  return out;
}

function packetRows(p) {
  if (!p) return [el("tr", null, el("td", { class: "muted" }, "Nessun pacchetto icaro_base dalla camera"))];
  return [el("tr", null, el("th", null, "Pacchetto " + p.seq), el("th", null, "Angolo"), el("th", null, "Distanza"))]
    .concat(TARGETS.map((t) => el("tr", { class: p[t].seen ? null : "muted" }, el("td", null, TARGET_NAMES[t]),
      el("td", { class: "mono" }, p[t].seen ? num(p[t].angle, 1) + "°" : "—"),
      el("td", { class: "mono" }, p[t].seen ? num(p[t].cm, 1) + " cm" : "non vista"))));
}

// A picture (JPG, PNG, BMP...) as a 24 bit BMP for the image library, at most 640 x 480.
async function photoToBmp(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await loadImage(url).catch(() => { throw new Error("il browser non apre questa foto: usa JPG, PNG o BMP"); });
    const k = Math.min(1, 640 / img.width, 480 / img.height);
    const w = Math.max(1, Math.round(img.width * k)), h = Math.max(1, Math.round(img.height * k));
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0, w, h);
    const px = ctx.getImageData(0, 0, w, h).data;
    const stride = (3 * w + 3) & ~3;
    const buf = new ArrayBuffer(54 + stride * h);
    const v = new DataView(buf);
    v.setUint8(0, 0x42); v.setUint8(1, 0x4d);
    v.setUint32(2, buf.byteLength, true); v.setUint32(10, 54, true); v.setUint32(14, 40, true);
    v.setInt32(18, w, true); v.setInt32(22, h, true); v.setUint16(26, 1, true); v.setUint16(28, 24, true);
    v.setUint32(34, stride * h, true); v.setInt32(38, 2835, true); v.setInt32(42, 2835, true);
    const out = new Uint8Array(buf);
    for (let y = 0; y < h; y++) {
      let o = 54 + (h - 1 - y) * stride;  // bottom-up rows, blue green red
      for (let x = 0; x < w; x++) {
        const i = 4 * (y * w + x);
        out[o++] = px[i + 2]; out[o++] = px[i + 1]; out[o++] = px[i];
      }
    }
    return buf;
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Hall around the field (RCJHall, RCJAudience): the same controls in Partita, Robot and Camera.
const LIGHT_LABELS = { normale: "Normale", scarsa: "Scarsa", forte: "Forte", finestra: "Finestra (sole di lato)" };
const env = {
  ids: ["match-env", "pv-env", "live-env"],

  init() {
    for (const id of this.ids) {
      const saved = store.get("env." + id, {});
      const save = () => store.set("env." + id, this.value(id));
      $(id).dataset.light = saved.light || "normale";
      $(id).replaceChildren(
        el("label", { class: "field inline" }, el("span", null, "Luce"), el("select", { class: "env-light", onchange: save })),
        el("label", { class: "field inline", title: "Lampade su corrente alternata: bande che vede solo la camera omni" },
          el("span", null, "Sfarfallio"),
          el("input", { type: "number", class: "env-flicker", min: 0, max: 1, step: 0.01, value: saved.flicker || 0, onchange: save })),
        el("label", { class: "check small", title: "Persone intorno al campo, con magliette di tutti i colori" },
          el("input", { type: "checkbox", class: "env-audience", checked: !!saved.audience, onchange: save }), "Pubblico"));
    }
  },

  fill(lights) {
    for (const id of this.ids) {
      const sel = $(id).querySelector(".env-light");
      fill(sel, lights.map((l) => ({ value: l, label: LIGHT_LABELS[l] || l })), sel.value || $(id).dataset.light);
    }
  },

  value(id) {
    const box = $(id);
    const flicker = Number(box.querySelector(".env-flicker").value);
    return { light: box.querySelector(".env-light").value || null,
      flicker: isFinite(flicker) ? Math.max(0, Math.min(1, flicker)) : 0,
      audience: box.querySelector(".env-audience").checked };
  },
};

// ---- Camera: LAB threshold editor ----------------------------------------------------------

const LAB_RANGES = [["L", 0, 100], ["A", -128, 127], ["B", -128, 127]];
const LAB_DEFAULT = [51, 69, 20, 47, 33, 54];  // the orange ball in simulation
const GRAY_DEFAULT = [128, 255];

const labEditor = {
  photo: "", w: 0, h: 0, gray: false, planes: null, pixels: null, off: null, scale: 2,
  t: LAB_DEFAULT.slice(), inputs: [], blobs: [], drag: null, timer: null,

  init() {
    this.t = store.get("lab-t", LAB_DEFAULT.slice());
    this.sliders();
    $("lab-mask").addEventListener("change", () => this.render());
    $("lab-pixels").addEventListener("change", () => this.findBlobs());
    $("lab-copy").addEventListener("click", () => this.copy());
    const c = $("lab-canvas");
    const at = (e) => {
      const r = c.getBoundingClientRect();
      return [Math.floor((e.clientX - r.left) / r.width * this.w), Math.floor((e.clientY - r.top) / r.height * this.h)];
    };
    // Pointer events: mouse, finger and pen (touch-action: none in style.css).
    c.addEventListener("pointerdown", (e) => {
      if (this.planes) { this.drag = { a: at(e), b: at(e) }; e.preventDefault(); if (c.setPointerCapture) c.setPointerCapture(e.pointerId); }
    });
    c.addEventListener("pointermove", (e) => { if (this.drag) { this.drag.b = at(e); this.render(); } });
    window.addEventListener("pointerup", () => {
      if (!this.drag) return;
      this.fromBox();
      this.drag = null;
      this.render();
    });
  },

  sliders() {
    const ranges = this.gray ? [["Grigio", 0, 255]] : LAB_RANGES;
    this.inputs = [];
    $("lab-sliders").replaceChildren(...ranges.flatMap(([name, lo, hi], k) => [0, 1].map((j) => {
      const i = 2 * k + j;
      const out = el("span", { class: "mono" });
      const input = el("input", { type: "range", min: lo, max: hi, step: 1, oninput: (e) => {
        this.t[i] = Number(e.target.value);
        if (j === 0 && this.t[i] > this.t[i + 1]) this.t[i + 1] = this.t[i];  // min never above max
        if (j === 1 && this.t[i] < this.t[i - 1]) this.t[i - 1] = this.t[i];
        this.changed();
      } });
      this.inputs.push({ input, out });
      return el("label", { class: "slider" }, el("span", null, `${name} ${j ? "max" : "min"}`), input, out);
    })));
    this.sync();
  },

  sync() {
    this.inputs.forEach(({ input, out }, i) => { input.value = this.t[i]; out.textContent = this.t[i]; });
    $("lab-tuple").value = "(" + this.t.join(", ") + ")";
  },

  changed() {
    store.set(this.gray ? "lab-tg" : "lab-t", this.t);
    this.sync();
    this.render();
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.findBlobs(), 350);
  },

  async load(photo) {
    this.photo = photo;
    this.blobs = [];
    $("lab-blobs").textContent = "";
    if (!photo) { this.planes = null; $("lab-view").classList.add("hidden"); return; }
    const res = await act(async () => {
      const [lab, img] = await Promise.all([api("GET", "/api/omni/lab?photo=" + encodeURIComponent(photo)), loadImage(logUrl(photo))]);
      return { lab, img };
    });
    if (!res || this.photo !== photo) return;
    const { lab, img } = res;
    const wasGray = this.gray;
    Object.assign(this, { w: lab.w, h: lab.h, gray: lab.gray, scale: lab.w <= 400 ? 2 : 1 });
    this.planes = lab.gray ? [b64bytes(lab.G)] : [b64bytes(lab.L), b64bytes(lab.A), b64bytes(lab.B)];
    this.off = document.createElement("canvas");
    this.off.width = lab.w;
    this.off.height = lab.h;
    const octx = this.off.getContext("2d");
    octx.drawImage(img, 0, 0, lab.w, lab.h);
    this.pixels = octx.getImageData(0, 0, lab.w, lab.h).data;
    if (wasGray !== this.gray) {
      this.t = store.get(this.gray ? "lab-tg" : "lab-t", (this.gray ? GRAY_DEFAULT : LAB_DEFAULT).slice());
      this.sliders();
    }
    $("lab-view").classList.remove("hidden");
    this.sync();
    this.render();
    this.findBlobs();
  },

  inside(p) {
    const t = this.t, [L, A, B] = this.planes;
    if (this.gray) return L[p] >= t[0] && L[p] <= t[1];
    const a = A[p] - 128, b = B[p] - 128;
    return L[p] >= t[0] && L[p] <= t[1] && a >= t[2] && a <= t[3] && b >= t[4] && b <= t[5];
  },

  render() {
    if (!this.planes) return;
    const { w, h, scale: s } = this;
    const data = new ImageData(new Uint8ClampedArray(this.pixels), w, h);
    if ($("lab-mask").checked) {
      const d = data.data;
      for (let p = 0; p < w * h; p++) {
        const i = 4 * p;
        if (this.inside(p)) { d[i] = 255; d[i + 1] = 0; d[i + 2] = 200; } else { d[i] *= 0.55; d[i + 1] *= 0.55; d[i + 2] *= 0.55; }
      }
    }
    this.off.getContext("2d").putImageData(data, 0, 0);
    const ctx = drawScaled($("lab-canvas"), this.off, w, h, s);
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#00e5ff";
    for (const b of this.blobs) {
      ctx.strokeRect(b.x * s, b.y * s, b.w * s, b.h * s);
      ctx.beginPath();
      ctx.moveTo((b.cx - 3) * s, (b.cy + 0.5) * s); ctx.lineTo((b.cx + 4) * s, (b.cy + 0.5) * s);
      ctx.moveTo((b.cx + 0.5) * s, (b.cy - 3) * s); ctx.lineTo((b.cx + 0.5) * s, (b.cy + 4) * s);
      ctx.stroke();
    }
    if (this.drag) {
      const [x0, y0] = this.drag.a, [x1, y1] = this.drag.b;
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = "#ffd23f";
      ctx.strokeRect(Math.min(x0, x1) * s, Math.min(y0, y1) * s, (Math.abs(x1 - x0) + 1) * s, (Math.abs(y1 - y0) + 1) * s);
      ctx.setLineDash([]);
    }
  },

  // Thresholds from the pixels in the box dragged on the image: 2nd to 98th percentile.
  fromBox() {
    const [x0, y0] = this.drag.a, [x1, y1] = this.drag.b;
    const xa = Math.max(0, Math.min(x0, x1)), xb = Math.min(this.w - 1, Math.max(x0, x1));
    const ya = Math.max(0, Math.min(y0, y1)), yb = Math.min(this.h - 1, Math.max(y0, y1));
    if (xb - xa < 1 || yb - ya < 1) return;  // a click, not a box
    const values = this.planes.map(() => []);
    for (let y = ya; y <= yb; y++) {
      for (let x = xa; x <= xb; x++) this.planes.forEach((plane, k) => values[k].push(plane[y * this.w + x] - (k ? 128 : 0)));
    }
    const pct = (a, q) => a[Math.min(a.length - 1, Math.max(0, Math.round(q * (a.length - 1))))];
    this.t = values.flatMap((a) => { a.sort((u, v) => u - v); return [pct(a, 0.02), pct(a, 0.98)]; });
    this.changed();
  },

  async findBlobs() {
    if (!this.photo || !this.planes) return;
    const photo = this.photo, t = this.t.slice();
    const min = Math.max(1, Math.round(Number($("lab-pixels").value)) || 10);
    const res = await act(() => api("POST", "/api/omni/blobs", { photo, thresholds: [t], pixels_threshold: min, area_threshold: min }));
    if (!res || photo !== this.photo || t.join() !== this.t.join()) return;
    this.blobs = res.blobs;
    const big = res.blobs[0];
    $("lab-blobs").textContent = res.count
      ? `${res.count} blob · il più grande: ${big.pixels} pixel, centro (${big.cx}, ${big.cy}), riquadro ${big.w} × ${big.h}`
      : "Nessun blob con queste soglie";
    this.render();
  },

  copy() {
    const text = $("lab-tuple").value;
    const done = () => toast("Copiato: " + text, "ok");
    const fallback = () => {
      $("lab-tuple").select();
      try { if (!document.execCommand("copy")) throw new Error(); done(); } catch (e) { toast("Seleziona il testo e copialo a mano", "bad"); }
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  },
};

// ---- Camera tab ----------------------------------------------------------------------------

// A long path shown from the project folder on (the whole path goes in the title).
const shortPath = (path) => { const m = /(?:^|[\\/])(openmv[\\/].*)$/.exec(path); return m ? m[1] : path; };
const PHOTO_SELECTS = ["off-photo", "lab-photo", "cmp-a", "cmp-b"];

const cameraTab = {
  photos: [],
  live: null,  // {robot, timer, busy} while the camera runs in Webots

  init() {
    $("cs-create").addEventListener("click", () => this.create());
    $("cs-name").addEventListener("keydown", (e) => enterOnce(e, () => this.create()));
    $("ph-upload").addEventListener("change", (e) => this.upload(e.target));
    $("off-run").addEventListener("click", () => this.offline());
    $("off-frames").value = store.get("off-frames", $("off-frames").value);
    $("off-frames").addEventListener("change", () => store.set("off-frames", $("off-frames").value));
    $("live-run").dataset.act = "1";
    $("live-run").addEventListener("click", () => this.startLive());
    $("live-snap").addEventListener("click", () => this.snap());
    for (const id of PHOTO_SELECTS) {
      $(id).addEventListener("change", () => { store.set(id, $(id).value); this.photoChanged(id); });
    }
    $("cmp-slider").addEventListener("input", () => this.compareClip());
    $("cmp-side").addEventListener("change", () => this.compareClip());
    this.compareClip();
    labEditor.init();
  },

  render(st) {
    const sketches = st.sketches.map((s) => ({ value: s.name, label: s.name }));
    const fallback = st.sketches.some((s) => s.name === st.omni.live_sketch) ? st.omni.live_sketch : (sketches[0] || {}).value;
    fill($("live-sketch"), sketches, $("live-sketch").value || store.get("live-sketch", fallback));
  },

  async show() {
    await Promise.all([this.loadScripts(), this.loadPhotos()]);
  },

  async loadScripts() {
    const res = await act(() => api("GET", "/api/omni/scripts"));
    if (!res) return;
    if (!res.scripts.length) {
      $("cs-list").replaceChildren(el("div", { class: "cam-empty" }, el("b", null, "Nessuno script"),
        el("span", null, "Creane uno a destra: parte da un esempio.")));
      return;
    }
    $("cs-list").replaceChildren(...res.scripts.map((s) => el("div", { class: "cam-script" },
      el("div", { class: "cam-script-main" },
        el("div", { class: "row" }, el("span", { class: "name" }, s.name),
          s.name === res.default ? el("span", { class: "badge ok" }, "default") : null),
        el("div", { class: "muted small cam-summary" }, s.summary.replace(/^[a-z0-9_]+( \([^)]*\))?:\s*/, "")),
        el("div", { class: "mono muted cam-path", title: s.path }, shortPath(s.path))),
      el("button", { class: "btn small", title: "Apre la cartella dello script", onclick: () =>
        act(() => api("POST", "/api/omni/script/folder", { name: s.name })) }, "Apri cartella"))));
  },

  async create() {
    const name = $("cs-name").value.trim();
    const res = await act(() => api("POST", "/api/omni/script/new", { name, template: $("cs-template").value }));
    if (!res) return;
    $("cs-name").value = "";
    toast("Creato openmv/" + name + "/main.py: modificalo con il tuo editor", "ok");
    await refresh();
    await this.loadScripts();
  },

  async loadPhotos(select) {
    const res = await act(() => api("GET", "/api/omni/photos"));
    if (!res) return;
    this.photos = res.photos;
    $("ph-empty").classList.toggle("hidden", this.photos.length > 0);
    const kinds = [["foto", "Foto"], ["camera", "Dalla camera"], ["anteprima", "Anteprime"]];
    for (const id of PHOTO_SELECTS) {
      const sel = $(id);
      const want = select && (id === "off-photo" || id === "lab-photo") ? select : sel.value || store.get(id, "");
      sel.replaceChildren(el("option", { value: "" }, this.photos.length ? "— scegli una foto —" : "Nessuna foto: caricane una"));
      for (const [kind, title] of kinds) {
        const items = this.photos.filter((p) => p.kind === kind);
        if (items.length) sel.append(el("optgroup", { label: title }, items.map((p) => el("option", { value: p.file }, p.label))));
      }
      if (this.photos.some((p) => p.file === want)) sel.value = want;
      if (sel.value !== (sel.dataset.shown || "") || select) this.photoChanged(id);
    }
  },

  photoChanged(id) {
    $(id).dataset.shown = $(id).value;
    if (id === "lab-photo") $("lab-empty").classList.toggle("hidden", !!$(id).value);
    if (id === "cmp-a" || id === "cmp-b") $("cmp-empty").classList.toggle("hidden", !!($("cmp-a").value || $("cmp-b").value));
    if (id === "lab-photo") labEditor.load($(id).value);
    if (id === "cmp-a" || id === "cmp-b") this.compare();
  },

  async upload(input) {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const res = await act(async () => api("POST", "/api/upload?kind=photo&name=" + encodeURIComponent(file.name), undefined,
      await photoToBmp(file)));
    if (!res) return;
    toast("Caricata " + res.file, "ok");
    await this.loadPhotos(res.file);
  },

  // -- the script on a photo, without Webots
  async offline() {
    const photo = $("off-photo").value;
    if (!photo) { toast("Scegli una foto (o caricane una)", "bad"); return; }
    $("off-run").disabled = true;
    $("off-result").classList.remove("hidden");
    $("off-summary").textContent = "Lo script gira…";
    try {
      const res = await act(() => api("POST", "/api/omni/offline",
        { script: $("off-script").value, photos: [photo], frames: Number($("off-frames").value) }));
      if (!res) { $("off-summary").textContent = ""; return; }
      if (res.frame) $("off-frame").src = logUrl(res.frame);
      $("off-summary").textContent = `${res.frames} fotogrammi · ${num(res.fps, 1)} fps · ${res.uart_bytes} byte sulla seriale` +
        (res.packets_total ? ` · ${res.packets_total} pacchetti` : "");
      $("off-errors").replaceChildren(...res.errors.map((e) => el("li", null, e)));
      $("off-packet").replaceChildren(...(res.packets_total ? packetRows(res.packets[res.packets.length - 1]) : []));
      $("off-uart-text").textContent = res.uart_text || "";
      $("off-uart-text").classList.toggle("hidden", !res.uart_text);
      $("off-prints").textContent = res.prints.map((p) => `${num(p.t, 3)} s  ${p.text}`).join("\n") || "(nessuna stampa)";
    } finally {
      $("off-run").disabled = false;
    }
  },

  // -- the camera live in Webots
  async startLive() {
    const body = { sketch: $("live-sketch").value, robot: $("live-robot").value, script: $("live-script").value,
      ...env.value("live-env") };
    const snap = await act(() => api("POST", "/api/omni/live", body));
    if (snap) { follow(snap); toast("Webots si apre con la camera: chiudilo per finire."); }
  },

  liveStarted(snap) {
    this.stopLive();
    this.live = { robot: snap.robot || STATUS.omni.live_robot, timer: null, busy: false };
    $("live-result").classList.remove("hidden");
    $("live-empty").classList.add("hidden");
    $("live-stats").textContent = "La camera parte quando parte la simulazione.";
    $("live-packet").replaceChildren();
    $("live-snap").disabled = false;
    this.live.timer = setInterval(() => this.liveTick(), 300);
  },

  async liveTick() {
    const live = this.live;
    if (!live || live.busy) return;
    live.busy = true;
    const base = "omni_" + live.robot.replace(/[^A-Za-z0-9_-]/g, "_");
    try {
      const r = await fetch(logUrl(base + ".json"));
      if (!r.ok) return;
      const s = await r.json();
      $("live-stats").textContent = `${num(s.t, 1)} s simulati · ${s.model} · ${num(s.fps, 1)} fps · ritardo ${num(s.latency_ms, 1)} ms · ` +
        `${s.uart_rx} byte allo sketch (${s.uart_dropped} persi) · ${s.printed} stampe` +
        (s.running ? "" : " · lo script si è fermato: guarda la console");
      const packets = decodePackets(hexBytes(s.tail || ""));
      $("live-packet").replaceChildren(...packetRows(packets[packets.length - 1]));
      if (s.frames > 0 && this.live === live) {
        const frame = $("live-frame");
        await new Promise((done) => { frame.onload = frame.onerror = done; frame.src = logUrl(base + ".bmp"); });
      }
    } catch (e) {
      // the next tick tries again
    } finally {
      live.busy = false;
    }
  },

  stopLive() {
    if (this.live && this.live.timer) clearInterval(this.live.timer);
    this.live = null;
    $("live-snap").disabled = true;
  },

  liveEnded() { this.stopLive(); },  // the last frame stays on the page

  async snap() {
    if (!this.live) return;
    const res = await act(() => api("POST", "/api/omni/snap", { robot: this.live.robot }));
    if (!res) return;
    toast("Foto salvata: " + res.file, "ok");
    await this.loadPhotos(res.file);
  },

  // -- simulated photo against the real one
  compare() {
    for (const [id, img] of [["cmp-a", "cmp-img-a"], ["cmp-b", "cmp-img-b"]]) {
      const v = $(id).value;
      $(img).classList.toggle("hidden", !v);
      if (v) $(img).src = logUrl(v);
    }
    this.compareClip();
  },

  compareClip() {
    const side = $("cmp-side").checked;
    $("cmp-stack").classList.toggle("side", side);
    $("cmp-slider").classList.toggle("hidden", side || !($("cmp-a").value && $("cmp-b").value));
    $("cmp-img-a").style.clipPath = side ? "none" : `inset(0 ${100 - Number($("cmp-slider").value)}% 0 0)`;
  },
};

// ---- Charts --------------------------------------------------------------------------------

const COLORS = ["#2b7a9b", "#d98200", "#1a7f37", "#cf222e", "#8250df", "#0a9396", "#bc4c00", "#d63384", "#6e7781", "#2da44e",
  "#9a6700", "#3e8ed0"];

function niceTicks(lo, hi, count) {
  const span = hi - lo || 1;
  const raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) || mag * 10;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(round(v, 10));
  return out;
}

// series: [{name, color, t: [...], lo: [...], hi: [...]}] (lo = hi for a plain line; null = gap).
function drawChart(svg, series, opts) {
  const W = svg.clientWidth || 800, H = svg.clientHeight || 380;
  const m = { l: 56, r: 14, t: 10, b: 30 };
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.replaceChildren();
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const s of series) {
    s.t.forEach((t, i) => {
      if (s.lo[i] === null || s.lo[i] === undefined) return;
      x0 = Math.min(x0, t); x1 = Math.max(x1, t);
      y0 = Math.min(y0, s.lo[i]); y1 = Math.max(y1, s.hi[i]);
    });
  }
  if (!isFinite(x0)) {
    const t = svgEl("text", { x: W / 2, y: H / 2, "text-anchor": "middle" });
    t.textContent = opts.empty || "Nessun dato";
    svg.append(t);
    return;
  }
  if (x1 === x0) x1 = x0 + 1;
  if (y1 === y0) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.06; y0 -= pad; y1 += pad;
  const X = (t) => m.l + (t - x0) / (x1 - x0) * (W - m.l - m.r);
  const Y = (v) => H - m.b - (v - y0) / (y1 - y0) * (H - m.t - m.b);
  const grid = svgEl("g", { class: "grid" });
  for (const v of niceTicks(y0, y1, 6)) {
    grid.append(svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }));
    const t = svgEl("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end" }); t.textContent = num(v, 3); grid.append(t);
  }
  for (const v of niceTicks(x0, x1, Math.max(2, Math.floor(W / 110)))) {
    grid.append(svgEl("line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b }));
    const t = svgEl("text", { x: X(v), y: H - m.b + 16, "text-anchor": "middle" }); t.textContent = num(v, 2) + " s"; grid.append(t);
  }
  svg.append(grid);
  for (const s of series) {
    let d = "", prev = null;
    s.t.forEach((t, i) => {
      const lo = s.lo[i], hi = s.hi[i];
      if (lo === null || lo === undefined) { prev = null; return; }
      const cmd = prev === null ? "M" : "L";
      if (lo === hi) { d += `${cmd}${X(t).toFixed(1)},${Y(lo).toFixed(1)}`; prev = lo; return; }
      const [a, b] = prev !== null && Math.abs(prev - hi) < Math.abs(prev - lo) ? [hi, lo] : [lo, hi];
      d += `${cmd}${X(t).toFixed(1)},${Y(a).toFixed(1)}L${X(t).toFixed(1)},${Y(b).toFixed(1)}`;
      prev = b;
    });
    svg.append(svgEl("path", { d, fill: "none", stroke: s.color, "stroke-width": 1.6, "stroke-linejoin": "round",
      "stroke-dasharray": s.dash || "none" }));
  }
  const cursor = svgEl("line", { class: "cursor", y1: m.t, y2: H - m.b, visibility: "hidden" });
  const sel = svgEl("rect", { class: "sel", y: m.t, height: H - m.t - m.b, width: 0, visibility: "hidden" });
  // The instant shared with the 2D replay (opts.mark, fase 19).
  const mark = svgEl("line", { class: "mark", y1: m.t, y2: H - m.b, visibility: "hidden" });
  const setMark = (t) => {
    const on = t !== null && t !== undefined && t >= x0 && t <= x1;
    mark.setAttribute("visibility", on ? "visible" : "hidden");
    if (on) { mark.setAttribute("x1", X(t)); mark.setAttribute("x2", X(t)); }
  };
  setMark(opts.mark);
  svg.append(mark, cursor, sel);
  const tip = $("tip");
  const tAt = (px) => x0 + (px - m.l) / (W - m.l - m.r) * (x1 - x0);
  const local = (e) => { const r = svg.getBoundingClientRect(); return (e.clientX - r.left) * W / r.width; };
  let dragFrom = null;
  svg.onmousemove = (e) => {
    const px = local(e);
    if (px < m.l || px > W - m.r) { cursor.setAttribute("visibility", "hidden"); tip.classList.add("hidden"); return; }
    cursor.setAttribute("x1", px); cursor.setAttribute("x2", px); cursor.setAttribute("visibility", "visible");
    const t = tAt(px);
    const rows = [el("div", null, el("b", null, num(t, 3) + " s"))];
    for (const s of series) {
      let lo = 0, hi = s.t.length - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (s.t[mid] <= t) lo = mid; else hi = mid; }
      const i = Math.abs(s.t[hi] - t) < Math.abs(s.t[lo] - t) ? hi : lo;
      const a = s.lo[i], b = s.hi[i];
      const text = a === null || a === undefined ? "—" : a === b ? num(a, 3) : `${num(a, 3)} … ${num(b, 3)}`;
      rows.push(el("div", null, el("span", { style: `color:${s.color}` }, "■ "), s.name + ": " + text));
    }
    tip.replaceChildren(...rows);
    tip.style.left = (e.clientX + 14) + "px";
    tip.style.top = (e.clientY + 14) + "px";
    tip.classList.remove("hidden");
    if (dragFrom !== null) {
      sel.setAttribute("x", Math.min(dragFrom, px)); sel.setAttribute("width", Math.abs(px - dragFrom));
      sel.setAttribute("visibility", "visible");
    }
  };
  svg.onmouseleave = () => { cursor.setAttribute("visibility", "hidden"); tip.classList.add("hidden"); };
  svg.onmousedown = (e) => { if (opts.onZoom) { dragFrom = local(e); e.preventDefault(); } };
  svg.onmouseup = (e) => {
    if (dragFrom === null) return;
    const px = local(e), from = dragFrom;
    dragFrom = null;
    sel.setAttribute("visibility", "hidden");
    if (Math.abs(px - from) > 6) opts.onZoom(tAt(Math.min(px, from)), tAt(Math.max(px, from)));
    else if (opts.onPick && px >= m.l && px <= W - m.r) opts.onPick(tAt(px));
  };
  return { setMark };
}

function legend(box, series) {
  box.replaceChildren(...series.map((s) => el("span", null, el("i", { style: `background:${s.color}` }), s.name)));
}

// ---- Telemetria ----------------------------------------------------------------------------

const COLUMN_GROUPS = [
  ["Stato", /^(heading|gyro|battery|battery_current|battery_used_mah|mouth|kicker_ready|playing)$/],
  ["Motori", /^motor\d+_/], ["Dribbler", /^dribbler_/], ["IR", /^ir\d+$/], ["Linea", /^line\d+$/],
  ["Ultrasuoni", /^us\d+$/], ["Encoder", /^enc\d+$/],
];

const telemetryTab = {
  files: [],
  file: null,
  columns: [],
  timeName: "t",
  chosen: new Set(),
  zoom: null,

  init() {
    // The replay of the same match moves the mark; a click on the chart moves the replay.
    timeCursor.listeners.push((source) => {
      if (source !== "telemetry" && this.chart) this.chart.setMark(timeCursor.at(this.match()));
    });
    $("tel-file").addEventListener("change", () => this.load($("tel-file").value));
    $("tel-zoomout").addEventListener("click", () => { this.zoom = null; this.draw(); });
    $("tel-upload").addEventListener("change", (e) => this.upload(e.target));
    window.addEventListener("resize", () => { if (this.file) this.draw(); });
  },

  async show(select) {
    const res = await act(() => api("GET", "/api/telemetry/files"));
    if (!res) return;
    this.files = res.files;
    const sel = $("tel-file");
    const groups = [["Partite", (f) => f.file.startsWith("match_")], ["Caricati", (f) => f.file.startsWith("uploads/")],
      ["Altri", () => true]];
    const used = new Set();
    sel.replaceChildren(el("option", { value: "" }, this.files.length ? "— scegli un file —" : "Nessun CSV in logs/"));
    for (const [title, test] of groups) {
      const items = this.files.filter((f) => !used.has(f.file) && test(f));
      items.forEach((f) => used.add(f.file));
      if (items.length) {
        sel.append(el("optgroup", { label: title }, items.map((f) =>
          el("option", { value: f.file }, `${f.label} (${num(f.size / 1e6, 1)} MB)`))));
      }
    }
    const want = select || this.file;
    if (want && this.files.some((f) => f.file === want)) { sel.value = want; if (want !== this.file || select) await this.load(want); }
  },

  async open(file) {
    showTab("telemetria");
    await this.show(file);
  },

  // The match of the file shown (logs/match_<date>/telemetry_<robot>.csv), or null.
  match() {
    const m = /^(match_[^/]+)\//.exec(this.file || "");
    return m ? m[1] : null;
  },

  async load(file) {
    this.file = file || null;
    this.zoom = null;
    $("tel-download").classList.toggle("hidden", !file);
    if (!file) { $("tel-cols").replaceChildren(); $("tel-chart").replaceChildren(); return; }
    $("tel-download").href = "/logs/" + file.split("/").map(encodeURIComponent).join("/");
    const res = await act(() => api("GET", "/api/telemetry/columns?file=" + encodeURIComponent(file)));
    if (!res) return;
    this.timeName = res.time;
    this.columns = res.columns.filter((c) => c !== res.time);
    const keep = [...this.chosen].filter((c) => this.columns.includes(c));
    this.chosen = new Set(keep.length ? keep : [this.columns.includes("heading") ? "heading" : this.columns[0]]);
    this.renderColumns();
    this.draw();
  },

  renderColumns() {
    const groups = COLUMN_GROUPS.map(([title, re]) => [title, this.columns.filter((c) => re.test(c))]);
    const taken = new Set(groups.flatMap((g) => g[1]));
    groups.push(["Altre", this.columns.filter((c) => !taken.has(c))]);
    $("tel-cols").replaceChildren(...groups.filter((g) => g[1].length).map(([title, cols]) => el("div", { class: "colgroup" },
      el("b", null, title),
      cols.length > 2 ? el("button", { class: "btn small", onclick: () => {
        const all = cols.every((c) => this.chosen.has(c));
        cols.forEach((c) => (all ? this.chosen.delete(c) : this.chosen.add(c)));
        this.renderColumns(); this.draw();
      } }, "tutti") : null,
      cols.map((c) => el("label", null, el("input", { type: "checkbox", checked: this.chosen.has(c), onchange: (e) => {
        if (e.target.checked) this.chosen.add(c); else this.chosen.delete(c);
        this.draw();
      } }), c)))));
  },

  async draw() {
    const cols = [...this.chosen].slice(0, 12);
    const svg = $("tel-chart");
    const empty = !this.file || !cols.length;
    svg.classList.toggle("hidden", empty);
    $("tel-empty").classList.toggle("hidden", !empty);
    if (empty) {
      this.chart = drawChart(svg, [], { empty: "Scegli almeno una colonna" });
      legend($("tel-legend"), []);
      return;
    }
    const points = Math.max(200, Math.floor((svg.clientWidth || 800) * 0.9));
    let q = `/api/telemetry/data?file=${encodeURIComponent(this.file)}&cols=${encodeURIComponent(cols.join(","))}&points=${points}`;
    if (this.zoom) q += `&t0=${this.zoom[0]}&t1=${this.zoom[1]}`;
    $("tel-info").textContent = "Carico…";
    const seq = this.drawSeq = (this.drawSeq || 0) + 1;
    const data = await act(() => api("GET", q));
    if (!data || seq !== this.drawSeq) return;  // a newer request (columns, zoom) is on its way
    const series = cols.map((c, i) => ({ name: c, color: COLORS[i % COLORS.length], t: data.t, lo: data.min[c], hi: data.max[c] }));
    this.chart = drawChart(svg, series, { onZoom: (a, b) => { this.zoom = [a, b]; this.draw(); },
      mark: timeCursor.at(this.match()),
      onPick: this.match() ? (t) => timeCursor.set(this.match(), t, "telemetry") : null });
    legend($("tel-legend"), series);
    const span = this.zoom ? `da ${num(this.zoom[0], 2)} a ${num(this.zoom[1], 2)} s` : `${num(data.range[0], 2)}–${num(data.range[1], 2)} s`;
    $("tel-info").textContent = `${num(data.rows, 0)} righe · ${span}` + (this.chosen.size > 12 ? " · al massimo 12 colonne alla volta" : "");
  },

  async upload(input) {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const res = await act(async () => api("POST", "/api/upload?name=" + encodeURIComponent(file.name), undefined, await file.arrayBuffer()));
    if (!res) return;
    toast("Caricato " + res.file, "ok");
    await this.show(res.file);
    return res.file;
  },
};

// ---- Taratura ------------------------------------------------------------------------------

const trialTab = {
  result: null,

  init() {
    $("trial-run").dataset.act = "1";
    $("trial-run").addEventListener("click", () => this.run());
    $("trial-upload").addEventListener("change", (e) => this.upload(e.target));
    $("cmp-run").addEventListener("click", () => this.compare());
  },

  async show(selectSim, selectReal) {
    const res = await act(() => api("GET", "/api/telemetry/files"));
    if (!res) return;
    const trials = res.files.filter((f) => f.kind === "trial" || f.file.startsWith("uploads/"));
    const options = trials.map((f) => ({ value: f.file, label: f.label }));
    const sims = options.filter((o) => /(^|\/)prova_sim/.test(o.value));
    const reals = options.filter((o) => o.value.startsWith("uploads/"));
    fill($("cmp-sim"), options, selectSim || $("cmp-sim").value || (sims[0] || {}).value);
    fill($("cmp-real"), options, selectReal || $("cmp-real").value || (reals[0] || {}).value);
    // Nothing to compare yet: say which step gives each file instead of two empty lists.
    const none = { "cmp-sim": sims.length ? "" : "nessuna prova: passo 2, Esegui le prove",
                   "cmp-real": reals.length ? "" : "nessun file: passo 1, Carica il file" };
    for (const [id, text] of Object.entries(none)) {
      if (!options.length) $(id).replaceChildren(el("option", { value: "" }, text));
      $(id).disabled = !options.length;
      $(id).title = text;
    }
    const ready = options.length >= 2;
    $("cmp-run").disabled = !ready;
    $("cmp-run").title = ready ? "" : "Servono un file della simulazione e uno del robot vero";
  },

  async run() {
    const snap = await act(() => api("POST", "/api/trial/run", { robot: $("trial-robot").value }));
    if (snap) { follow(snap); $("trial-out").textContent = "in corso…"; }
  },

  finished(s) {
    if (s.state === "done" && s.result) {
      $("trial-out").textContent = `${s.result.rows} righe → logs/${s.result.file}`;
      this.show(s.result.file);
    } else {
      $("trial-out").textContent = "";
    }
  },

  async upload(input) {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const res = await act(async () => api("POST", "/api/upload?name=" + encodeURIComponent(file.name), undefined, await file.arrayBuffer()));
    if (!res) return;
    toast("Caricato " + res.file, "ok");
    await this.show(undefined, res.file);
  },

  async compare() {
    const body = { sim: $("cmp-sim").value, real: $("cmp-real").value, tolerance: Number($("cmp-tol").value) };
    if (!body.sim || !body.real) { toast("Scegli il file della simulazione e quello del robot vero", "bad"); return; }
    const res = await act(() => api("POST", "/api/trial/compare", body));
    if (!res) return;
    this.result = res;
    $("cmp-result").classList.remove("hidden");
    const bad = res.total - res.ok;
    $("cmp-summary").textContent = bad ? `${bad} valori da tarare su ${res.total}` : `Tutti i ${res.total} valori entro la tolleranza`;
    // One row per column, one cell per trial; columns with something to calibrate first.
    const trials = [...new Set(res.table.map((r) => r.trial))].sort((a, b) => a - b);
    const byColumn = new Map();
    res.table.forEach((r, i) => {
      if (!byColumn.has(r.column)) byColumn.set(r.column, {});
      byColumn.get(r.column)[r.trial] = i;
    });
    const hasBad = (cells) => Object.values(cells).some((i) => !res.table[i].ok);
    const columns = [...byColumn.entries()].sort((a, b) => hasBad(b[1]) - hasBad(a[1]));
    $("cmp-head").replaceChildren(el("tr", null, el("th", null, "Colonna"), ...trials.map((t) => el("th", null, "Prova " + t))));
    $("cmp-table").replaceChildren(...columns.map(([name, cells]) => el("tr", null, el("td", { class: "mono" }, name),
      ...trials.map((t) => {
        const i = cells[t];
        if (i === undefined) return el("td", { class: "muted" }, "—");
        const r = res.table[i];
        return el("td", { class: "cell", "data-i": i, title: `RMSE ${num(r.rmse)} · max ${num(r.max)}`, onclick: () => this.chart(i) },
          el("span", { class: "badge " + (r.ok ? "ok" : "bad") }, r.nrmse === null ? "∞" : num(r.nrmse, 2)));
      }))));
    const firstBad = res.table.findIndex((r) => !r.ok);
    this.chart(firstBad >= 0 ? firstBad : 0);
  },

  chart(i) {
    const r = this.result.table[i];
    for (const td of $("cmp-table").querySelectorAll("td.cell")) td.classList.toggle("sel", Number(td.dataset.i) === i);
    $("cmp-detail").textContent = `Prova ${r.trial} · ${r.column}: RMSE ${num(r.rmse)}, scarto massimo ${num(r.max)} → ` +
      (r.ok ? "ok" : "da tarare");
    const c = this.result.charts[String(r.trial)];
    const col = c.cols[r.column];
    const series = [
      { name: "simulazione", color: COLORS[0], t: c.t, lo: col.sim, hi: col.sim },
      { name: "robot vero", color: COLORS[3], t: c.t, lo: col.real, hi: col.real, dash: "5 3" },
    ];
    drawChart($("cmp-chart"), series, {});
    legend($("cmp-legend"), series);
  },
};

// ---- Theme: automatic (as the system), light or dark; the choice stays in this browser -----

const THEMES = ["auto", "light", "dark"];
const THEME_TEXT = { auto: "automatico, come il sistema", light: "chiaro", dark: "scuro" };
const THEME_ICON = {
  auto: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
  light: '<circle cx="12" cy="12" r="4.5"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/>',
  dark: '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/>',
};

const theme = {
  now: "auto",
  init() {
    this.set(store.get("theme", "auto"));
    $("theme").addEventListener("click", () => this.set(THEMES[(THEMES.indexOf(this.now) + 1) % THEMES.length]));
  },
  set(name) {
    this.now = THEMES.includes(name) ? name : "auto";
    if (this.now === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = this.now;
    store.set("theme", this.now);
    $("theme").title = "Tema " + THEME_TEXT[this.now] + " (clic per cambiare)";
    $("theme").querySelector("svg").innerHTML = THEME_ICON[this.now];
  },
};

// ---- Start ---------------------------------------------------------------------------------

// A click elsewhere closes the open action menus (<details class="menu">).
document.addEventListener("click", (e) => {
  for (const m of document.querySelectorAll("details.menu[open]")) if (!m.contains(e.target)) m.open = false;
});

function init() {
  if (location.search) history.replaceState(null, "", "/");  // the key stays out of the address bar
  for (const b of document.querySelectorAll("#tabs button")) b.addEventListener("click", () => showTab(b.dataset.tab));
  $("console-head").addEventListener("click", () => openConsole(!document.body.classList.contains("console-open")));
  $("job-stop").addEventListener("click", () => act(() => api("POST", "/api/job/stop")));
  $("build-all").dataset.act = "1";
  $("build-all").addEventListener("click", async () => {
    const snap = await act(() => api("POST", "/api/build", {}));
    if (snap) follow(snap);
  });
  $("quit").addEventListener("click", async () => {
    if (!confirm("Chiudere ICARO Sim? Un lavoro in corso viene fermato.")) return;
    await act(() => api("POST", "/api/quit"));
    APP_CLOSED = true;
    fieldTab.hide();
    if (liveView.stop) liveView.stop();
    if (cameraTab.stopLive) cameraTab.stopLive();
    document.body.replaceChildren(el("main", null, el("div", { class: "card" },
      el("h2", null, "ICARO Sim è chiuso"), el("p", { class: "muted" }, "Puoi chiudere questa scheda. Per riaprirlo, doppio clic su ICARO Sim."))));
  });
  theme.init();
  nav.init();
  home.init();
  project.init();
  env.init();
  matchTab.init();
  refereeRules.init();
  seriesTab.init();
  drillTab.init();
  tuneCard.init();
  replay.init();
  sketchTab.init();
  fieldTab.init();
  robotTab.init();
  compEditor.init();
  fusion.init();
  cameraTab.init();
  telemetryTab.init();
  trialTab.init();
  openConsole(store.get("console", false));
  refresh().then(() => showTab(store.get("tab", "inizio")));
  window.addEventListener("focus", () => { if (!job.polling) refresh(); });
}

init();
