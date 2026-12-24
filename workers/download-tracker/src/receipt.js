/**
 * 4DM-RECEIPT-V1 and 4DM-CROSS-LATTICE-V1 JS parity with Python.
 * Author: Aziel Eliab only.
 */
import { domainHash, jcsDumps, sha256Hex, utf8 } from "./jcs.js";

export const RECEIPT_SCHEMA = "4dm.receipt.v1";
export const CROSS_SCHEMA = "4dm.cross_lattice.v1";
export const GENESIS_PREV = "0".repeat(64);
export const GOLDEN_PAYLOAD = { event: "SYNTHETIC", unit: "count", value: "42" };
export const GOLDEN_PAYLOAD_HASH = "c31b7f289ccd67c4831f9dd01fe7389a6e52fe755512cdd36fb8832858346d6f";
export const GOLDEN_RECEIPT_H = "8046c30595941e10c93f398273e6b82876a5106629e30215caaa3c3117d7befb";
export const GOLDEN_CROSS_CORE = {
  card_h: null,
  document_hash: null,
  prev_cross: GENESIS_PREV,
  receipt_h: GOLDEN_RECEIPT_H,
  recorded_at: "2026-12-23T00:00:00Z",
  runtime_primary: null,
  runtime_secondary: null,
  schema: CROSS_SCHEMA,
  source_chain: "4dm-receipt-v1",
  source_seq: "1",
  source_surface: "standalone",
};
export const GOLDEN_CROSS_H = "eef40e17e4effd2dcc10e73f0b5c0d48367ce71d5df841079cec1414aa27d3bc";

const RAILS = new Set(["evidence", "derivation", "control", "legacy"]);
const SURFACES = new Set(["standalone", "worker", "runtime"]);
const CHAINS = new Set(["4dm-card-legacy", "4dm-receipt-v1", "azrt-dual-lattice-1.0"]);
const CROSS_KEYS = new Set([
  "card_h", "document_hash", "prev_cross", "receipt_h", "recorded_at",
  "runtime_primary", "runtime_secondary", "schema", "source_chain", "source_seq", "source_surface", "h",
]);
const RFC3339_Z = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/;

function fail(code, message) {
  const err = new Error(message);
  err.code = code;
  err.refused = true;
  throw err;
}

function hex64(value, name) {
  const text = String(value || "").trim().toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(text)) fail("RECEIPT_REFUSE", `${name} must be 64 lowercase hex characters`);
  return text;
}

function recordedAt(value, code) {
  const text = String(value || "");
  const match = RFC3339_Z.exec(text);
  if (!match) fail(code, "recorded_at must be canonical RFC3339 UTC YYYY-MM-DDTHH:MM:SSZ");
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  const dt = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() !== month - 1 ||
    dt.getUTCDate() !== day ||
    dt.getUTCHours() !== hour ||
    dt.getUTCMinutes() !== minute ||
    dt.getUTCSeconds() !== second
  ) {
    fail(code, "recorded_at is not a real UTC timestamp");
  }
  return text;
}

export async function payloadHash(payload) {
  return sha256Hex(utf8(jcsDumps(payload)));
}

export function receiptCore(fields) {
  const rail = String(fields.rail || "");
  if (!RAILS.has(rail)) fail("RECEIPT_REFUSE", "rail is not allowed");
  const seq = String(fields.seq || "");
  if (!/^[1-9]\d*$/.test(seq)) fail("RECEIPT_REFUSE", "seq must be a string integer >= 1");
  const schema = String(fields.schema || RECEIPT_SCHEMA);
  if (schema !== RECEIPT_SCHEMA) fail("RECEIPT_REFUSE", "schema must be 4dm.receipt.v1");
  const core = {
    actor_ref: String(fields.actor_ref || ""),
    id: String(fields.id || ""),
    kind: String(fields.kind || ""),
    parents: [...new Set(fields.parents || [])].map((item) => hex64(item, "parent")).sort(),
    payload_hash: hex64(fields.payload_hash, "payload_hash"),
    policy_version: String(fields.policy_version || ""),
    prev: hex64(fields.prev || GENESIS_PREV, "prev"),
    rail,
    recorded_at: recordedAt(fields.recorded_at, "RECEIPT_REFUSE"),
    schema,
    seq,
  };
  if (!core.id || !core.kind || !core.actor_ref || !core.policy_version) {
    fail("RECEIPT_REFUSE", "receipt core is missing a required field");
  }
  return core;
}

export async function receiptDigest(core) {
  return domainHash("4DM-RECEIPT-V1", receiptCore(core));
}

export async function verifyReceipt(receipt, payload) {
  if (!receipt || typeof receipt !== "object") fail("HASH_FAIL", "fail-closed: receipt is not an object");
  const body = payload !== undefined ? payload : receipt.payload;
  if (body == null) fail("HASH_FAIL", "fail-closed: receipt payload missing");
  const expectedPayload = await payloadHash(body);
  if (String(receipt.payload_hash || "") !== expectedPayload) fail("HASH_FAIL", "fail-closed: payload hash mismatch");
  const expected = await receiptDigest(receipt);
  const got = String(receipt.h || "");
  if (!got) fail("HASH_FAIL", "fail-closed: receipt hash missing");
  if (got !== expected) fail("HASH_FAIL", "fail-closed: receipt hash mismatch");
  return { ok: true, h: expected, payload_hash: expectedPayload, rail: receipt.rail };
}

