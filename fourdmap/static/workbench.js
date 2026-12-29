/** Workbench 2.0 shell. Presentation only. Author: Aziel Eliab only. */
import { createFlatMap } from "/static/flatmap.js";

const $ = (id) => document.getElementById(id);
const STORE_KEY = "4dmap-workspace-v2";
const THEME_KEY = "4dmap-theme";

const state = {
  mode: "research",
  theme: new URLSearchParams(location.search).get("theme") || localStorage.getItem(THEME_KEY) || "aziel_dark",
  view: "V01",
  projection: "globe",
  requested: ["carto.land", "carto.borders"],
  generation: 0,
  snapshotRoot: "genesis",
  year: 1914,
  playing: false,
  compare: false,
  catalog: null,
  tree: null,
  selected: null,
  reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
};

let flat = null;
let playTimer = 0;

function workspaceObject() {
  const cam = currentCamera();
  return {
    schema: "4dm.workspace.v2",
    workspace_id: state.workspaceId || (state.workspaceId = crypto.randomUUID()),
    mode: state.mode,
    camera: { projection: state.projection, center: cam.center, scale: cam.scale, bearing: cam.bearing || 0, pitch: cam.pitch || 0 },
    style: { base: state.view, theme: state.theme, overrides: {} },
    time: { basis: $("time-basis") ? $("time-basis").value : "civil", interval: String(state.year), root: state.snapshotRoot, precision: "year" },
    requested_layers: state.requested.slice(),
    layer_style: {},
    layer_order: state.requested.slice(),
    filters: { q: $("layer-search") ? $("layer-search").value : "" },
    comparison: state.compare ? { mode: "split" } : null,
    selected_feature_ids: state.selected ? [state.selected] : [],
    saved_case_refs: [],
    annotation_refs: [],
    registry_version: "4DM-LAYER-CONTRACT-2.0",
    created_at: new Date().toISOString(),
  };
}

function currentCamera() {
  if (state.projection === "flat" && flat) return flat.getCamera();
  if (window.FourDMapGlobe) return window.FourDMapGlobe.getCamera();
  return { center: [10, 18], scale: 4.6 };
}

async function loadNewsEvents() {
  const list = $("news-events-list");
  if (!list) return;
  try {
    const res = await fetch("/v1/aznews/events?sort=date");
    const data = await res.json();
    const events = Array.isArray(data.events) ? data.events : [];
    list.replaceChildren();
    if (!events.length) {
      const empty = document.createElement("li");
      empty.textContent = "No daily or historical news events are stored yet.";
      list.appendChild(empty);
      return;
    }
    for (const event of events.slice(0, 24)) {
      const item = document.createElement("li");
      const badge = document.createElement("span");
      badge.className = "impact-badge";
      badge.dataset.impact = String(event.impact || "");
      badge.textContent = String(event.impact || "");
      badge.title = event.impact_label ? `Impact ${event.impact}: ${event.impact_label}` : "Impact";
      const title = document.createElement("span");
      title.textContent = event.title || event.canonical_title_norm || event.event_id;
      const meta = document.createElement("span");
      const origin = event.origin === "backfill" ? "historical" : "live";
      meta.textContent = `${event.event_date || ""} · ${origin} · ${event.impact_label || ""}`;
      item.append(badge, title, meta);
      list.appendChild(item);
    }
  } catch (_err) {
    list.replaceChildren();
    const fail = document.createElement("li");
    fail.textContent = "News events could not be read.";
    list.appendChild(fail);
  }
}

function setBanner(id, text, show) {
  const el = $(id);
  if (!el) return;
  el.hidden = !show;
  if (text) el.textContent = text;
}

async function loadCatalog() {
  try {
    const res = await fetch("/v1/ui/catalog?year=" + encodeURIComponent(state.year));
    state.catalog = await res.json();
    state.tree = state.catalog.tree;
  } catch (_err) {
    setBanner("offline-banner", "Offline: local catalog unavailable. Cached view stays dated; no live indicator.", true);
    state.catalog = { offline: true, live: false };
  }
  renderTree();
  renderCoverage();
}

