/* Project Slipstream launcher UI. Talks only to the local launcher process
 * (slipstream_launcher.py) on the same origin, with the per-run token it
 * put in the address. Keyboard, mouse and game controller all work. */
"use strict";

/* ------------------------------------------------------------------ */
/* Token and API                                                       */
/* ------------------------------------------------------------------ */
const TOKEN = (() => {
  const m = location.hash.match(/token=([A-Za-z0-9_-]+)/);
  if (m) { sessionStorage.setItem("slipstream-token", m[1]); history.replaceState(null, "", location.pathname); return m[1]; }
  return sessionStorage.getItem("slipstream-token") || "";
})();

async function api(path, body) {
  const r = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Slipstream-Token": TOKEN, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let j;
  try { j = await r.json(); } catch { j = { error: "The launcher sent an unreadable reply." }; }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

/* ------------------------------------------------------------------ */
/* Icons (simple line drawings, our own)                               */
/* ------------------------------------------------------------------ */
const svg = (p) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
const ICONS = {
  disc: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3a9 9 0 0 1 9 9"/>'),
  key: svg('<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M15 8l2 2"/>'),
  drive: svg('<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M5 13l2.5-8h9L19 13M7 16.5h.01M10 16.5h.01"/>'),
  folder: svg('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
  chip: svg('<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'),
  link: svg('<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>'),
  copy: svg('<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'),
  flag: svg('<path d="M5 21V4M5 4h11l-2 4 2 4H5"/><path d="M9 4v8M13 4v8" opacity=".5"/>'),
  sliders: svg('<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>'),
  save: svg('<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>'),
  doc: svg('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>'),
  search: svg('<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'),
  display: svg('<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'),
  graphics: svg('<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>'),
  shaders: svg('<path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 7a5 5 0 1 0 5 5"/><circle cx="12" cy="12" r="1.5"/>'),
  controls: svg('<path d="M7 9h10a5 5 0 0 1 4.6 7l-.6 1.4a2.3 2.3 0 0 1-3.8.6L15 16H9l-2.2 2a2.3 2.3 0 0 1-3.8-.6L2.4 16A5 5 0 0 1 7 9z"/><path d="M7 12v3M5.5 13.5h3M16 12.5h.01M18 14h.01"/>'),
  keyboard: svg('<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>'),
  wheel: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M3.5 10.5l6.6 1M20.5 10.5l-6.6 1M12 14v7"/>'),
  audio: svg('<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>'),
  gameplay: svg('<path d="M3 17l4-10h10l4 10"/><path d="M5 17h14M8 13h8"/><circle cx="7.5" cy="19" r="1.5"/><circle cx="16.5" cy="19" r="1.5"/>'),
  performance: svg('<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/><path d="M7 18h.01M17 18h.01"/>'),
  debug: svg('<rect x="7" y="7" width="10" height="13" rx="5"/><path d="M12 11v5M4 13h3M17 13h3M5 7l3 2M19 7l-3 2M9 4l1.5 2M15 4l-1.5 2"/>'),
};
function paintIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((el) => { if (!el.firstChild) el.innerHTML = ICONS[el.dataset.icon] || ""; });
}

/* ------------------------------------------------------------------ */
/* Small helpers                                                       */
/* ------------------------------------------------------------------ */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};
const fmtBytes = (n) => { const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return (i ? n.toFixed(1) : n) + " " + u[i]; };
const fmtTime = (s) => { s = Math.max(0, Math.round(s)); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : m ? `${m} min ${s % 60} s` : `${s} s`; };

let toastTimer;
function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg; t.classList.toggle("error", error); t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), error ? 6000 : 2400);
}

/* ------------------------------------------------------------------ */
/* App state and views                                                 */
/* ------------------------------------------------------------------ */
const app = { state: null, view: null, settings: null, category: "display", search: "" };

function showView(name, opts = {}) {
  if (name === "home" && app.state && !app.state.installed.ready) name = "setup";
  app.view = name;
  $$(".view").forEach((v) => (v.hidden = v.id !== "view-" + name));
  $$(".tab").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.view === name)));
  moveInk();
  updateHints();
  const ready = name === "settings" ? renderSettings() : name === "home" ? renderHome() : Promise.resolve(name === "files" && renderFiles());
  if (!opts.keepFocus) ready.then(() => requestAnimationFrame(() => focusFirst()));
  return ready;
}
function moveInk() {
  const ink = $("#tab-ink"), sel = $('.tab[aria-selected="true"]');
  if (!sel) { ink.style.opacity = 0; return; }
  ink.style.opacity = 1; ink.style.width = sel.offsetWidth + "px"; ink.style.transform = `translateX(${sel.offsetLeft}px)`;
}
function focusFirst() {
  const v = $(".view:not([hidden])");
  if (!v) return;
  const first = v.querySelector(".wstep:not([hidden]) .btn.primary:not(:disabled), .wstep:not([hidden]) [data-go], #tile-play:not(:disabled), .tile, .cat[aria-selected=true], .btn.primary");
  (first || focusables()[0])?.focus({ preventScroll: true });
}

