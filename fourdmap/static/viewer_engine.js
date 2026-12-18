/* 4DMap Dual Globe Viewer Switcher (MapLibre GL JS + deck.gl AND Keyless CesiumJS).
 * Device default: mobile / phone -> maplibre; desktop / PC -> cesium.
 * User override: auto | maplibre | cesium persisted in localStorage.
 * Keyless & zero-spend: zero Cesium ion token, zero paid APIs.
 * Author: Aziel Eliab only.
 */

export const STORAGE_KEY = "fourdmap.viewer.engine.v1";
export const VIEWER_ENGINES = Object.freeze(["maplibre", "cesium"]);
export const VIEWER_MODES = Object.freeze(["auto", "maplibre", "cesium"]);
export const MOBILE_VIEWPORT_MAX_PX = 820;
export const PI_EMPTY = "Π-EMPTY";

const MOBILE_UA_RE = /(?:Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini|Mobile|Phone)/i;

export const ENGINE_SPECS = Object.freeze({
  maplibre: Object.freeze({
    id: "maplibre",
    label: "MapLibre GL JS + deck.gl",
    license: "BSD-3-Clause / MIT",
    keyless: true,
    apiKeyRequired: false,
    cesiumIonToken: null,
    pmtilesReady: true,
    deckTripsReady: true,
    defaultFor: "mobile",
    note: "Lightweight vector/PMTiles globe with deck.gl TripsLayer support for Π walks.",
  }),
  cesium: Object.freeze({
    id: "cesium",
    label: "CesiumJS (keyless)",
    license: "Apache-2.0",
    keyless: true,
    apiKeyRequired: false,
    cesiumIonToken: null,
    terrain3dReady: true,
    defaultFor: "desktop",
    note: "Keyless 3D earth-and-space globe for elevation/bathymetry relief; zero Cesium ion token.",
  }),
});

export function readBrowserEnv(win = typeof window !== "undefined" ? window : null) {
  if (!win) {
    return { userAgent: "", viewportWidth: 1280, coarsePointer: false, maxTouchPoints: 0 };
  }
  const nav = win.navigator || {};
  const coarsePointer = typeof win.matchMedia === "function"
    ? Boolean(win.matchMedia("(pointer: coarse)").matches)
    : false;
  return {
    userAgent: String(nav.userAgent || ""),
    viewportWidth: Number.isFinite(win.innerWidth) ? win.innerWidth : null,
    coarsePointer,
    maxTouchPoints: Number.isFinite(nav.maxTouchPoints) ? nav.maxTouchPoints : 0,
  };
}

export function detectDefaultEngine(env = readBrowserEnv()) {
  const ua = String((env && env.userAgent) || "");
  if (ua && MOBILE_UA_RE.test(ua)) return "maplibre";
  const width = env && env.viewportWidth != null ? Number(env.viewportWidth) : null;
  const isTouch = Boolean(env && env.coarsePointer) || Number((env && env.maxTouchPoints) || 0) > 0;
  if (width != null && Number.isFinite(width) && width <= MOBILE_VIEWPORT_MAX_PX && isTouch) {
    return "maplibre";
  }
  return "cesium";
}

export function normalizeMode(mode) {
  const clean = String(mode || "auto").trim().toLowerCase();
  return VIEWER_MODES.includes(clean) ? clean : "auto";
}

export function resolveViewerEngine(preference = "auto", env = readBrowserEnv()) {
  const deviceDefault = detectDefaultEngine(env);
  const mode = normalizeMode(preference);
  if (VIEWER_ENGINES.includes(mode)) {
    return {
      mode,
      engine: mode,
      deviceDefault,
      overridden: true,
      spec: ENGINE_SPECS[mode],
    };
  }
  return {
    mode: "auto",
    engine: deviceDefault,
    deviceDefault,
    overridden: false,
    spec: ENGINE_SPECS[deviceDefault],
  };
}

function defaultStorage() {
  try {
    if (typeof window !== "undefined" && window.localStorage) return window.localStorage;
  } catch (_err) {
    return null;
  }
  return null;
}

export function loadViewerPreference(storage = defaultStorage()) {
  if (!storage || typeof storage.getItem !== "function") return "auto";
  try {
    const raw = storage.getItem(STORAGE_KEY);
    return normalizeMode(raw);
  } catch (_err) {
    return "auto";
  }
}

export function saveViewerPreference(mode, storage = defaultStorage()) {
  const clean = normalizeMode(mode);
  if (!storage) return clean;
  try {
    if (clean === "auto" && typeof storage.removeItem === "function") {
      storage.removeItem(STORAGE_KEY);
    } else if (typeof storage.setItem === "function") {
      storage.setItem(STORAGE_KEY, clean);
    }
  } catch (_err) {
    /* Safe fallback when storage is disabled or private. */
  }
  return clean;
}