function parentState(node) {
  const kids = node.children || [];
  const flags = kids.map((child) => Boolean(child.requested));
  const all = flags.length && flags.every(Boolean);
  const any = flags.some(Boolean);
  return { checked: all, mixed: any && !all };
}

function humanLabel(child) {
  const raw = String((child && (child.label || child.display_label)) || "").trim();
  if (raw) return raw;
  const id = String((child && (child.layer_id || child.id)) || "");
  return id.replace(/^(xref|carto|family)\./, "").replace(/[-_]/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase()) || "Layer";
}

function canonicalId(child) {
  return (child && (child.layer_id || (child.registry_refs && child.registry_refs[0]) || child.id)) || "";
}

function humanStatus(status) {
  const map = {
    ABSENT: "Absent",
    HELD: "Held",
    AVAILABLE: "Available",
    PARTIAL: "Partial",
    QUARANTINED: "Quarantined",
    "OUTSIDE TIME": "Outside time",
    LIVE: "Live",
  };
  const key = String(status || "ABSENT");
  return map[key] || key.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function renderTree() {
  const host = $("wb-tree");
  if (!host) return;
  host.replaceChildren();
  const tree = state.tree;
  if (!tree) {
    host.textContent = "Layer registry is unavailable until the local server answers.";
    return;
  }
  const q = ($("layer-search") && $("layer-search").value.trim().toLowerCase()) || "";
  const groups = [...(tree.families || []), ...(tree.domains || []), tree.cartographic].filter(Boolean);
  for (const group of groups) {
    const details = document.createElement("details");
    details.open = Boolean(q) || group.kind === "family";
    const summary = document.createElement("summary");
    const box = document.createElement("input");
    box.type = "checkbox";
    const st = parentState(group);
    box.checked = st.checked;
    box.indeterminate = st.mixed;
    box.setAttribute("aria-label", group.label);
    box.addEventListener("click", (event) => event.stopPropagation());
    box.addEventListener("change", () => toggleGroup(group, box.checked));
    summary.append(box, document.createTextNode(" " + group.label + " "));
    const count = document.createElement("span");
    count.className = "chip";
    count.textContent = `${group.checked_count || 0}/${group.child_count || 0}`;
    summary.append(count);
    details.append(summary);
    for (const child of group.children || []) {
      const label = humanLabel(child).toLowerCase();
      const id = canonicalId(child);
      if (q && !label.includes(q) && !String(id).toLowerCase().includes(q) && !(child.id || "").toLowerCase().includes(q)) continue;
      const row = document.createElement("label");
      row.className = "wb-row";
      row.dataset.layerId = id;
      row.title = id;
      const leaf = document.createElement("input");
      leaf.type = "checkbox";
      leaf.checked = Boolean(child.requested);
      leaf.dataset.layerId = id;
      leaf.setAttribute("aria-label", humanLabel(child));
      leaf.addEventListener("change", () => toggleLeaf(id, leaf.checked, child));
      const text = document.createElement("span");
      text.className = "wb-label";
      text.textContent = humanLabel(child);
      const badge = document.createElement("span");
      badge.className = "avail";
      badge.dataset.status = child.availability || "ABSENT";
      badge.textContent = humanStatus(child.availability || "ABSENT");
      text.append(badge);
      row.append(leaf, text);
      details.append(row);
    }
    host.append(details);
  }
  const live = $("request-count");
  if (live) live.textContent = `Requested ${state.requested.length} · live 0`;
}

function toggleLeaf(id, on, child) {
  const ids = (child && child.registry_refs && child.registry_refs.length) ? child.registry_refs : [id];
  for (const lid of ids) {
    if (on && !state.requested.includes(lid)) state.requested.push(lid);
    if (!on) state.requested = state.requested.filter((item) => item !== lid);
    applyCarto(lid, on);
  }
  refreshTree();
}

function toggleGroup(group, on) {
  for (const child of group.children || []) {
    const ids = child.registry_refs && child.registry_refs.length ? child.registry_refs : [child.layer_id || child.id];
    for (const lid of ids) {
      if (on && !state.requested.includes(lid)) state.requested.push(lid);
      if (!on) state.requested = state.requested.filter((item) => item !== lid);
      applyCarto(lid, on);
    }
  }
  refreshTree();
}

function applyCarto(id, on) {
  const map = {
    "carto.land": "layer-land",
    "carto.borders": "layer-borders",
    "carto.satellite": "layer-satellite",
    "carto.topo": "layer-topo",
    "carto.bathy": "layer-bathy",
    "carto.features": "layer-features",
    "carto.anomaly": "layer-anomaly",
    "carto.subsurface": "layer-sub",
    "carto.shadow": "layer-shadow",
  };
  if (map[id] && window.FourDMapGlobe) window.FourDMapGlobe.setLayer(map[id], on);
}

async function refreshTree() {
  try {
    const res = await fetch("/v1/ui/catalog", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ requested_layers: state.requested, q: $("layer-search") ? $("layer-search").value : "", year: state.year }),
    });
    const data = await res.json();
    state.tree = data.tree;
  } catch (_err) {
    /* keep last tree */
  }
  renderTree();
}

