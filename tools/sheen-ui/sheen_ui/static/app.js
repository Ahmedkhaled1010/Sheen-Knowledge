"use strict";
// Everything shown is added with textContent, never as HTML, so data from workflows or tools cannot inject markup.

const TOKEN = (location.hash.match(/t=([\w-]+)/) || [])[1] || sessionStorage.getItem("sheen-token") || "";
if (TOKEN) { sessionStorage.setItem("sheen-token", TOKEN); history.replaceState(null, "", location.pathname); }
const main = document.getElementById("main"), crumbs = document.getElementById("crumbs");
const S = { state: null, bundle: null, wf: null, detail: null, plan: null, values: {}, errors: {}, timer: null };
const AUTHOR = "Ahmed Khaled";                      // shown as a byline on the first screens
const signature = () => h("div", { class: "signature" }, "Created by ", h("strong", {}, AUTHOR));

// ------------------------------------------------------------------ helpers
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, ""); else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
async function api(path, body) {
  const opt = { headers: { "X-Sheen-Token": TOKEN } };
  if (body !== undefined) { opt.method = "POST"; opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, opt); } catch (e) { throw new Error("The local server stopped. Start it again from the terminal."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const err = new Error(data.error || `Request failed (${r.status})`); err.status = r.status; throw err; }
  return data;
}
function stop() { if (S.timer) { clearTimeout(S.timer); S.timer = null; } }
function show(...nodes) { stop(); main.replaceChildren(...nodes.flat(3).filter((n) => n != null && n !== false)); window.scrollTo(0, 0); }
function setCrumbs(parts) {
  crumbs.replaceChildren(...parts.flatMap((p, i) => [i ? " › " : "", p.go ? h("a", { onclick: p.go }, p.label) : p.label]));
}
function fail(e) { show(h("div", { class: "notice bad" }, e.message || String(e)), h("button", { onclick: home }, "Back to start")); }
const chip = (s) => h("span", { class: "chip " + s }, { present: "Installed", missing: "Not installed", outdated: "Needs update", needs_input: "Needs your input", failed: "Failed" }[s] || s);
const kindLabel = { tool: "Tool", package: "Package", component: "Spec Kit", service: "Service", data: "Data", secret: "Secret", manual: "Manual" };

const badge = (name) => h("span", { class: "badge", "aria-hidden": "true" }, name.replace(/^Sheen\s+/i, "").slice(0, 2).toUpperCase());
function stepper(current) {                              // where you are in: requirements > inputs > review > run
  const names = ["Requirements", "Inputs", "Review", "Run"];
  return h("ol", { class: "stepper", "aria-label": "Progress" }, names.map((n, i) =>
    h("li", { class: i < current ? "done" : i === current ? "now" : "", "aria-current": i === current ? "step" : null }, h("span", { class: "n" }, i < current ? "✓" : String(i + 1)), n)));
}
async function loadState() {
  S.state = await api("/api/state");
  document.getElementById("project").textContent = S.state.project;
}

