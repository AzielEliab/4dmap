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

console.log(JSON.stringify({ ok: true, receipt_h: receipt.h, cross_h: point.h }));