function renderCoverage() {
  const bar = $("coverage-bar");
  if (!bar) return;
  bar.replaceChildren();
  const segments = (state.catalog && state.catalog.coverage && state.catalog.coverage.segments) || [
    { state: "unavailable" }, { state: "partial" }, { state: "modeled" }, { state: "verified" }, { state: "quarantined" },
  ];
  for (const seg of segments) {
    const span = document.createElement("span");
    span.dataset.state = seg.state;
    span.title = seg.state;
    span.setAttribute("aria-label", seg.state);
    bar.append(span);
  }
}

async function onTimeChange(year) {
  state.year = Number(year);
  state.generation += 1;
  const gen = state.generation;
  const root = state.snapshotRoot;
  if ($("time-label")) $("time-label").textContent = formatYear(state.year);
  if ($("era") && String($("era").value) !== String(Math.max(1000, Math.min(2010, state.year)))) {
    /* keep existing era slider for bundled years; workbench year can go outside */
  }
  if (window.FourDMapGlobe && state.year >= 1000 && state.year <= 2010) window.FourDMapGlobe.setYear(state.year);
  try {
    const res = await fetch("/v1/ui/query", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        t: String(state.year),
        interval: String(state.year),
        basis: $("time-basis") ? $("time-basis").value : "civil",
        snapshot_root: root,
        requested_layers: state.requested,
        year: state.year,
        view: state.view,
      }),
    });
    const data = await res.json();
    if (gen !== state.generation) return;
    if (data.snapshot_root && data.snapshot_root !== root) return;
    applyViewHonesty(data.view);
  } catch (_err) {
    setBanner("offline-banner", "Time query held offline. Receipts are unchanged.", true);
  }
}

function formatYear(year) {
  if (year <= 0) return `${1 - year} BCE`;
  return `${year} CE`;
}

function applyViewHonesty(view) {
  if (!view) {
    setBanner("view-banner", "", false);
    return;
  }
  if (view.id === "V03" && (view.availability === "unavailable" || view.image === false)) {
    setBanner("view-banner", view.note || "Satellite imagery for this date is unavailable. A modern frame is not shown as ancient imagery.", true);
    if (window.FourDMapGlobe) window.FourDMapGlobe.setLayer("layer-satellite", false);
    return;
  }
  if (view.id === "V05") {
    setBanner("view-banner", `Topography · datum ${view.datum || "SRTM"} · exaggeration ${view.vertical_exaggeration || 1}×`, true);
    return;
  }
  if (view.id === "V07") {
    setBanner("view-banner", view.note, true);
    return;
  }
  if (view.id === "V08") {
    setBanner("view-banner", "Water depth and sediment burial stay distinct. Conditional depth is not a detected object.", true);
    return;
  }
  if (view.availability === "ABSENT" || view.availability === "HELD") {
    setBanner("view-banner", `${view.label}: ${humanStatus(view.availability)}. ${view.note || ""}`, true);
    return;
  }
  setBanner("view-banner", view.note || "", Boolean(view.note));
}