// ------------------------------------------------------------------ screens
async function landing() {
  try { await loadState(); } catch (e) { return fail(e); }
  const st = S.state.stats, bs = S.state.bundles;
  setCrumbs([{ label: "Home" }]);
  const stat = (n, label) => h("div", { class: "stat" }, h("div", { class: "num" }, String(n)), h("div", { class: "lab" }, label));
  const feature = (title, text) => h("div", { class: "card" }, h("h3", {}, title), h("p", {}, text));
  const how = [["Pick a workflow", "Choose your role's bundle and the workflow you need, such as a code review or a release sign-off."],
    ["See what it needs", "Sheen checks this computer and shows what is installed, missing or out of date."],
    ["Install only what is missing", "You see the list, the size and any administrator warning, and you confirm each item."],
    ["Fill in and run", "Enter the inputs, review them and start. If a person must decide, you are asked in the page."]];
  const promises = ["Nothing is installed up front.", "Nothing is installed without your confirmation.", "Tokens stay in memory for the session and are never saved or shown again.",
    "It runs only on your computer and closes itself when idle."];
  show(
    h("section", { class: "hero" },
      h("div", { class: "eyebrow" }, "Sheen"), h("h1", {}, "Sheen Knowledge"),
      h("p", { class: "tagline" }, "A reusable engineering knowledge ecosystem built with GitHub Spec Kit."),
      h("p", { class: "lead" }, "Ready-made workflows for each role. Open one, see what it needs on your computer and run it, with nothing installed until you say so."),
      h("div", { class: "row" }, h("button", { class: "primary big", onclick: home }, "Get started"),
        h("button", { class: "big", onclick: () => document.getElementById("how").scrollIntoView({ behavior: "smooth" }) }, "How it works")),
      signature()),
    h("section", { class: "stats" }, stat(st.bundles, "role bundles"), stat(st.workflows, "workflows"), stat(st.steps, "reusable steps"), stat(st.tools, "requirements it checks")),
    h("h2", {}, "What is inside"),
    h("div", { class: "grid" },
      feature("Bundles", "A set of workflows for one role, installed and used together."),
      feature("Workflows", "A repeatable process made of steps, for example a code review, a test plan check or a release approval."),
      feature("Custom steps", "Reusable checks and actions, such as a secrets scan, a test-plan check or a release record."),
      feature("Engineering standards", "Templates and guidance in the docs folder: test plans, acceptance criteria, incident reports and more."),
      feature("Quality gates", "Checks that stop on real problems, and approval steps where a person makes the decision.")),
    st.categories.length ? [h("h2", {}, "Across the whole engineering cycle"), h("div", { class: "tags" }, st.categories.map((c) => h("span", { class: "tag" }, `${c.name} · ${c.count}`)))] : null,
    h("h2", { id: "how" }, "How it works"),
    h("ol", { class: "how" }, how.map(([t, d], i) => h("li", {}, h("span", { class: "n" }, String(i + 1)), h("div", {}, h("h3", {}, t), h("p", {}, d))))),
    h("h2", {}, "Find your role"),
    h("div", { class: "grid" }, bs.map((b) => h("div", { class: "card click role", tabindex: 0, onclick: () => welcome(b), onkeydown: (e) => e.key === "Enter" && welcome(b) },
      badge(b.name), h("div", {}, h("h3", {}, b.name), h("span", { class: "sub" }, `${b.workflows.length} workflows`), h("p", {}, b.description))))),
    h("h2", {}, "Safe by design"),
    h("ul", { class: "promises" }, promises.map((p) => h("li", {}, p))),
    h("footer", { class: "foot" }, "Sheen Knowledge · Created by ", h("strong", {}, AUTHOR)));
}

async function home() {
  try { await loadState(); } catch (e) { return fail(e); }
  const bs = S.state.bundles;
  setCrumbs([{ label: "Home", go: landing }, { label: "Choose your bundle" }]);
  if (bs.length === 1) return welcome(bs[0]);
  show(h("h1", {}, "Choose your bundle"), signature(), h("p", { class: "lead" }, "A bundle is the set of workflows for one role."),
    h("div", { class: "grid" }, bs.map((b) => h("div", { class: "card click role", tabindex: 0, onclick: () => welcome(b), onkeydown: (e) => e.key === "Enter" && welcome(b) },
      badge(b.name), h("div", {}, h("h3", {}, b.name), h("span", { class: "sub" }, `v${b.version} · ${b.workflows.length} workflows`), h("p", {}, b.description))))));
}