async function refreshState() {
  try {
    app.state = await api("state");
  } catch (e) {
    $("#status-text").textContent = "Launcher not reachable";
    $("#status-chip").className = "chip warn";
    return;
  }
  const s = app.state, chip = $("#status-chip"), txt = $("#status-text");
  if (s.game.running) { chip.className = "chip live"; txt.textContent = "Running"; }
  else if (!s.installed.ready) { chip.className = "chip warn"; txt.textContent = "Setup needed"; }
  else if (!s.engine.exists) { chip.className = "chip warn"; txt.textContent = "Engine not built"; }
  else { chip.className = "chip ok"; txt.textContent = "Ready"; }
  $("#racing").hidden = !s.game.running;
  if (s.game.running) $("#racing-sub").textContent = `Running for ${fmtTime(s.game.uptime)}. Close the game window to come back here.`;
  if (app.lastRunning && !s.game.running && s.game.last_exit) toast(`The game closed with code ${s.game.last_exit}. Logs are in the Logs folder.`, true);
  app.lastRunning = s.game.running;
  if (app.view === "home") renderHomeStatus();
}

/* ------------------------------------------------------------------ */
/* Clock                                                               */
/* ------------------------------------------------------------------ */
function tickClock() {
  const d = new Date();
  $("#clock").textContent = d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }) + "  " +
    d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/* ------------------------------------------------------------------ */
/* First-time setup                                                    */
/* ------------------------------------------------------------------ */
const WSTEPS = [
  { id: "welcome", label: "Welcome" },
  { id: "source", label: "Your game" },
  { id: "executable", label: "Executable" },
  { id: "data", label: "Game data" },
  { id: "prefs", label: "Picture" },
  { id: "install", label: "Install" },
];
const wiz = { step: "welcome", kind: "iso", report: null, exe: "elf", exeOk: false, mode: "link", prefs: {}, polling: null };

function renderStepper() {
  const idx = WSTEPS.findIndex((s) => s.id === wiz.step);
  $("#stepper").replaceChildren(...WSTEPS.map((s, i) => {
    const skipped = s.id === "executable" && wiz.report && !wiz.report.needs_executable && i < idx;
    return h("li", { "data-n": i + 1, class: i < idx || skipped ? "done" : i === idx ? "active" : "" }, s.label);
  }));
}

function wizGo(step) {
  wiz.step = step;
  $$(".wstep").forEach((w) => (w.hidden = w.dataset.step !== step));
  renderStepper();
  if (step === "data") prepareDataStep();
  if (step === "prefs") renderPrefs();
  updateHints();
  requestAnimationFrame(() => {
    const w = $(`.wstep[data-step="${step}"]`);
    (w.querySelector(".option[aria-checked=true]") || w.querySelector(".btn.primary:not(:disabled)") || w.querySelector("input,button"))?.focus();
  });
}

function setRadio(group, attr, value) {
  $$(`[${attr}]`, group).forEach((o) => o.setAttribute("aria-checked", String(o.getAttribute(attr) === value)));
}

function renderChecks(ul, checks) {
  ul.replaceChildren(...checks.map((c, i) => {
    const cls = c.wait ? "wait" : c.optional ? "info" : c.ok ? "ok" : "bad";
    const li = h("li", { class: cls, style: `animation-delay:${i * 60}ms` },
      h("span", { class: "mark" }, c.wait ? "" : c.optional ? (c.found ? "✓" : "–") : c.ok ? "✓" : "!"),
      h("b", {}, c.label), h("span", { class: "d" }, c.detail || ""));
    return li;
  }));
}

async function checkSource() {
  const path = $("#source-path").value.trim();
  const ul = $("#source-checks");
  $("#source-next").disabled = true;
  if (!path) { renderChecks(ul, [{ label: "Location", ok: false, detail: "Choose your disc image or folder first." }]); return; }
  renderChecks(ul, [{ label: "Checking", wait: true, detail: wiz.kind === "iso" || /\.iso$/i.test(path) ? "Opening the disc image…" : "Reading the disc files…" }]);
  $("#source-check").disabled = true;
  try {
    const rep = await api("inspect", { source: path });
    wiz.report = rep;
    renderChecks(ul, rep.checks || []);
    $("#source-next").disabled = !rep.ok;
    if (rep.ok) $("#source-next").focus();
  } catch (e) {
    renderChecks(ul, [{ label: "Problem", ok: false, detail: e.message }]);
  } finally {
    $("#source-check").disabled = false;
  }
}

async function browse(mode, input, after) {
  try {
    const r = await api("pick", { mode, start: "" });
    if (r.path) { input.value = r.path; input.dispatchEvent(new Event("input")); after?.(); }
  } catch (e) { toast(e.message, true); }
}