async function setView(viewId) {
  state.view = viewId;
  const cam = currentCamera();
  if (viewId === "V02") {
    state.projection = "flat";
    document.body.dataset.projection = "flat";
    if (!flat && $("flat-map")) flat = createFlatMap($("flat-map"));
    if (flat) {
      flat.setCamera(cam);
      flat.resize();
    }
  } else if (viewId === "V01") {
    state.projection = "globe";
    document.body.dataset.projection = "globe";
    if (window.FourDMapGlobe) window.FourDMapGlobe.setCamera(cam);
  }
  document.body.dataset.view = viewId;
  if (viewId === "V04") document.body.dataset.theme = "red_black";
  try {
    const res = await fetch("/v1/ui/query", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ view: viewId, year: state.year, requested_layers: state.requested, webgl: window.FourDMapGlobe ? window.FourDMapGlobe.webglAvailable() : false }),
    });
    const data = await res.json();
    applyViewHonesty(data.view);
    if (data.view && data.view.fallback === "flat") {
      setView("V02");
    }
  } catch (_err) {
    applyViewHonesty({ id: viewId, note: "View catalog offline." });
  }
}

function setMode(mode) {
  state.mode = mode;
  document.body.dataset.mode = mode;
  const research = mode !== "standard";
  document.querySelectorAll("[data-research-only]").forEach((el) => {
    el.hidden = !research && mode === "standard";
  });
  document.querySelectorAll("[data-audit-only]").forEach((el) => {
    el.hidden = mode !== "audit";
  });
  if ($("workspace-mode")) $("workspace-mode").value = mode;
  const saveBtn = $("save-investigation");
  if (saveBtn) {
    saveBtn.disabled = mode === "audit";
    saveBtn.setAttribute("aria-disabled", mode === "audit" ? "true" : "false");
  }
  if (mode === "audit") {
    document.body.classList.remove("inspector-closed");
    document.body.classList.add("inspector-open");
  }
}

function setTheme(theme) {
  state.theme = theme;
  document.body.dataset.theme = theme;
  localStorage.setItem(THEME_KEY, theme);
  if (window.FourDMapGlobe && window.FourDMapGlobe.repaint) window.FourDMapGlobe.repaint();
  if (flat && flat.draw) flat.draw();
}

function openInspector(feature) {
  state.selected = feature && (feature.id || feature.event) || "selection";
  document.body.classList.remove("inspector-closed");
  document.body.classList.add("inspector-open");
  const box = $("inspector-body");
  if (!box) return;
  const lat = feature && feature.lat;
  const lon = feature && feature.lon;
  const coords = lat == null || lon == null ? "No coordinates in source. 0,0 is not invented." : `${lat}, ${lon}`;
  box.replaceChildren();
  const rows = [
    ["Feature", (feature && (feature.event || feature.name || feature.id)) || "Selected feature"],
    ["Source / date", (feature && (feature.src || feature.source || feature.date)) || "unspecified"],
    ["Layer ID", (feature && feature.layer_id) || "carto.land"],
    ["Evidence class", (feature && feature.evidence_class) || "C"],
    ["Uncertainty", (feature && feature.uncertainty) || "region, not an exact point"],
    ["Original receipt", (feature && (feature.h || feature.receipt)) || "none"],
    ["Place", coords],
    ["Cross-lattice", (feature && feature.cross_lattice) || "not cited"],
  ];
  for (const [k, v] of rows) {
    const dt = document.createElement("dt");
    dt.textContent = k;
    const dd = document.createElement("dd");
    dd.textContent = String(v);
    box.append(dt, dd);
  }
  const table = $("feature-table");
  if (table) {
    table.hidden = false;
    const tbody = table.querySelector("tbody");
    tbody.replaceChildren();
    const tr = document.createElement("tr");
    for (const value of [rows[0][1], rows[3][1], rows[4][1]]) {
      const td = document.createElement("td");
      td.textContent = String(value);
      tr.append(td);
    }
    tbody.append(tr);
  }
}