async function welcome(b) {
  S.bundle = b;
  setCrumbs([{ label: "Bundles", go: home }, { label: b.name }]);
  const deps = h("div", {}, h("p", { class: "sub" }, "Checking what is installed on this computer…"));
  const wfs = b.workflows.map((id) => S.state.workflows.find((w) => w.id === id)).filter(Boolean);
  const benefits = [...new Set(wfs.flatMap((w) => w.benefits))].slice(0, 8);
  show(h("h1", {}, b.name), h("div", { class: "sub" }, `Version ${b.version}`), signature(), h("p", { class: "lead" }, b.description),
    h("h2", {}, "Workflows in this bundle"),
    h("ul", { class: "plain" }, wfs.map((w) => h("li", {}, h("strong", {}, w.title), w.summary ? ` – ${w.summary}` : ""))),
    benefits.length ? [h("h2", {}, "What you get"), h("ul", { class: "plain" }, benefits.map((x) => h("li", {}, x)))] : null,
    h("h2", {}, "What this bundle can use"),
    h("p", { class: "sub" }, "Nothing is installed up front. Each workflow installs only what it needs, when you choose it, and asks first."), deps,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: catalog }, "Choose a workflow")));
  try {
    const d = await api("/api/bundle?id=" + encodeURIComponent(b.id));
    deps.replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, ["Requirement", "Type", "Status", "Used by"].map((t) => h("th", {}, t)))),
      h("tbody", {}, d.dependencies.map((x) => h("tr", {}, h("td", {}, x.title, x.optional ? h("span", { class: "sub" }, " (optional)") : null), h("td", {}, kindLabel[x.kind] || x.kind),
        h("td", {}, chip(x.status), x.version ? h("span", { class: "sub" }, " " + x.version) : null), h("td", { class: "sub" }, `${x.workflows.length} workflow${x.workflows.length > 1 ? "s" : ""}`))))));
  } catch (e) { deps.replaceChildren(h("div", { class: "notice" }, e.message)); }
}

function catalog() {
  const b = S.bundle;
  setCrumbs([{ label: "Bundles", go: home }, { label: b.name, go: () => welcome(b) }, { label: "Workflows" }]);
  const wfs = b.workflows.map((id) => S.state.workflows.find((w) => w.id === id)).filter(Boolean);
  const list = h("div", {});
  const draw = (q) => {
    const cats = {};
    wfs.filter((w) => (w.title + " " + w.summary + " " + w.category).toLowerCase().includes(q.toLowerCase())).forEach((w) => (cats[w.category] = cats[w.category] || []).push(w));
    list.replaceChildren(...(Object.keys(cats).length ? Object.entries(cats).flatMap(([c, ws]) => [h("h2", {}, c),
      h("div", { class: "grid" }, ws.map((w) => h("div", { class: "card click", tabindex: 0, onclick: () => workflow(w.id), onkeydown: (e) => e.key === "Enter" && workflow(w.id) },
        h("h3", {}, w.title), h("span", { class: "sub" }, `v${w.version} · ${w.inputs} input${w.inputs === 1 ? "" : "s"}`), h("p", {}, w.summary))))]) : [h("p", { class: "sub" }, "No workflow matches.")]));
  };
  show(h("h1", {}, "Choose a workflow"), h("input", { type: "text", class: "search", placeholder: "Search…", "aria-label": "Search workflows", oninput: (e) => draw(e.target.value) }), list);
  draw("");
}