async function checkExe() {
  const path = $("#exe-path").value.trim();
  const ul = $("#exe-checks");
  wiz.exeOk = false; $("#exe-next").disabled = true;
  if (!path) { ul.replaceChildren(); return; }
  try {
    const r = await api(wiz.exe === "elf" ? "check-elf" : "check-rpcs3", { path });
    renderChecks(ul, [{ label: wiz.exe === "elf" ? "Executable" : "RPCS3", ok: r.ok, detail: r.detail }]);
    wiz.exeOk = r.ok; $("#exe-next").disabled = !r.ok;
  } catch (e) { renderChecks(ul, [{ label: "Problem", ok: false, detail: e.message }]); }
}

function prepareDataStep() {
  const rep = wiz.report || {};
  const link = $('[data-mode="link"]'), note = $("#data-note");
  link.disabled = !rep.can_link;
  if (!rep.can_link) wiz.mode = "copy";
  setRadio($('.wstep[data-step="data"]'), "data-mode", wiz.mode);
  const free = rep.free_bytes ? `${fmtBytes(rep.free_bytes)} free on the game drive.` : "";
  note.textContent = rep.source_kind === "iso"
    ? `A disc image cannot be linked, so the data is copied out of it. ${free}`
    : !rep.can_link ? `Your extracted folder is on another drive than the game, so it has to be copied. ${free}`
    : wiz.mode === "link" ? "The extracted folder must stay where it is while you play." : free;
}

function afterSource() {
  wizGo(wiz.report && wiz.report.needs_executable ? "executable" : "data");
}

const PREF_KEYS = ["video.resolution", "video.window", "video.aspect", "input.button_prompts"];
async function renderPrefs() {
  if (!app.settings) app.settings = await api("settings").catch(() => null);
  const box = $("#prefs-rows");
  if (!app.settings) { box.replaceChildren(h("div", { class: "empty" }, "Settings are not available right now. You can change them later.")); return; }
  const idx = indexSchema(app.settings.schema);
  box.replaceChildren(...PREF_KEYS.map((k) => {
    const spec = idx[k];
    const value = k in wiz.prefs ? wiz.prefs[k] : app.settings.values[k];
    return settingRow(spec, value, (v) => { wiz.prefs[k] = v; renderPrefs(); }, { noDefaultTag: true });
  }));
}

async function startInstall() {
  const body = {
    source: $("#source-path").value.trim(),
    elf: wiz.report?.needs_executable && wiz.exe === "elf" ? $("#exe-path").value.trim() : "",
    rpcs3: wiz.report?.needs_executable && wiz.exe === "rpcs3" ? $("#exe-path").value.trim() : "",
    mode: wiz.mode,
  };
  if (Object.keys(wiz.prefs).length) {
    try { app.settings = await api("settings", { changes: wiz.prefs }); } catch (e) { toast("Picture settings were not saved: " + e.message, true); }
  }
  wizGo("install");
  $("#install-title").textContent = "Preparing your game…";
  $("#install-eyebrow").textContent = "Setting up";
  $("#install-actions").replaceChildren(h("button", { class: "btn ghost", id: "install-cancel", onclick: cancelInstall }, "Cancel"));
  try {
    renderInstall(await api("setup/start", body));
    clearInterval(wiz.polling);
    wiz.polling = setInterval(pollInstall, 400);
  } catch (e) {
    renderInstall({ running: false, error: e.message, steps: [], log: [] });
  }
}
async function cancelInstall() {
  await api("setup/cancel", {}).catch(() => {});
  toast("Cancelling…");
}
async function pollInstall() {
  try {
    const s = await api("setup/status");
    renderInstall(s);
    if (!s.running) clearInterval(wiz.polling);
  } catch { /* transient */ }
}
function renderInstall(s) {
  $("#install-steps").replaceChildren(...(s.steps || []).map((st) =>
    h("li", { class: st.status }, h("span", { class: "s" }), h("span", { class: "l" }, st.label), st.detail ? h("span", { class: "dt" }, st.detail) : null)));
  const copying = s.running && s.bytes_total > 0 && s.progress < 1;
  $("#install-meter").hidden = !copying;
  $("#install-fill").style.width = (s.progress * 100).toFixed(1) + "%";
  $("#install-meter-text").textContent = copying
    ? `${fmtBytes(s.bytes_done)} of ${fmtBytes(s.bytes_total)} · ${fmtBytes(s.rate)}/s` + (s.eta ? ` · about ${fmtTime(s.eta)} left` : "")
    : "";
  $("#install-log").textContent = (s.log || []).map((l) => `[${l.t.toFixed(1)}s] ${l.msg}`).join("\n");
  if (s.running) return;
  const acts = $("#install-actions");
  if (s.done) {
    $("#install-eyebrow").textContent = "Done";
    $("#install-title").textContent = "You're all set.";
    refreshState().then(() => {
      const engine = app.state?.engine?.exists;
      acts.replaceChildren(
        h("button", { class: "btn ghost", onclick: () => showView("settings") }, "Settings"),
        h("button", { class: "btn", onclick: () => showView("home") }, "Go to Home"),
        h("button", { class: "btn primary big", disabled: !engine, onclick: play, title: engine ? "" : "Build the engine first" }, "Start game"));
      acts.lastChild.focus();
    });
  } else {
    $("#install-eyebrow").textContent = s.cancelled ? "Cancelled" : "Setup stopped";
    $("#install-title").textContent = s.cancelled ? "Setup was cancelled." : "Something needs your attention.";
    if (s.error) toast(s.error, true);
    acts.replaceChildren(
      h("button", { class: "btn ghost", onclick: () => wizGo("source") }, "Change my files"),
      h("button", { class: "btn primary", onclick: startInstall }, "Try again"));
    acts.lastChild.focus();
  }
}