function closeInspector() {
  document.body.classList.add("inspector-closed");
  document.body.classList.remove("inspector-open");
}

function saveInvestigation() {
  if (state.mode === "audit") {
    if ($("save-status")) $("save-status").textContent = "Audit mode is read-only.";
    return;
  }
  const ws = workspaceObject();
  localStorage.setItem(STORE_KEY, JSON.stringify(ws));
  fetch("/v1/ui/save", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ workspace: ws }),
  }).catch(() => {});
  if ($("save-status")) $("save-status").textContent = "Saved on this computer.";
}

function loadInvestigation() {
  const raw = localStorage.getItem(STORE_KEY);
  if (!raw) return;
  try {
    const ws = JSON.parse(raw);
    if (ws.mode) setMode(ws.mode);
    if (ws.style && ws.style.theme) setTheme(ws.style.theme);
    if (ws.style && ws.style.base) setView(ws.style.base);
    if (ws.requested_layers) state.requested = ws.requested_layers.slice();
    if (ws.time && ws.time.interval) onTimeChange(ws.time.interval);
    refreshTree();
  } catch (_err) {
    /* held */
  }
}

function play() {
  if (state.reducedMotion) return;
  state.playing = !state.playing;
  if ($("time-play")) $("time-play").textContent = state.playing ? "Pause" : "Play";
  clearInterval(playTimer);
  if (!state.playing) return;
  playTimer = setInterval(() => {
    const next = state.year + 1;
    if (next > 2010) {
      state.playing = false;
      clearInterval(playTimer);
      if ($("time-play")) $("time-play").textContent = "Play";
      return;
    }
    if ($("time-slider")) $("time-slider").value = String(next);
    onTimeChange(next);
  }, 700);
}

