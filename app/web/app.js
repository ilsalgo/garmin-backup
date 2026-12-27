"use strict";
const $ = (id) => document.getElementById(id);
const key = document.querySelector("meta[name=app-key]").content;
let state = null, rows = [], shown = 50, forceForm = false, mfaWait = false, filled = false;
let zip = "", xFolder = "", lastSaved = -1, lastFolder = null;

const TEXT = {
  backup: { listing: "Leggo l'elenco delle attività", found: "attività trovate", downloading: "Scarico i file", unit: "file", done: "Backup completato", partial: "Completato con errori", stopped: "Backup fermato", error: "Backup interrotto", errors: "Non scaricati", next: " Verranno ritentati al prossimo backup." },
  import: { listing: "Leggo lo zip di Garmin", found: "file di attività trovati", downloading: "Salvo i file", unit: "file", done: "Importazione completata", partial: "Importazione completata", stopped: "Importazione fermata", error: "Importazione interrotta", errors: "Senza file nello zip", next: " Verranno cercate online al prossimo backup." },
  excel: { listing: "Preparo il foglio Excel", found: "", downloading: "Leggo i dati dei file FIT", unit: "attività", done: "Foglio Excel pronto", partial: "Foglio Excel pronto", stopped: "Foglio Excel non modificato", error: "Foglio Excel non aggiornato", errors: "File FIT non leggibili", next: " Nel foglio hanno solo i dati principali." },
};