function initSetup() {
  $$("[data-go]").forEach((b) => b.addEventListener("click", () => wizGo(b.dataset.go)));
  $$("[data-kind]").forEach((o) => o.addEventListener("click", () => {
    wiz.kind = o.dataset.kind; setRadio(o.parentElement, "data-kind", wiz.kind);
    $("#source-path").placeholder = wiz.kind === "iso" ? "C:\\Games\\disc.iso" : "C:\\Games\\extracted";
  }));
  $("#source-browse").addEventListener("click", () => browse(wiz.kind === "iso" ? "iso" : "folder", $("#source-path"), checkSource));
  $("#source-check").addEventListener("click", checkSource);
  $("#source-path").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); checkSource(); } });
  $("#source-path").addEventListener("input", () => { $("#source-next").disabled = true; });
  $("#source-next").addEventListener("click", afterSource);

  $$("[data-exe]").forEach((o) => o.addEventListener("click", () => {
    wiz.exe = o.dataset.exe; setRadio(o.parentElement, "data-exe", wiz.exe);
    $("#exe-path").value = ""; $("#exe-checks").replaceChildren(); $("#exe-next").disabled = true;
    $("#exe-path").placeholder = wiz.exe === "elf" ? "C:\\…\\EMAIN.ELF" : "C:\\…\\rpcs3.exe";
  }));
  $("#exe-browse").addEventListener("click", () => browse(wiz.exe, $("#exe-path"), checkExe));
  let exeTimer;
  $("#exe-path").addEventListener("input", () => { clearTimeout(exeTimer); exeTimer = setTimeout(checkExe, 400); });
  $("#exe-next").addEventListener("click", () => wizGo("data"));

  $$("[data-mode]").forEach((o) => o.addEventListener("click", () => { if (o.disabled) return; wiz.mode = o.dataset.mode; prepareDataStep(); }));
  $("#data-back").addEventListener("click", () => wizGo(wiz.report?.needs_executable ? "executable" : "source"));
  $("#prefs-back").addEventListener("click", () => wizGo("data"));
  $("#install-start").addEventListener("click", startInstall);
  $("#install-cancel").addEventListener("click", cancelInstall);
  if (app.state?.memory?.last_source) {
    $("#source-path").value = app.state.memory.last_source;
    if (!/\.iso$/i.test(app.state.memory.last_source)) { wiz.kind = "folder"; setRadio($(".option-row"), "data-kind", "folder"); }
  }
  window.addEventListener("beforeunload", (e) => { if (wiz.polling && wiz.step === "install" && app.state?.setup_running) { e.preventDefault(); e.returnValue = ""; } });
}

/* ------------------------------------------------------------------ */
/* Home                                                                */
/* ------------------------------------------------------------------ */
async function renderHome() {
  renderHomeStatus();
  if (!app.settings) app.settings = await api("settings").catch(() => null);
  const q = $("#quick");
  if (!app.settings) { q.replaceChildren(); return; }
  const idx = indexSchema(app.settings.schema);
  const show = ["video.resolution", "video.window", "video.msaa", "game.anisotropy", "input.button_prompts", "audio.output"];
  q.replaceChildren(...show.map((k) => {
    const spec = idx[k], v = app.settings.values[k];
    const label = spec.choices?.find((c) => c.value === v)?.label ?? String(v);
    return h("button", { class: "pill", onclick: () => jumpToSetting(k) }, spec.label, h("b", {}, label));
  }));
}
function renderHomeStatus() {
  const s = app.state; if (!s) return;
  const play = $("#tile-play");
  play.disabled = !s.engine.exists || s.game.running;
  $("#tile-play-sub").textContent = s.game.running ? "Already running" : s.engine.exists ? "Launch in a new window" : "Engine not built yet (scripts\\build.cmd)";
  $("#hero-eyebrow").textContent = `Gran Turismo 6 · ${s.target.title_id} · v${s.target.app_ver}`;
  $("#hero-title").textContent = s.engine.exists ? "Ready to race." : "Almost there.";
  $("#hero-sub").textContent = s.engine.exists
    ? "Your game is set up. Settings apply the next time it starts."
    : "Your game files are set up. Build the PC engine to play (see the README).";
}
async function play() {
  try {
    await api("play", {});
    toast("Starting the game…");
    await refreshState();
  } catch (e) { toast(e.message, true); }
}