async function workflow(id) {
  S.wf = id; S.errors = {};
  show(h("p", {}, "Checking requirements…"));
  try { [S.detail, S.plan] = await Promise.all([api("/api/workflow?id=" + encodeURIComponent(id)), api("/api/plan?id=" + encodeURIComponent(id))]); } catch (e) { return fail(e); }
  const d = S.detail, p = S.plan;
  setCrumbs([{ label: "Bundles", go: home }, { label: S.bundle ? S.bundle.name : "Bundle", go: catalog }, { label: d.title }]);
  const secretsBox = h("div", {});
  const needSecrets = d.run_secrets.filter((s) => !s.given && !s.optional);
  const optionalSecrets = d.run_secrets.filter((s) => !s.given && s.optional);
  [...needSecrets, ...optionalSecrets].forEach((s) => secretsBox.append(secretField(s.name, s.title + (s.optional ? " (optional)" : ""), "It is kept in memory for this session only and is never saved or shown again.")));
  const hasInstall = p.to_install.length > 0 || p.manual.length > 0;
  show(stepper(0), h("h1", {}, d.title), h("div", { class: "sub" }, `Version ${d.version} · ${d.category}`), h("p", { class: "lead" }, d.summary),
    d.solves ? h("p", {}, h("strong", {}, "Solves: "), d.solves) : null,
    d.benefits.length ? h("ul", { class: "plain" }, d.benefits.map((x) => h("li", {}, x))) : null,
    h("h2", {}, "Requirements on this computer"), depTable(p),
    p.blockers.length ? h("div", { class: "notice bad" }, p.blockers) : null,
    p.manual.length ? h("div", { class: "notice" }, "You need to set up yourself: ", p.items.filter((i) => p.manual.includes(i.id)).map((i) => h("div", {}, h("strong", {}, i.title), i.instructions ? " – " + i.instructions : ""))) : null,
    d.run_secrets.some((s) => !s.given) ? [h("h2", {}, "Access tokens"), secretsBox] : null,
    h("div", { class: "row" },
      p.to_install.length ? h("button", { class: "primary", disabled: p.blockers.length > 0, onclick: () => installScreen() }, "Review and install what is missing") : null,
      h("button", { class: hasInstall || needSecrets.length ? "" : "primary", onclick: () => proceed(needSecrets), disabled: hasInstall }, "Continue to inputs"),
      h("button", { onclick: workflowRecheck }, "Check again")));
}
const workflowRecheck = () => workflow(S.wf);

function depTable(p) {
  return h("table", {}, h("thead", {}, h("tr", {}, ["Requirement", "Status", "Detail"].map((t) => h("th", {}, t)))),
    h("tbody", {}, p.items.filter((i) => i.kind !== "component" || i.status !== "present" || true).map((i) => h("tr", {},
      h("td", {}, i.title, i.optional ? h("span", { class: "sub" }, " (optional)") : null, h("div", { class: "sub" }, kindLabel[i.kind] || i.kind)),
      h("td", {}, chip(i.status), i.version ? h("span", { class: "sub" }, " " + i.version) : null),
      h("td", { class: "sub" }, i.status === "present" ? "" : i.detail || "")))));
}

function secretField(name, label, help) {
  const input = h("input", { type: "password", autocomplete: "off", "aria-label": label, "data-secret": name });
  const status = h("span", { class: "sub" });
  const save = async () => {
    if (!input.value) return;
    try { await api("/api/secret", { name, value: input.value }); input.value = ""; status.textContent = "Saved for this session."; } catch (e) { status.textContent = e.message; }
  };
  return h("div", { class: "field" }, h("label", {}, label), input, h("div", { class: "help" }, help),
    h("div", { class: "row tight" }, h("button", { onclick: save }, "Use for this session"), status));
}

async function proceed(needSecrets) {
  for (const inp of main.querySelectorAll("input[data-secret]")) {          // anything typed but not yet submitted
    if (inp.value) { try { await api("/api/secret", { name: inp.dataset.secret, value: inp.value }); inp.value = ""; } catch (e) { return fail(e); } }
  }
  const d = await api("/api/workflow?id=" + encodeURIComponent(S.wf));
  if (d.run_secrets.some((s) => !s.given && !s.optional)) { return workflow(S.wf); }
  inputsScreen();
}