async function api(path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, body === undefined ? {} :
      { method: "POST", headers: { "X-App-Key": key, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new Error("L'app è stata chiusa. Riavviala con avvia.sh e ricarica la pagina."); }
  const data = await r.json();
  if (!r.ok) throw new Error(data.error);
  return data;
}
function notice(text) { $("notice").textContent = text || ""; $("notice").hidden = !text; if (text) $("notice").scrollIntoView({ block: "nearest" }); }

// Esegue un'azione disabilitando il pulsante, per evitare doppi invii (e doppi login).
async function act(button, busy, fn) {
  const label = button.textContent;
  button.disabled = true; if (busy) button.textContent = busy;
  notice("");
  let error = "";
  try { await fn(); } catch (e) { error = e.message; }
  button.disabled = false; button.textContent = label;
  await refresh();
  if (error) notice(error);
}

function render() {
  const { connected, savedLogin, settings, job } = state;
  const active = !!job && ["listing", "downloading"].includes(job.status);
  $("who").textContent = connected ? "Collegato" + (state.name ? ": " + state.name : "") : "Non collegato";
  $("access").hidden = connected;
  $("saved").hidden = !savedLogin || forceForm || mfaWait;
  $("login").hidden = mfaWait || (savedLogin && !forceForm);
  $("mfa").hidden = !mfaWait;
  $("options").hidden = !connected || active;
  $("import").hidden = $("excel").hidden = $("place").hidden = active;
  $("folder").textContent = settings.folder;
  if (!filled) {
    zip = settings.zip; xFolder = settings.excelFolder;
    $("excel").elements.name.value = settings.excelName; $("excel").elements.auto.checked = settings.excelAuto;
    const f = $("options").elements;
    f.pace.value = settings.pace;
    for (const c of f.formats) c.checked = settings.formats.includes(c.value);
    filled = true;
  }
  $("zip").textContent = zip || "Nessun file scelto"; $("x-folder").textContent = xFolder;
  $("progress").hidden = !job;
  if (job) {
    const T = TEXT[job.kind];
    $("p-title").textContent = active ? (job.paused ? "In pausa" : T[job.status])
      : job.status === "done" && job.errorCount ? T.partial : T[job.status];
    const bar = $("bar");
    bar.hidden = !active;
    if (job.status === "listing") bar.removeAttribute("value"); else { bar.max = job.total || 1; bar.value = job.done; }
$("p-count").textContent = !active ? job.message : job.status === "listing" ? (T.found ? `${job.found} ${T.found}` : "") : `${job.done} di ${job.total} ${T.unit}`;
    $("p-current").textContent = job.current; $("p-current").hidden = !active;
    $("p-buttons").hidden = !active;
    $("pause").textContent = job.paused ? "Riprendi" : "Pausa";
    $("p-errors").hidden = !job.errorCount;
    $("p-errors").querySelector("summary").textContent = T.errors + ": " + job.errorCount + "." + T.next;
    $("p-errors").querySelector("ul").replaceChildren(...job.errors.map((e) => {
      const li = document.createElement("li"); li.textContent = `${e.activity} (${e.format.toUpperCase()}): ${e.error}`; return li;
    }));
  }
}

function duration(s) { const m = Math.round(s / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`; }
function renderRows() {
  const q = $("search").value.trim().toLowerCase();
  const hit = rows.filter((r) => !q || `${r.name} ${r.sport} ${r.start}`.toLowerCase().includes(q));
  const sum = (k) => rows.reduce((t, r) => t + r[k], 0), it = (n) => Math.round(n).toLocaleString("it-IT", { useGrouping: "always" });
  $("totals").hidden = !rows.length;
  $("t-n").textContent = it(rows.length); $("t-km").textContent = it(sum("km")); $("t-h").textContent = it(sum("seconds") / 3600);
  $("a-count").textContent = rows.length ? `(${q ? hit.length + " di " : ""}${rows.length})` : "";
  $("search").hidden = !rows.length;
  $("a-empty").hidden = hit.length > 0;
  $("a-empty").textContent = rows.length ? "Nessun risultato." : "Ancora nessuna attività salvata.";
  $("a-table").hidden = !hit.length;
  $("more").hidden = hit.length <= shown;
  $("a-table").tBodies[0].replaceChildren(...hit.slice(0, shown).map((r) => {
    const tr = document.createElement("tr");
    const types = [...new Set(r.files.map((f) => f.split(".").pop().toUpperCase()))].join(", ");
    [r.start.slice(0, 16), r.sport, r.name, r.km ? r.km.toFixed(1).replace(".", ",") : "", duration(r.seconds), types].forEach((v, i) => {
      const td = document.createElement("td"); td.textContent = v; if (i === 3 || i === 4) td.className = "n";
      if (i === 1) { const dot = document.createElement("i"); dot.className = "dot g-" + r.group; td.prepend(dot); }
      if (i === 5) td.title = r.files.join("\n"); tr.append(td);
    });
    return tr;
  }));
}

async function refresh() {
  try {
    state = await api("state");
    render();
    const saved = state.job ? state.job.saved : 0, folder = state.settings.folder;
    const active = state.job && ["listing", "downloading"].includes(state.job.status);
    if (folder !== lastFolder || saved < lastSaved || saved - lastSaved >= (active ? 10 : 1)) {
      rows = (await api("archive")).rows; lastSaved = saved; lastFolder = folder; renderRows();
    }
  } catch (e) { notice(e.message); }
}

$("use-saved").onclick = (e) => act(e.target, "Collegamento…", () => api("saved-login", {}));
$("other").onclick = () => { forceForm = true; render(); };
$("login").onsubmit = (e) => {
  e.preventDefault(); const f = e.target.elements;
  act(e.submitter, "Accesso in corso…", async () => {
    try { mfaWait = (await api("login", { email: f.email.value, password: f.password.value })).mfa; }
    finally { f.password.value = ""; }
  });
};
$("mfa").onsubmit = (e) => {
  e.preventDefault(); const f = e.target.elements;
  act(e.submitter, "Verifica…", async () => {
    try { await api("mfa", { code: f.code.value }); }
    finally { mfaWait = false; forceForm = true; f.code.value = ""; }
  });
};
$("options").onchange = (e) => { if (e.target.name === "mode") $("filters").hidden = e.target.value !== "filter"; };
$("options").onsubmit = (e) => {
  e.preventDefault(); const d = new FormData(e.target);
  act(e.submitter, "Avvio…", () => api("start", { mode: d.get("mode"), from: d.get("from"), to: d.get("to"),
    groups: d.getAll("groups"), formats: d.getAll("formats"), pace: d.get("pace") }));
};
$("import").onsubmit = (e) => {
  e.preventDefault();
  act(e.submitter, "Avvio…", () => { if (!zip) throw new Error("Scegli prima il file zip."); return api("import", { path: zip }); });
};
const excelData = () => { const f = $("excel").elements; return { folder: xFolder, name: f.name.value, auto: f.auto.checked }; };
$("excel").onsubmit = (e) => { e.preventDefault(); act(e.submitter, "Avvio…", () => api("excel", excelData())); };
$("excel").onchange = () => act($("pick-excel"), "", () => api("excel-settings", excelData()));

// Finestra per navigare tra le cartelle. choose(cartella, file) viene chiamata alla scelta.
let pick = null;
function openPicker(opts) { pick = opts; $("pk-title").textContent = opts.title; $("pk-ok").hidden = $("pk-new").hidden = !!opts.fileOnly; $("picker").showModal(); browse(opts.start); }
function pickMsg(text) { $("pk-msg").textContent = text || ""; $("pk-msg").hidden = !text; }
async function browse(path) {
  let d;
  try { d = await api("browse", { path, ext: pick.ext || "" }); } catch (e) { return pickMsg(e.message); }
  pick.path = d.path; $("pk-path").textContent = d.path;
  $("pk-up").disabled = !d.parent; $("pk-up").onclick = () => browse(d.parent);
  $("pk-ok").disabled = !d.writable; $("pk-new").elements.name.disabled = $("pk-new").querySelector("button").disabled = !d.writable;
  pickMsg(d.error || (!pick.fileOnly && !d.writable ? "Qui non si può scrivere: entra in una sottocartella." : ""));
  $("pk-places").replaceChildren(...d.places.map((p) => {
    const b = document.createElement("button"); b.type = "button"; b.textContent = p.name;
    b.onclick = () => p.path ? browse(p.path) : pickMsg(`${p.name} non è ancora visibile: apri l'app File del Chromebook, fai clic destro su ${p.name === "Google Drive" ? "«Il mio Drive» (o su una sua cartella)" : "«" + p.name + "»"}, scegli «Condividi con Linux» e riprova.`);
    return b;
  }));
  const item = (text, cls, fn) => { const li = document.createElement("li"), b = document.createElement("button"); b.type = "button"; b.className = cls; b.textContent = text; b.onclick = fn; li.append(b); return li; };
  const items = [...d.dirs.map((n) => item(n, "dir", () => browse(d.path + "/" + n))),
    ...d.files.map((f) => item(`${f.name} (${(f.size / 1048576).toFixed(1).replace(".", ",")} MB)`, "file", () => finish(d.path, f.name)))];
  if (!items.length) { const li = document.createElement("li"); li.className = "hint"; li.textContent = pick.ext ? "Nessuna cartella e nessun file " + pick.ext : "Nessuna sottocartella"; items.push(li); }
  $("pk-list").replaceChildren(...items); $("pk-list").scrollTop = 0;
}
async function finish(folder, file) { const p = pick; $("picker").close(); await p.choose(folder, file); }
$("pk-ok").onclick = () => finish(pick.path, "");
$("pk-cancel").onclick = () => $("picker").close();
$("pk-new").onsubmit = async (e) => {
  e.preventDefault(); const f = e.target.elements.name;
  try { const r = await api("mkdir", { path: pick.path, name: f.value }); f.value = ""; await browse(r.path); } catch (err) { pickMsg(err.message); }
};
$("pick-folder").onclick = () => openPicker({ title: "Dove salvare l'archivio", start: state.settings.folder,
  choose: (dir) => act($("pick-folder"), "", () => api("folder", { path: dir })) });
$("pick-zip").onclick = () => openPicker({ title: "Scegli lo zip di Garmin", ext: ".zip", fileOnly: true,
  start: zip ? zip.slice(0, zip.lastIndexOf("/")) : (state.settings.folder),
  choose: (dir, file) => { zip = dir + "/" + file; render(); } });
$("pick-excel").onclick = () => openPicker({ title: "Dove salvare il foglio Excel", ext: ".xlsx", start: xFolder,
  choose: (dir, file) => { xFolder = dir; if (file) $("excel").elements.name.value = file; render(); return $("excel").onchange(); } });
$("pause").onclick = (e) => act(e.target, "", () => api(state.job.paused ? "resume" : "pause", {}));
$("stop").onclick = (e) => act(e.target, "", () => api("stop", {}));
$("open-folder").onclick = (e) => act(e.target, "", () => api("open-folder", {}));
$("search").oninput = () => { shown = 50; renderRows(); };
$("more").onclick = () => { shown += 100; renderRows(); };

(async function loop() { await refresh(); setTimeout(loop, 1000); })();