/* ------------------------------------------------------------------ */
/* Settings                                                            */
/* ------------------------------------------------------------------ */
function indexSchema(schema) {
  const out = {};
  for (const c of schema.categories) for (const s of c.settings) out[s.key] = { ...s, category: c.id, categoryLabel: c.label };
  return out;
}
const same = (a, b) => a === b || (typeof a === "number" && typeof b === "number" && Math.abs(a - b) < 1e-9);

function settingRow(spec, value, onChange, opts = {}) {
  const row = h("div", { class: "row", tabindex: "0", "data-key": spec.key });
  const isDefault = same(value, spec.default);
  const labelLine = h("div", { class: "row-label" }, spec.label,
    spec.warn ? h("span", { class: "warn-tag" }, "Experimental") : null,
    !isDefault && !opts.noDefaultTag ? h("button", { class: "changed", tabindex: "-1", title: "Restore the default", onclick: (e) => { e.stopPropagation(); onChange(spec.default); } }, "Changed") : null);
  const left = h("div", {}, opts.showCategory ? h("div", { class: "row-cat" }, spec.categoryLabel) : null, labelLine, spec.help ? h("div", { class: "row-help" }, spec.help) : null);
  const control = h("div", { class: "control" });
  row.adjust = () => {}; row.activate = () => {};

  if (spec.type === "choice") {
    const i = Math.max(0, spec.choices.findIndex((c) => same(c.value, value)));
    const pick = (j) => { j = (j + spec.choices.length) % spec.choices.length; if (j !== i) onChange(spec.choices[j].value); };
    const totalLen = spec.choices.reduce((n, c) => n + c.label.length, 0);
    if (spec.choices.length <= 4 && totalLen <= 26) {
      control.append(h("div", { class: "seg", role: "radiogroup", "aria-label": spec.label },
        spec.choices.map((c, j) => h("button", { tabindex: "-1", "aria-pressed": String(j === i), onclick: () => pick(j) }, c.label))));
    } else {
      control.append(h("div", { class: "cycler", "aria-label": spec.label },
        h("button", { tabindex: "-1", "aria-label": "Previous", onclick: () => pick(i - 1) }, "◀"),
        h("div", { class: "v" }, spec.choices[i].label, h("div", { class: "dots" }, spec.choices.map((_, j) => h("i", { class: j === i ? "on" : "" })))),
        h("button", { tabindex: "-1", "aria-label": "Next", onclick: () => pick(i + 1) }, "▶")));
    }
    row.adjust = (d) => { const j = i + d; if (j >= 0 && j < spec.choices.length) pick(j); };
    row.activate = () => pick(i + 1);
  } else if (spec.type === "toggle") {
    const sw = h("button", { class: "switch", role: "switch", tabindex: "-1", "aria-checked": String(!!value), "aria-label": spec.label, onclick: () => onChange(!value) });
    control.append(h("span", { class: "switch-label" }, value ? "On" : "Off"), sw);
    row.adjust = (d) => { if ((d > 0) !== !!value) onChange(d > 0); };
    row.activate = () => onChange(!value);
  } else if (spec.type === "range") {
    const pct = ((value - spec.min) / (spec.max - spec.min)) * 100;
    const out = h("output", {}, value + (spec.unit || ""));
    const input = h("input", { type: "range", min: spec.min, max: spec.max, step: spec.step || 1, value, tabindex: "-1", style: `--p:${pct}%`, "aria-label": spec.label });
    input.addEventListener("input", () => {
      out.textContent = input.value + (spec.unit || "");
      input.style.setProperty("--p", ((input.value - spec.min) / (spec.max - spec.min)) * 100 + "%");
    });
    input.addEventListener("change", () => onChange(Number(input.value)));
    control.append(h("div", { class: "range" }, input, out));
    const step = spec.step || 1;
    row.adjust = (d, big) => {
      const n = Math.min(spec.max, Math.max(spec.min, value + d * step * (big ? 10 : 1)));
      if (n !== value) onChange(n);
    };
  } else if (spec.type === "key") {
    const cap = h("button", { class: "keycap", tabindex: "-1", onclick: () => listenForKey(cap, onChange) }, value);
    control.append(cap);
    row.activate = () => listenForKey(cap, onChange);
  } else if (spec.type === "text") {
    const input = h("input", { type: "text", value: value ?? "", placeholder: spec.placeholder || "", maxlength: spec.maxlength || 200,
      pattern: spec.pattern ? spec.pattern.replace(/^\^|\$$/g, "") : null, spellcheck: "false", "aria-label": spec.label });
    input.addEventListener("change", () => { if (input.checkValidity()) onChange(input.value); else toast(`${spec.label}: ${spec.help || "not valid"}`, true); });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === "Escape") { e.stopPropagation(); input.blur(); row.focus(); } });
    control.append(input);
    row.activate = () => input.focus();
  }
  row.append(left, control);
  row.addEventListener("focus", () => row.classList.add("focused"));
  row.addEventListener("blur", () => row.classList.remove("focused"));
  row.addEventListener("click", (e) => { if (e.target === row || e.target.closest(".row-label,.row-help")) row.focus(); });
  return row;
}