export function clearViewerPreference(storage = defaultStorage()) {
  return saveViewerPreference("auto", storage);
}

export function buildEngineConfig(engine) {
  const id = VIEWER_ENGINES.includes(engine) ? engine : "cesium";
  if (id === "maplibre") {
    return {
      engine: "maplibre",
      projection: { type: "globe" },
      deckOverlay: { interleaved: true, tripsLayerReady: true },
      keyless: true,
      cesiumIonToken: null,
      spec: ENGINE_SPECS.maplibre,
    };
  }
  return {
    engine: "cesium",
    cesiumIonToken: null,
    keyless: true,
    imageryProvider: "keyless-local-or-open-wms",
    terrainMode: "ellipsoid-or-open-dem",
    spec: ENGINE_SPECS.cesium,
  };
}

export function parseSignedIsoYear(value) {
  if (typeof value === "number" && Number.isFinite(value)) return Math.trunc(value);
  const text = String(value ?? "").trim();
  const match = text.match(/^(-?\d{1,6})(?:-(\d{2})(?:-(\d{2}))?)?/);
  if (!match) return null;
  return parseInt(match[1], 10);
}

export function evaluatePhase1LayersAtEpoch(catalogLayers, epoch, activeLayerIds = null) {
  const year = parseSignedIsoYear(epoch);
  const activeSet = activeLayerIds ? new Set(activeLayerIds) : null;
  const rows = [];
  const gaps = [];

  for (const layer of catalogLayers || []) {
    const enabled = activeSet ? activeSet.has(layer.id) : !layer.held;
    const tAxis = (layer.axes && layer.axes.T) || {};
    const fromYear = tAxis.valid_from != null ? parseSignedIsoYear(tAxis.valid_from) : null;
    const toYear = tAxis.valid_to != null ? parseSignedIsoYear(tAxis.valid_to) : null;

    if (layer.held) {
      const gap = {
        layer: layer.id,
        epoch: String(epoch),
        epistemic: "ABSENT",
        pi: PI_EMPTY,
        held: true,
        infilled: false,
        reason: layer.epistemic_note || "Held layer (redistribution barred); drawn as Π-EMPTY.",
      };
      gaps.push(gap);
      rows.push({
        id: layer.id,
        title: layer.title,
        enabled: false,
        active: false,
        held: true,
        epistemic: "ABSENT",
        pi: PI_EMPTY,
        infilled: false,
        gap,
      });
      continue;
    }

    const outOfRange =
      year != null &&
      ((fromYear != null && year < fromYear) || (toYear != null && year > toYear));

    if (outOfRange) {
      const gap = {
        layer: layer.id,
        epoch: String(epoch),
        epistemic: "ABSENT",
        pi: PI_EMPTY,
        held: false,
        infilled: false,
        reason: `No source covers ${layer.title} at ${epoch}; drawn as empty (${PI_EMPTY}), never infilled.`,
      };
      if (enabled) gaps.push(gap);
      rows.push({
        id: layer.id,
        title: layer.title,
        enabled,
        active: false,
        held: false,
        epistemic: "ABSENT",
        pi: PI_EMPTY,
        infilled: false,
        gap,
      });
    } else {
      rows.push({
        id: layer.id,
        title: layer.title,
        enabled,
        active: enabled,
        held: false,
        epistemic: layer.epistemic,
        pi: null,
        infilled: false,
        gap: null,
      });
    }
  }
  return { epoch: String(epoch), year, layers: rows, gaps, infilled: false };
}

export function createViewerState({
  preference = "auto",
  epoch = "1914",
  activeLayers = ["base.natural_earth", "population.hyde33"],
  catalogLayers = [],
  env = readBrowserEnv(),
} = {}) {
  const resolved = resolveViewerEngine(preference, env);
  const evalResult = evaluatePhase1LayersAtEpoch(catalogLayers, epoch, activeLayers);
  return {
    mode: resolved.mode,
    engine: resolved.engine,
    deviceDefault: resolved.deviceDefault,
    overridden: resolved.overridden,
    config: buildEngineConfig(resolved.engine),
    epoch: String(epoch),
    activeLayers: [...activeLayers],
    catalogLayers: [...catalogLayers],
    evaluation: evalResult,
    keyless: true,
    cesiumIonToken: null,
    installed: false,
    engine_installed: false,
    live: false,
  };
}

export function switchViewerEngine(state, targetMode, env = readBrowserEnv(), storage = null) {
  const savedMode = storage ? saveViewerPreference(targetMode, storage) : normalizeMode(targetMode);
  return createViewerState({
    preference: savedMode,
    epoch: state.epoch,
    activeLayers: state.activeLayers,
    catalogLayers: state.catalogLayers,
    env,
  });
}