// ------------------------------------------------------------------ install
function installScreen() {
  const p = S.plan, byId = Object.fromEntries(p.items.map((i) => [i.id, i]));
  const checks = {}, persist = {};
  const rows = p.steps.map((st) => {
    const it = byId[st.item] || {};
    const cb = h("input", { type: "checkbox", checked: !st.blocker, disabled: !!st.blocker, "aria-label": `Install ${st.title}` });
    checks[st.item] = cb;
    let pathBox = null;
    if (it.provider === "download-zip") { pathBox = h("input", { type: "checkbox" }); persist[st.item] = pathBox; }
    return h("tr", {}, h("td", {}, cb), h("td", {}, h("strong", {}, st.title), h("div", { class: "sub" }, (st.notes || []).join(" ")),
      (st.commands || []).map((c) => h("div", { class: "cmd" }, c)),
      pathBox ? h("label", { class: "sub" }, pathBox, " Also add it to my user PATH (changes your user environment)") : null,
      st.admin !== "false" ? h("div", { class: "notice" }, st.admin === "true" ? "This needs administrator rights. Windows will ask you to approve." : "This may ask for administrator rights.") : null,
      st.blocker ? h("div", { class: "notice bad" }, st.blocker) : null), h("td", { class: "sub" }, st.size_mb ? `~${st.size_mb} MB` : ""));
  });
  const pass = (p.install_secrets || []).map((n) => secretField(n, "Passphrase for " + n, "Needed to create your signing key. Remember it: it is not stored."));
  setCrumbs([{ label: "Bundles", go: home }, { label: S.detail.title, go: workflowRecheck }, { label: "Install" }]);
  show(stepper(0), h("h1", {}, "Install what this workflow needs"),
    h("p", { class: "lead" }, `About ${p.total_size_mb} MB in total. Only the ticked items are installed, nothing else on your computer is changed.`),
    h("table", {}, h("tbody", {}, rows)), pass.length ? [h("h2", {}, "Passphrase"), pass] : null,
    h("div", { class: "row" }, h("button", { class: "primary", onclick: async () => {
      for (const inp of main.querySelectorAll("input[data-secret]")) if (inp.value) await api("/api/secret", { name: inp.dataset.secret, value: inp.value });
      const confirmed = Object.keys(checks).filter((k) => checks[k].checked);
      if (!confirmed.length) return;
      try { const r = await api("/api/install", { id: S.wf, confirmed, machine_scope: [], persist_path: Object.keys(persist).filter((k) => persist[k].checked && checks[k].checked) }); installProgress(r.job); } catch (e) { fail(e); }
    } }, "Install selected"), h("button", { onclick: workflowRecheck }, "Cancel")));
}

function installProgress(job) {
  const log = h("div", { class: "log" }), box = h("div", {}), done = h("div", {});
  show(h("h1", {}, "Installing…"), box, log, done);
  let offset = 0;
  const line = (cls, text) => log.append(h("div", { class: cls }, text));
  const poll = async () => {
    let r;
    try { r = await api(`/api/job?id=${job}&since=${offset}`); } catch (e) { return fail(e); }
    offset += r.events.length;
    for (const e of r.events) {
      if (e.type === "item_started") line("", "⏳ " + e.message);
      else if (e.type === "progress" || e.type === "output") line("mute", e.message || "");
      else if (e.type === "item_done") line("ok", "✔ " + e.message);
      else if (e.type === "item_skipped") line("mute", "– " + e.message);
      else if (e.type === "item_failed") line("bad", "✖ " + e.message);
      else if (e.type === "needs_decision") decision(job, e, box);
      else if (e.type === "summary") line(e.ready ? "ok" : "bad", e.message);
      else if (e.message) line("mute", e.message);
    }
    if (r.status === "running") { S.timer = setTimeout(poll, 700); return; }
    const res = r.result || {};
    done.replaceChildren(...(res.followups || []).map((f) => h("div", { class: "notice" }, f.message || f.note || "Follow-up needed: " + (f.item || ""))),
      h("div", { class: "notice " + (res.ready ? "ok" : "bad") }, res.ready ? "Everything this workflow needs is now in place." : "Some requirements are still missing. Fix them and check again."),
      h("div", { class: "row" }, h("button", { class: "primary", onclick: workflowRecheck }, res.ready ? "Continue" : "Back to requirements")));
  };
  poll();
}