export async function goldenReceipt() {
  const payload_hash = await payloadHash(GOLDEN_PAYLOAD);
  const core = receiptCore({
    actor_ref: "fixture",
    id: "fixture-1",
    kind: "fixture",
    parents: [],
    payload_hash,
    policy_version: "1",
    prev: GENESIS_PREV,
    rail: "evidence",
    recorded_at: "2026-12-23T00:00:00Z",
    schema: RECEIPT_SCHEMA,
    seq: "1",
  });
  const h = await receiptDigest(core);
  if (payload_hash !== GOLDEN_PAYLOAD_HASH || h !== GOLDEN_RECEIPT_H) {
    throw new Error("golden 4DM-RECEIPT-V1 vector drifted");
  }
  return { ...core, h, payload: GOLDEN_PAYLOAD };
}

function hexOrNull(value, name) {
  if (value == null || value === "") return null;
  return hex64(value, name);
}

export function crossCore(fields) {
  const surface = String(fields.source_surface || "");
  const chain = String(fields.source_chain || "");
  if (!SURFACES.has(surface)) fail("CROSS_REFUSE", "source_surface is not allowed");
  if (!CHAINS.has(chain)) fail("CROSS_REFUSE", "source_chain is not allowed");
  const seq = String(fields.source_seq || "");
  if (!/^[1-9]\d*$/.test(seq)) fail("CROSS_REFUSE", "source_seq must be a string integer >= 1");
  const schema = String(fields.schema || CROSS_SCHEMA);
  if (schema !== CROSS_SCHEMA) fail("CROSS_REFUSE", "schema must be 4dm.cross_lattice.v1");
  const core = {
    card_h: hexOrNull(fields.card_h, "card_h"),
    document_hash: hexOrNull(fields.document_hash, "document_hash"),
    prev_cross: hexOrNull(fields.prev_cross || GENESIS_PREV, "prev_cross") || GENESIS_PREV,
    receipt_h: hexOrNull(fields.receipt_h, "receipt_h"),
    recorded_at: recordedAt(fields.recorded_at, "CROSS_REFUSE"),
    runtime_primary: hexOrNull(fields.runtime_primary, "runtime_primary"),
    runtime_secondary: hexOrNull(fields.runtime_secondary, "runtime_secondary"),
    schema,
    source_chain: chain,
    source_seq: seq,
    source_surface: surface,
  };
  if (chain === "4dm-card-legacy" && !core.card_h) fail("CROSS_REFUSE", "legacy card bridge requires card_h");
  if (chain === "4dm-receipt-v1" && !core.receipt_h) fail("CROSS_REFUSE", "receipt bridge requires receipt_h");
  if (chain === "azrt-dual-lattice-1.0" && !(core.runtime_primary && core.runtime_secondary)) {
    fail("CROSS_REFUSE", "runtime bridge requires runtime_primary and runtime_secondary");
  }
  return core;
}

export async function crossDigest(core) {
  return domainHash("4DM-CROSS-LATTICE-V1", crossCore(core));
}

export async function verifyCrossPoint(point) {
  if (!point || typeof point !== "object") fail("HASH_FAIL", "fail-closed: cross-lattice point is not an object");
  const extra = Object.keys(point).filter((key) => !CROSS_KEYS.has(key));
  if (extra.length) fail("CROSS_REFUSE", `extra unhashed fields refused: ${extra.join(",")}`);
  const expected = await crossDigest(point);
  const got = String(point.h || "");
  if (!got) fail("HASH_FAIL", "fail-closed: cross-lattice hash missing");
  if (got !== expected) fail("HASH_FAIL", "fail-closed: cross-lattice hash mismatch");
  return { ok: true, h: expected, schema: CROSS_SCHEMA };
}

export async function verifyCrossChain(points) {
  const hashes = [];
  const seen = new Set();
  let prev = GENESIS_PREV;
  let lastSeq = 0;
  for (let i = 0; i < points.length; i += 1) {
    const point = points[i];
    const checked = await verifyCrossPoint(point);
    if (seen.has(checked.h)) fail("CROSS_REFUSE", "duplicate cross-lattice hash");
    seen.add(checked.h);
    const parent = String(point.prev_cross || "");
    if (i === 0 && parent !== GENESIS_PREV) fail("CROSS_REFUSE", "full chain must start at genesis prev_cross");
    if (i > 0 && parent !== prev) fail("CROSS_REFUSE", "prev_cross does not cite the previous point hash");
    const seq = Number(point.source_seq);
    if (!(seq > lastSeq)) fail("CROSS_REFUSE", "source_seq must be strictly monotonic");
    lastSeq = seq;
    hashes.push(checked.h);
    prev = checked.h;
  }
  return { ok: true, n: points.length, hashes, tip: hashes.length ? hashes[hashes.length - 1] : GENESIS_PREV, rewrite: false };
}

export async function goldenCrossPoint() {
  const core = crossCore(GOLDEN_CROSS_CORE);
  const h = await crossDigest(core);
  if (h !== GOLDEN_CROSS_H) throw new Error("golden 4DM-CROSS-LATTICE-V1 vector drifted");
  return { ...core, h };
}