/* Key capture for keyboard bindings: browser key names to the engine's. */
const KEYMAP = { ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", " ": "Space", Enter: "Enter", Tab: "Tab", Backspace: "Backspace",
  Shift: "Shift", Control: "Ctrl", Alt: "Alt", Insert: "Insert", Delete: "Delete", Home: "Home", End: "End", PageUp: "PageUp", PageDown: "PageDown",
  "'": "Apostrophe", ",": "Comma", ".": "Period", "-": "Minus", "=": "Equals", ";": "Semicolon", "/": "Slash", "`": "Backquote", "[": "LeftBracket", "\\": "Backslash", "]": "RightBracket" };
let capture = null;
function listenForKey(cap, onChange) {
  if (capture) return;
  cap.classList.add("listening"); const old = cap.textContent; cap.textContent = "Press a key";
  toast("Press a key · Esc to cancel · Delete to clear");
  capture = (e) => {
    e.preventDefault(); e.stopPropagation();
    let name = null;
    if (e.key === "Escape") name = undefined;
    else if (e.key === "Delete" && e.shiftKey === false && e.ctrlKey === false) name = "None";
    else if (KEYMAP[e.key]) name = KEYMAP[e.key];
    else if (/^[a-z0-9]$/i.test(e.key)) name = e.key.toUpperCase();
    else if (/^Key[A-Z]$/.test(e.code)) name = e.code.slice(3);
    else if (/^Digit[0-9]$/.test(e.code)) name = e.code.slice(5);
    if (name === null) { toast("That key can't be used in the game", true); return; }
    capture = null; cap.classList.remove("listening");
    if (name === undefined) { cap.textContent = old; return; }
    onChange(name);
  };
}

let pending = {}, saveTimer;
function queueSave(key, value) {
  app.settings.values[key] = value;
  pending[key] = value;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(flushSave, 250);
  renderSettingsRows(true);
}
async function flushSave() {
  const changes = pending; pending = {};
  if (!Object.keys(changes).length) return;
  try {
    app.settings = await api("settings", { changes });
    toast(app.state?.game?.running ? "Saved · applies when the game next starts" : "Saved");
  } catch (e) {
    toast(e.message, true);
    app.settings = await api("settings").catch(() => app.settings);
  }
  if (app.view === "settings") renderSettingsRows(true);
}

async function renderSettings() {
  try { app.settings = await api("settings"); }
  catch (e) { $("#setting-rows").replaceChildren(h("div", { class: "empty" }, e.message)); return; }
  const cats = app.settings.schema.categories;
  $("#cat-list").replaceChildren(...cats.map((c) => h("li", {},
    h("button", { class: "cat", role: "tab", "data-cat": c.id, "aria-selected": String(c.id === app.category && !app.search),
      onclick: () => { app.category = c.id; app.search = ""; $("#settings-search").value = ""; renderSettingsRows(); markCats(); } },
      h("span", { html: ICONS[c.icon] || "" }), c.label, h("span", { class: "count" }, String(c.settings.length))))));
  renderSettingsRows();
}
function markCats() { $$(".cat").forEach((b) => b.setAttribute("aria-selected", String(!app.search && b.dataset.cat === app.category))); }

function renderSettingsRows(keepFocus = false) {
  if (!app.settings) return;
  const focusedKey = keepFocus ? document.activeElement?.closest?.(".row")?.dataset.key : null;
  const schema = app.settings.schema, idx = indexSchema(schema);
  let specs, title, blurb, eyebrow = "Settings";
  if (app.search) {
    const q = app.search.toLowerCase();
    specs = Object.values(idx).filter((s) => (s.label + " " + (s.help || "") + " " + s.categoryLabel).toLowerCase().includes(q));
    title = `“${app.search}”`; blurb = `${specs.length} setting${specs.length === 1 ? "" : "s"} found`; eyebrow = "Search";
    $("#panel-reset").hidden = true;
  } else {
    const cat = schema.categories.find((c) => c.id === app.category) || schema.categories[0];
    specs = cat.settings.map((s) => idx[s.key]); title = cat.label; blurb = cat.blurb;
    $("#panel-reset").hidden = false;
  }
  $("#panel-eyebrow").textContent = eyebrow; $("#panel-title").textContent = title; $("#panel-blurb").textContent = blurb;
  const rows = specs.map((spec) => settingRow(spec, app.settings.values[spec.key], (v) => queueSave(spec.key, v), { showCategory: !!app.search }));
  $("#setting-rows").replaceChildren(...(rows.length ? rows : [h("div", { class: "empty" }, "Nothing matches.")]));
  $("#settings-foot").textContent = `Saved to ${app.settings.path}. Changes apply the next time the game starts; F1 in the game changes them too.`;
  if (focusedKey) $(`.row[data-key="${CSS.escape(focusedKey)}"]`)?.focus({ preventScroll: true });
}

function jumpToSetting(key) {
  const spec = indexSchema(app.settings.schema)[key];
  app.category = spec.category; app.search = "";
  showView("settings", { keepFocus: true }).then(() => { const r = $(`.row[data-key="${CSS.escape(key)}"]`); r?.focus(); r?.scrollIntoView({ block: "center" }); });
}