function decision(job, e, box) {
  const label = { retry: "Try again", skip: "Skip this one", stop: "Stop here", allow_machine: "Install for all users (asks for administrator rights)" };
  box.replaceChildren(h("div", { class: "notice bad" }, h("strong", {}, "Something needs your decision. "), e.message,
    e.needs === "machine-scope" ? h("div", {}, "A per-user install is not possible for this item. Installing for all users needs administrator approval from Windows.") : null,
    h("div", { class: "row" }, e.options.map((o) => h("button", { class: o === "retry" ? "primary" : "", onclick: async () => { box.replaceChildren(); await api("/api/job/answer", { id: job, choice: o }); } }, label[o])))));
}

// ------------------------------------------------------------------ inputs
async function inputsScreen() {
  const d = S.detail;
  const vals = (S.values[S.wf] = S.values[S.wf] || {});
  const shown = d.inputs.filter((i) => !i.internal);
  try {                                                                     // fill in what can be detected, never over something already typed
    const det = await api("/api/detect?id=" + encodeURIComponent(S.wf));
    for (const [k, v] of Object.entries(det.values)) if (vals[k] === undefined) vals[k] = v;
  } catch (e) { /* detection is optional */ }
  setCrumbs([{ label: "Bundles", go: home }, { label: d.title, go: workflowRecheck }, { label: "Inputs" }]);
  const fields = {};
  const form = shown.map((i) => {
    const w = i.ui.widget, label = i.ui.label || i.name.replace(/[-_]/g, " ");
    let el;
    const cur = vals[i.name] !== undefined ? vals[i.name] : i.default;
    if (w === "checkbox") el = h("input", { type: "checkbox", checked: cur === true || cur === "true" });
    else if (w === "dropdown") el = h("select", {}, ...(i.required && cur ? [] : [h("option", { value: "" }, "— choose —")]), (i.enum || []).map((o) => h("option", { value: o, selected: String(cur) === String(o) }, String(o))));
    else if (w === "multiline") { el = h("textarea", { placeholder: i.ui.placeholder }); el.value = cur == null ? "" : cur; }
    else { el = h("input", { type: w === "number" ? "number" : "text", placeholder: i.ui.placeholder, value: cur == null ? "" : String(cur) }); }
    fields[i.name] = el;
    const holder = h("div", { class: "field" }, h("label", {}, label, i.required ? h("span", { class: "sub" }, " (required)") : h("span", { class: "sub" }, " (optional)")), el,
      i.ui.help ? h("div", { class: "help" }, i.ui.help) : null, h("div", { class: "err", id: "err-" + i.name, role: "alert" }));
    if (w === "file") api("/api/files?glob=" + encodeURIComponent(i.ui.glob || "*")).then((r) => {
      if (!r.files.length) return;
      const dl = h("datalist", { id: "dl-" + i.name }, r.files.map((f) => h("option", { value: f })));
      el.setAttribute("list", dl.id); holder.append(dl);
    }).catch(() => {});
    return holder;
  });
  const collect = () => {
    for (const i of shown) { const el = fields[i.name]; vals[i.name] = i.ui.widget === "checkbox" ? el.checked : el.value; }
    sessionStorage.setItem("sheen-values", JSON.stringify(S.values));           // only workflow inputs; secrets never go in here
  };
  const check = async () => {
    collect();
    const r = await api("/api/validate", { id: S.wf, values: vals });
    for (const i of shown) { const m = r.errors[i.name] || ""; document.getElementById("err-" + i.name).textContent = m; fields[i.name].classList.toggle("bad", !!m); }
    const firstBad = shown.find((i) => r.errors[i.name]);
    if (firstBad) fields[firstBad.name].focus();
    return Object.keys(r.errors).length === 0;
  };
  show(stepper(1), h("h1", {}, d.title), h("p", { class: "lead" }, "Fill in the details for this run."), shown.length ? form : h("p", {}, "This workflow needs no inputs."),
    h("div", { class: "row" }, h("button", { onclick: () => { collect(); workflow(S.wf); } }, "Back"), h("button", { class: "primary", onclick: async () => { try { if (await check()) review(); } catch (e) { fail(e); } } }, "Review")));
}