function bind() {
  document.body.classList.add("workbench-2");
  document.body.dataset.theme = state.theme;
  document.body.dataset.projection = "globe";
  document.body.dataset.mode = state.mode;
  document.body.classList.add("inspector-closed");

  $("pin-toggle") && $("pin-toggle").addEventListener("click", () => {
    document.body.classList.toggle("pin-open");
  });
  $("layers-toggle") && $("layers-toggle").addEventListener("click", () => {
    const mobile = window.innerWidth <= 820;
    if (mobile) document.body.classList.toggle("layers-open");
    else document.body.classList.toggle("layers-collapsed");
  });
  $("layers-close") && $("layers-close").addEventListener("click", () => {
    document.body.classList.remove("layers-open");
    if (window.innerWidth > 820) document.body.classList.add("layers-collapsed");
  });

  $("map-mode") && $("map-mode").addEventListener("change", () => setView($("map-mode").value));
  $("theme-mode") && $("theme-mode").addEventListener("change", () => setTheme($("theme-mode").value));
  $("workspace-mode") && $("workspace-mode").addEventListener("change", () => setMode($("workspace-mode").value));
  $("save-investigation") && $("save-investigation").addEventListener("click", saveInvestigation);
  $("load-investigation") && $("load-investigation").addEventListener("click", loadInvestigation);

  $("zoom-in") && $("zoom-in").addEventListener("click", () => window.FourDMapGlobe && window.FourDMapGlobe.zoom("in"));
  $("zoom-out") && $("zoom-out").addEventListener("click", () => window.FourDMapGlobe && window.FourDMapGlobe.zoom("out"));
  $("zoom-reset") && $("zoom-reset").addEventListener("click", () => window.FourDMapGlobe && window.FourDMapGlobe.reset());
  $("north-reset") && $("north-reset").addEventListener("click", () => window.FourDMapGlobe && window.FourDMapGlobe.reset());

  $("layer-search") && $("layer-search").addEventListener("input", () => refreshTree());
  $("layer-all") && $("layer-all").addEventListener("click", () => {
    const ids = (state.tree && state.tree.analytical_ids) || [];
    state.requested = Array.from(new Set(state.requested.concat(ids)));
    refreshTree();
  });
  $("layer-none") && $("layer-none").addEventListener("click", () => {
    state.requested = [];
    refreshTree();
  });
  $("layer-reset") && $("layer-reset").addEventListener("click", () => {
    state.requested = ["carto.land", "carto.borders"];
    applyCarto("carto.land", true);
    applyCarto("carto.borders", true);
    refreshTree();
  });

  $("time-slider") && $("time-slider").addEventListener("input", () => onTimeChange($("time-slider").value));
  $("time-play") && $("time-play").addEventListener("click", play);
  $("time-step") && $("time-step").addEventListener("click", () => {
    const next = state.year + 1;
    if ($("time-slider")) $("time-slider").value = String(next);
    onTimeChange(next);
  });
  $("time-compare") && $("time-compare").addEventListener("click", () => {
    state.compare = !state.compare;
    document.body.classList.toggle("compare-on", state.compare);
    if ($("compare-label")) $("compare-label").textContent = state.compare ? `Compare ${formatYear(state.year)} | 1994 CE` : "";
  });
  $("time-basis") && $("time-basis").addEventListener("change", () => onTimeChange(state.year));

  $("inspector-close") && $("inspector-close").addEventListener("click", closeInspector);
  $("preset-select") && $("preset-select").addEventListener("change", async () => {
    const id = $("preset-select").value;
    if (!id) return;
    const presets = {
      geopolitical: ["CIV-05", "CIV-02", "CIV-06", "INS-04", "CIV-07", "carto.borders"],
      maritime: ["TRN-01", "ENV-05", "carto.bathy"],
      archaeological: ["ARC-01", "ARC-02", "PHY-07", "carto.topo", "carto.borders"],
      economic: ["ECO-04", "AGR-07", "ECO-02", "ECO-05"],
      environmental: ["ENV-02", "ENV-01", "PHY-07", "ENV-07"],
      historical_audit: ["INF-05", "ARC-02"],
      lost_trace: ["ARC-01"],
      pattern_discovery: ["CIV-01", "ECO-01"],
    };
    state.requested = (presets[id] || []).slice();
    refreshTree();
    if ($("preset-note")) $("preset-note").textContent = "Preset applied. No background analysis started.";
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeInspector();
      document.body.classList.remove("layers-open");
    }
  });

  const pinCard = $("pin-card");
  if (pinCard) {
    const obs = new MutationObserver(() => {
      if (!pinCard.hidden) {
        openInspector({
          event: $("card-event") && $("card-event").textContent,
          date: $("card-date") && $("card-date").textContent,
          src: $("card-surface") && $("card-surface").textContent,
          h: $("hash-short") && $("hash-short").textContent,
          layer_id: "pin",
          evidence_class: "B",
        });
      }
    });
    obs.observe(pinCard, { attributes: true, attributeFilter: ["hidden"] });
  }

  if (window.FourDMapGlobe && !window.FourDMapGlobe.webglAvailable()) {
    $("globe-fallback") && ($("globe-fallback").hidden = false);
    setView("V02");
  }

  if ($("theme-mode")) $("theme-mode").value = state.theme;
  setTheme(state.theme);
  setMode(state.mode);
  loadCatalog();
  loadNewsEvents();
  onTimeChange(state.year);
  requestAnimationFrame(() => {
    if (window.FourDMapGlobe && window.FourDMapGlobe.repaint) window.FourDMapGlobe.repaint();
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
else bind();