function initSettings() {
  let t;
  $("#settings-search").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { app.search = e.target.value.trim(); markCats(); renderSettingsRows(); }, 120); });
  $("#panel-reset").addEventListener("click", async () => {
    try { app.settings = await api("settings/reset", { category: app.category }); renderSettingsRows(); toast("Defaults restored"); }
    catch (e) { toast(e.message, true); }
  });
}

/* ------------------------------------------------------------------ */
/* Game files                                                          */
/* ------------------------------------------------------------------ */
function renderFiles() {
  const s = app.state; if (!s) return;
  $("#files-title").textContent = s.installed.ready ? "Installed and checked" : "Not set up yet";
  renderChecks($("#files-checks"), s.installed.items);
  $("#files-setup").textContent = s.installed.ready ? "Set up again" : "Set up now";
  const kv = $("#engine-kv");
  kv.replaceChildren(
    h("dt", {}, "Engine"), h("dd", {}, s.engine.exists ? `Built ${s.engine.built}` : "Not built yet"),
    h("dt", {}, "Executable"), h("dd", {}, s.engine.path),
    h("dt", {}, "Game folder"), h("dd", {}, s.root),
    h("dt", {}, "Settings"), h("dd", {}, s.settings_path),
    h("dt", {}, "Launcher"), h("dd", {}, "v" + s.version));
}