// ------------------------------------------------------------------ review + run
function review() {
  const d = S.detail, vals = S.values[S.wf] || {};
  const rows = d.inputs.filter((i) => !i.internal).map((i) => h("tr", {}, h("td", {}, i.ui.label || i.name), h("td", {}, String(vals[i.name] === undefined || vals[i.name] === "" ? "(not set)" : vals[i.name]))));
  setCrumbs([{ label: "Bundles", go: home }, { label: d.title, go: workflowRecheck }, { label: "Review" }]);
  show(stepper(2), h("h1", {}, "Review and start"), h("p", { class: "lead" }, `You are about to run “${d.title}” in ${S.state.project}.`),
    rows.length ? h("table", {}, h("tbody", {}, rows)) : null,
    d.gates.length ? h("div", { class: "notice" }, "This workflow pauses for your approval at " + d.gates.length + " point(s). You will be asked here.") : null,
    d.gates.some((g) => !g.supported) ? h("div", { class: "notice bad" }, "An approval step in this workflow cannot be answered in this window yet. When it is reached, the run will tell you how to finish it in a terminal.") : null,
    h("div", { class: "row" }, h("button", { onclick: inputsScreen }, "Back"),
      h("button", { class: "primary", onclick: async () => { try { const r = await api("/api/run", { id: S.wf, values: S.values[S.wf] || {} }); runScreen(r.run); } catch (e) { fail(e); } } }, "Start the workflow")));
}

function runScreen(key) {
  const log = h("div", { class: "log" }), gate = h("div", {}), foot = h("div", {}), title = h("h1", {}, "Running…");
  const cancel = h("button", { onclick: async () => { await api("/api/run/cancel", { id: key }); } }, "Cancel run");
  setCrumbs([{ label: "Bundles", go: home }, { label: S.detail.title }, { label: "Run" }]);
  show(stepper(3), title, log, gate, h("div", { class: "row" }, cancel), foot);
  let offset = 0;
  const line = (cls, t) => log.append(h("div", { class: cls }, t));
  const poll = async () => {
    let r;
    try { r = await api(`/api/run?id=${key}&since=${offset}`); } catch (e) { return fail(e); }
    offset += r.events_list.length;
    for (const e of r.events_list) {
      if (e.type === "step_started") line("", `⏳ ${e.step} (${e.step_type || "step"})`);
      else if (e.type === "step_completed") {
        if (e.status === "paused") line("mute", `⏸ ${e.step}: waiting for your decision`);
        else if (e.status === "failed") line("bad", `✖ ${e.step}: not accepted`);
        else line("ok", `✔ ${e.step}`);
      }
      else if (e.type === "step_failed") line("bad", `✖ ${e.step}: ${e.message || "failed"}`);
      else if (e.type === "gate_answered") line("mute", `You answered “${e.choice}”.`);
      else if (e.type === "gate") showGate(key, e, gate);
      else if (e.type === "finished") line(e.status === "completed" ? "ok" : "bad", e.status === "completed" ? "Finished." : `Run ${e.status}. ${e.message || ""}`);
    }
    if (r.status !== "paused") gate.replaceChildren();
    if (!r.finished) { S.timer = setTimeout(poll, 800); return; }
    cancel.remove();
    title.textContent = { completed: "Completed", failed: "Failed", aborted: "Stopped at an approval", cancelled: "Cancelled", error: "Could not run" }[r.status] || r.status;
    foot.replaceChildren(h("div", { class: "notice " + (r.status === "completed" ? "ok" : "bad") }, r.status === "completed" ? "The workflow finished. Each step's findings are saved in the run details (see the run id below)." : (r.error || "The run did not complete.")),
      r.run_id ? h("p", { class: "sub" }, "Run id: " + r.run_id + " (details in .specify/workflows/runs)") : null,
      h("div", { class: "row" }, h("button", { onclick: () => workflow(S.wf) }, "Back to this workflow"), h("button", { class: "primary", onclick: catalog }, "Choose another workflow")),
      ["completed", "failed", "aborted"].includes(r.status) ? feedbackCard(key) : null);
  };
  poll();
}

