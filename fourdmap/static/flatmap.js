/** Flat 2D Web Mercator canvas. Polar caveat stays visible. Author: Aziel Eliab only. */
export function createFlatMap(canvas) {
  const ctx = canvas.getContext("2d");
  const state = { lon: 10, lat: 18, scale: 1, land: null, borders: null };

  function resize() {
    const w = canvas.clientWidth || 640;
    const h = canvas.clientHeight || 360;
    canvas.width = Math.max(1, Math.floor(w * (window.devicePixelRatio || 1)));
    canvas.height = Math.max(1, Math.floor(h * (window.devicePixelRatio || 1)));
    ctx.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
    draw();
  }

  function project(lon, lat, w, h) {
    const x = ((lon - state.lon) / 360) * w * state.scale + w / 2;
    const clamped = Math.max(-85, Math.min(85, lat));
    const merc = Math.log(Math.tan(Math.PI / 4 + (clamped * Math.PI) / 360));
    const merc0 = Math.log(Math.tan(Math.PI / 4 + (state.lat * Math.PI) / 360));
    const y = h / 2 - ((merc - merc0) * w * state.scale) / (2 * Math.PI);
    return [x, y];
  }

  function drawRing(coords, w, h, stroke, fill) {
    if (!coords || !coords.length) return;
    ctx.beginPath();
    coords.forEach((pt, i) => {
      const [x, y] = project(pt[0], pt[1], w, h);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill();
    }
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }

  function drawGeom(geom, w, h, stroke, fill) {
    if (!geom) return;
    if (geom.type === "Polygon") geom.coordinates.forEach((ring) => drawRing(ring, w, h, stroke, fill));
    if (geom.type === "MultiPolygon") geom.coordinates.forEach((poly) => poly.forEach((ring) => drawRing(ring, w, h, stroke, fill)));
    if (geom.type === "LineString") drawRing(geom.coordinates, w, h, stroke, null);
    if (geom.type === "MultiLineString") geom.coordinates.forEach((line) => drawRing(line, w, h, stroke, null));
  }

  function draw() {
    if (!ctx) return;
    const w = canvas.clientWidth || 640;
    const h = canvas.clientHeight || 360;
    const theme = document.body.dataset.theme || "aziel_dark";
    ctx.fillStyle = theme === "red_black" ? "#050505" : theme === "parchment" ? "#c8ae82" : "#0b2230";
    ctx.fillRect(0, 0, w, h);
    const landFill = theme === "red_black" ? "#111111" : theme === "parchment" ? "#b8956a" : "#1d3b2a";
    const border = theme === "red_black" ? "#cb4444" : "#c9a227";
    if (state.land && state.land.features) {
      state.land.features.forEach((f) => drawGeom(f.geometry, w, h, border, landFill));
    }
    if (state.borders && state.borders.features) {
      ctx.setLineDash(theme === "red_black" ? [6, 4] : []);
      state.borders.features.forEach((f) => drawGeom(f.geometry, w, h, border, null));
      ctx.setLineDash([]);
    }
    ctx.fillStyle = "#f4efe6";
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("Web Mercator · polar coverage limited", 8, h - 10);
  }

  async function load() {
    try {
      state.land = await fetch("/static/geo/land.geojson").then((r) => r.json());
      state.borders = await fetch("/static/geo/era-1914.geojson").then((r) => r.json());
    } catch (_err) {
      state.land = null;
    }
    draw();
  }

  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    state.scale = Math.max(0.6, Math.min(8, state.scale + (event.deltaY < 0 ? 0.1 : -0.1)));
    draw();
  }, { passive: false });

  let drag = null;
  canvas.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX, y: event.clientY, lon: state.lon, lat: state.lat };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!drag) return;
    state.lon = drag.lon - (event.clientX - drag.x) * 0.2;
    state.lat = Math.max(-80, Math.min(80, drag.lat + (event.clientY - drag.y) * 0.2));
    draw();
  });
  canvas.addEventListener("pointerup", () => { drag = null; });

  window.addEventListener("resize", resize);
  load();
  resize();

  return {
    setCamera(cam) {
      if (!cam) return;
      if (Array.isArray(cam.center)) {
        state.lon = Number(cam.center[0]);
        state.lat = Number(cam.center[1]);
      }
      draw();
    },
    getCamera() {
      return { projection: "flat", center: [state.lon, state.lat], scale: state.scale };
    },
    resize,
    draw,
  };
}