/* ------------------------------------------------------------------ */
/* Navigation: keyboard and game controller                            */
/* ------------------------------------------------------------------ */
function focusables() {
  const scope = $("#racing").hidden ? document : $("#racing");
  return $$("button:not(:disabled), input:not(:disabled), [tabindex='0']", scope)
    .filter((el) => el.offsetParent !== null && el.tabIndex >= 0 && !el.closest("[hidden]"));
}
function spatial(dir) {
  const cur = document.activeElement;
  const all = focusables();
  if (!cur || cur === document.body || !all.includes(cur)) { all[0]?.focus(); return; }
  const a = cur.getBoundingClientRect(), ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestScore = Infinity;
  for (const el of all) {
    if (el === cur) continue;
    const b = el.getBoundingClientRect(), bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const dx = bx - ax, dy = by - ay;
    const along = dir === "left" ? -dx : dir === "right" ? dx : dir === "up" ? -dy : dy;
    const across = dir === "left" || dir === "right" ? Math.abs(dy) : Math.abs(dx);
    if (along <= 4) continue;
    const score = along + across * 2.2;
    if (score < bestScore) { bestScore = score; best = el; }
  }
  if (best) { best.focus(); best.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
}
function nav(dir, big = false) {
  const el = document.activeElement;
  if (el?.classList?.contains("row")) {
    if (dir === "left" || dir === "right") { el.adjust(dir === "left" ? -1 : 1, big); return; }
    const rows = $$(".row", el.parentElement);
    const i = rows.indexOf(el) + (dir === "up" ? -1 : 1);
    if (rows[i]) { rows[i].focus(); rows[i].scrollIntoView({ block: "nearest", behavior: "smooth" }); return; }
    if (dir === "up" && app.view === "settings") { $('.cat[aria-selected="true"]')?.focus() || $("#settings-search").focus(); return; }
  }
  if (el?.classList?.contains("cat") && (dir === "up" || dir === "down")) {
    const cats = $$(".cat"); const j = cats.indexOf(el) + (dir === "up" ? -1 : 1);
    if (cats[j]) { cats[j].click(); cats[j].focus(); return; }
  }
  if (el?.classList?.contains("cat") && dir === "right") { $(".row")?.focus(); return; }
  spatial(dir);
}
function activate() {
  const el = document.activeElement;
  if (!el || el === document.body) return focusFirst();
  if (el.classList.contains("row")) return el.activate();
  if (el.tagName === "INPUT") return;
  el.click();
}
function back() {
  if (!$("#racing").hidden) return;
  if (document.activeElement?.tagName === "INPUT") { document.activeElement.blur(); return; }
  if (app.view === "setup") {
    const order = ["welcome", "source", "executable", "data", "prefs"];
    const i = order.indexOf(wiz.step);
    if (i > 0) wizGo(wiz.step === "data" && !wiz.report?.needs_executable ? "source" : order[i - 1]);
    else if (app.state?.installed.ready) showView("home");
    return;
  }
  if (app.view === "settings" && document.activeElement?.classList.contains("row")) { $('.cat[aria-selected="true"]')?.focus(); return; }
  if (app.view !== "home") showView("home");
}
function cycleTab(d) {
  const order = ["home", "settings", "files"];
  const cur = app.view === "setup" ? 0 : order.indexOf(app.view);
  showView(order[(cur + d + order.length) % order.length]);
}

document.addEventListener("keydown", (e) => {
  if (capture) return capture(e);
  const inInput = e.target.tagName === "INPUT" && e.target.type !== "range";
  const k = e.key;
  if (k === "Escape") { e.preventDefault(); return back(); }
  if (inInput) {
    if (k === "ArrowUp" || k === "ArrowDown") { e.preventDefault(); nav(k === "ArrowUp" ? "up" : "down"); }
    return;
  }
  const dirs = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
  if (dirs[k]) { e.preventDefault(); return nav(dirs[k], e.shiftKey); }
  if (k === "Enter" || k === " ") { if (e.target.classList?.contains("row") || k === "Enter") { e.preventDefault(); return activate(); } }
  if (k === "q" || k === "Q" || k === "PageUp") { e.preventDefault(); return cycleTab(-1); }
  if (k === "e" || k === "E" || k === "PageDown") { e.preventDefault(); return cycleTab(1); }
  if (k === "/" && app.view === "settings") { e.preventDefault(); $("#settings-search").focus(); }
});

/* Game controllers (standard mapping): D-pad / left stick move, A/Cross
 * selects, B/Circle goes back, LB/RB switch sections, Start plays. */
const pad = { prev: {}, held: {}, using: false };
function pollPads(t) {
  const gp = [...(navigator.getGamepads?.() || [])].find((g) => g && g.connected);
  if (gp) {
    const ax = gp.axes[0] || 0, ay = gp.axes[1] || 0;
    const state = {
      up: gp.buttons[12]?.pressed || ay < -0.6, down: gp.buttons[13]?.pressed || ay > 0.6,
      left: gp.buttons[14]?.pressed || ax < -0.6, right: gp.buttons[15]?.pressed || ax > 0.6,
      a: gp.buttons[0]?.pressed, b: gp.buttons[1]?.pressed, lb: gp.buttons[4]?.pressed, rb: gp.buttons[5]?.pressed,
      start: gp.buttons[9]?.pressed, lt: gp.buttons[6]?.pressed, rt: gp.buttons[7]?.pressed,
    };
    for (const [name, down] of Object.entries(state)) {
      const was = pad.prev[name];
      if (down && !was) { pad.held[name] = t + 380; padPress(name, state); }
      else if (down && ["up", "down", "left", "right"].includes(name) && t > pad.held[name]) { pad.held[name] = t + 90; padPress(name, state); }
    }
    pad.prev = state;
    if (!pad.using && Object.values(state).some(Boolean)) { pad.using = true; updateHints(); }
  }
  requestAnimationFrame(pollPads);
}
function padPress(name, state) {
  if (capture) return;
  if (["up", "down", "left", "right"].includes(name)) return nav(name, state.rt);
  if (name === "a") return activate();
  if (name === "b") return back();
  if (name === "lb") return cycleTab(-1);
  if (name === "rb") return cycleTab(1);
  if (name === "start" && app.view === "home" && !$("#tile-play").disabled) return play();
}
window.addEventListener("gamepadconnected", () => { pad.using = true; updateHints(); toast("Controller connected"); });
window.addEventListener("gamepaddisconnected", () => { pad.using = false; updateHints(); });

function updateHints() {
  const P = pad.using;
  const g = (k, round) => h("span", { class: "g" + (round ? " round" : "") }, k);
  const hint = (keys, label) => h("span", { class: "hint" }, ...keys, label);
  const list = [];
  if (app.view === "settings") list.push(hint([g(P ? "◀▶" : "← →")], "Change"));
  list.push(hint([g(P ? "✥" : "↑↓")], "Move"));
  list.push(hint([g(P ? "A" : "Enter", P)], "Select"));
  list.push(hint([g(P ? "B" : "Esc", P)], "Back"));
  if (app.view !== "setup") list.push(hint([g(P ? "LB" : "Q"), g(P ? "RB" : "E")], "Section"));
  if (app.view === "settings" && !P) list.push(hint([g("/")], "Search"));
  $("#hintbar").replaceChildren(...list);
}

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */
async function boot() {
  paintIcons();
  tickClock(); setInterval(tickClock, 15000);
  $$(".tab").forEach((t) => t.addEventListener("click", () => showView(t.dataset.view)));
  $$("[data-nav]").forEach((b) => b.addEventListener("click", () => showView(b.dataset.nav)));
  $$("[data-open]").forEach((b) => b.addEventListener("click", () => api("open", { what: b.dataset.open }).catch((e) => toast(e.message, true))));
  $("#tile-play").addEventListener("click", play);
  $("#files-setup").addEventListener("click", () => { showView("setup"); wizGo("source"); });
  window.addEventListener("resize", moveInk);
  initSettings();
  await refreshState();
  initSetup();
  if (!app.state) {
    $("#main").replaceChildren(h("div", { class: "empty" }, "The launcher process is not running. Start it again with Slipstream Launcher.cmd."));
    return;
  }
  showView(app.state.installed.ready ? "home" : "setup");
  if (!app.state.installed.ready) wizGo("welcome");
  setInterval(refreshState, 3000);
  setInterval(() => api("ping", {}).catch(() => {}), 5000);
  api("ping", {}).catch(() => {});
  requestAnimationFrame(pollPads);
}
boot();