// Optional and skippable: shown under the result once a run has finished. Nothing is sent until the person presses Send.
function feedbackCard(key) {
  const picked = {};
  const note = h("textarea", { maxlength: "300", placeholder: "What went wrong? (optional, max 300 characters)" });
  const noteBox = h("div", { class: "hide" }, h("div", { class: "help" }, "Please do not type passwords, tokens or personal data."), note);
  const send = h("button", { class: "primary", disabled: true }, "Send feedback");
  const card = h("div", { class: "card feedback" });
  const choice = (name, options) => h("div", { class: "choices" }, options.map(([value, label]) => h("label", {}, h("input", { type: "radio", name, value, onchange: () => {
    picked[name] = value; noteBox.className = picked.problem === "yes" ? "" : "hide"; send.disabled = !(picked.helped && picked.problem);
  } }), " " + label)));
  send.addEventListener("click", async () => {
    send.disabled = true;
    try {
      const r = await api("/api/feedback", { id: key, helped: picked.helped, problem: picked.problem, note: picked.problem === "yes" ? note.value : "" });
      card.replaceChildren(h("p", {}, "Thank you. Saved on this computer only, in " + r.file + "." + (r.note_changed ? " Something that looked like private data was removed from your note." : "")));
    } catch (e) { card.append(h("div", { class: "notice bad" }, e.message)); send.disabled = false; }
  });
  card.append(h("h3", {}, "How did it go? (optional)"),
    h("div", { class: "field" }, h("label", {}, "Did this workflow help you?"), choice("helped", [["yes", "Yes"], ["partial", "Partially"], ["no", "No"]])),
    h("div", { class: "field" }, h("label", {}, "Did you encounter any problems?"), choice("problem", [["no", "No"], ["yes", "Yes"]]), noteBox),
    h("div", { class: "row" }, send, h("button", { onclick: () => card.remove() }, "Skip")),
    h("div", { class: "help" }, "Stays on this computer. No inputs, files or secrets are included."));
  return card;
}

function showGate(key, g, box) {
  const buttons = g.supported ? g.options.map((o) => h("button", { class: /approve|yes|ok|accept/i.test(o) ? "primary" : "", onclick: async () => {
    box.querySelectorAll("button").forEach((b) => (b.disabled = true));
    try { await api("/api/run/answer", { id: key, choice: o }); } catch (e) { box.append(h("div", { class: "notice bad" }, e.message)); box.querySelectorAll("button").forEach((b) => (b.disabled = false)); }
  } }, o)) : [];
  box.replaceChildren(h("div", { class: "card" }, h("h3", {}, "Your decision is needed"), h("p", {}, g.message),
    g.file ? [h("div", { class: "sub" }, "File to review: " + (g.file_name || "")), h("pre", {}, g.file)] : null,
    g.supported ? h("div", { class: "row" }, buttons) : h("div", { class: "notice bad" }, "This approval cannot be answered here yet. Finish it in a terminal with: specify workflow resume (see the run id below).")));
}

try { const saved = JSON.parse(sessionStorage.getItem("sheen-values") || "{}"); if (saved && typeof saved === "object") S.values = saved; } catch (e) { /* ignore */ }
document.getElementById("brand").addEventListener("click", landing);
landing();
