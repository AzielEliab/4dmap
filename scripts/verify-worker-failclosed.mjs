#!/usr/bin/env node
/** Worker fail-closed checks for receipt/cross-lattice verify and unknown layers. */
import { runOp } from "../workers/download-tracker/src/engine.js";
import { goldenReceipt, goldenCrossPoint } from "../workers/download-tracker/src/receipt.js";

const receipt = await goldenReceipt();
const ok = await runOp("receipt_verify", { receipt });
if (!ok.ok || ok.h !== receipt.h) throw new Error("receipt_verify golden failed");

const noHash = { ...receipt };
delete noHash.h;
let refused = false;
try {
  await runOp("receipt_verify", { receipt: noHash });
} catch (err) {
  refused = err.code === "HASH_FAIL";
}
if (!refused) throw new Error("receipt_verify must refuse missing h");

const mutated = { ...receipt, payload: { ...receipt.payload, value: "43" } };
refused = false;
try {
  await runOp("receipt_verify", { receipt: mutated });
} catch (err) {
  refused = err.code === "HASH_FAIL";
}
if (!refused) throw new Error("receipt_verify must refuse payload mismatch");

const point = await goldenCrossPoint();
const pointOk = await runOp("cross_lattice_verify", { point });
if (!pointOk.ok) throw new Error("cross_lattice_verify golden failed");
const noPointHash = { ...point };
delete noPointHash.h;
refused = false;
try {
  await runOp("cross_lattice_verify", { point: noPointHash });
} catch (err) {
  refused = err.code === "HASH_FAIL";
}
if (!refused) throw new Error("cross_lattice_verify must refuse missing h");

refused = false;
try {
  await runOp("mesh_layer_status", { layer_id: "ZZZ-99" });
} catch (err) {
  refused = err.code === "NOT_FOUND";
}
if (!refused) throw new Error("unknown layer must be NOT_FOUND");

const { handleAznewsDailyProxy } = await import("../workers/download-tracker/src/aznews-daily-proxy.js");
const eventsUrl = new URL("https://4dmap-download-tracker.vibelock.workers.dev/v1/aznews/events");
const unbound = await handleAznewsDailyProxy(new Request(eventsUrl, { method: "GET" }), eventsUrl, {});
if (unbound.status !== 503) throw new Error("missing AZIEL_RUNTIME binding must fail closed with 503");
const unboundBody = await unbound.json();
if (unboundBody.detail) throw new Error("proxy must not leak exception detail");
if (unbound.headers.get("X-Content-Type-Options") !== "nosniff") throw new Error("proxy must set nosniff");
if (!(unbound.headers.get("Content-Type") || "").includes("application/json")) throw new Error("proxy must return application/json");

const write = await handleAznewsDailyProxy(new Request(eventsUrl, { method: "POST" }), eventsUrl, {});
if (write.status !== 405) throw new Error("proxy writes must fail closed");

const badType = await handleAznewsDailyProxy(
  new Request(eventsUrl, { method: "GET" }),
  eventsUrl,
  {
    AZIEL_RUNTIME: {
      fetch: async () => new Response("<html>nope</html>", { status: 200, headers: { "Content-Type": "text/html" } }),
    },
  },
);
if (badType.status !== 502) throw new Error("non-JSON upstream must fail closed");
const badTypeBody = await badType.json();
if (badTypeBody.detail) throw new Error("proxy 502 must not leak exception detail");

const badJson = await handleAznewsDailyProxy(
  new Request(eventsUrl, { method: "GET" }),
  eventsUrl,
  {
    AZIEL_RUNTIME: {
      fetch: async () => new Response("not-json", { status: 200, headers: { "Content-Type": "application/json" } }),
    },
  },
);
if (badJson.status !== 502) throw new Error("unparseable upstream JSON must fail closed");

const boom = await handleAznewsDailyProxy(
  new Request(eventsUrl, { method: "GET" }),
  eventsUrl,
  {
    AZIEL_RUNTIME: {
      fetch: async () => {
        throw new Error("connect ECONNREFUSED 10.0.0.8:443");
      },
    },
  },
);
if (boom.status !== 502) throw new Error("proxy fetch failure must fail closed");
const boomBody = await boom.json();
if (boomBody.detail || String(boomBody.message || "").includes("10.0.0.8")) {
  throw new Error("proxy must not leak internal addresses or exception detail");
}

const okProxy = await handleAznewsDailyProxy(
  new Request(eventsUrl, { method: "GET" }),
  eventsUrl,
  {
    AZIEL_RUNTIME: {
      fetch: async () =>
        new Response(JSON.stringify({ ok: true, events: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    },
  },
);
if (okProxy.status !== 200) throw new Error("bound JSON proxy must succeed");
if (okProxy.headers.get("X-Content-Type-Options") !== "nosniff") throw new Error("successful proxy must set nosniff");
if (!(okProxy.headers.get("Content-Type") || "").includes("application/json")) {
  throw new Error("successful proxy must return application/json");
}

console.log(JSON.stringify({ ok: true, receipt_h: receipt.h, cross_h: point.h }));
