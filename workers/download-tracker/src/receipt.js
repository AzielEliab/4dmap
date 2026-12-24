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

export async function payloadHash(payload) {
  return sha256Hex(utf8(jcsDumps(payload)));
}

export function receiptCore(fields) {
  return {
    actor_ref: String(fields.actor_ref || ""),
    id: String(fields.id || ""),
    kind: String(fields.kind || ""),
    parents: [...new Set(fields.parents || [])].map(String).sort(),
    payload_hash: String(fields.payload_hash || ""),
    policy_version: String(fields.policy_version || ""),
    prev: String(fields.prev || GENESIS_PREV),
    rail: String(fields.rail || ""),
    recorded_at: String(fields.recorded_at || ""),
    schema: String(fields.schema || RECEIPT_SCHEMA),
    seq: String(fields.seq || ""),
  };
}

export async function receiptDigest(core) {
  return domainHash("4DM-RECEIPT-V1", receiptCore(core));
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

export function crossCore(fields) {
  const hexOrNull = (v) => (v == null || v === "" ? null : String(v).toLowerCase());
  return {
    card_h: hexOrNull(fields.card_h),
    document_hash: hexOrNull(fields.document_hash),
    prev_cross: hexOrNull(fields.prev_cross) || GENESIS_PREV,
    receipt_h: hexOrNull(fields.receipt_h),
    recorded_at: String(fields.recorded_at || ""),
    runtime_primary: hexOrNull(fields.runtime_primary),
    runtime_secondary: hexOrNull(fields.runtime_secondary),
    schema: String(fields.schema || CROSS_SCHEMA),
    source_chain: String(fields.source_chain || ""),
    source_seq: String(fields.source_seq || ""),
    source_surface: String(fields.source_surface || ""),
  };
}

export async function crossDigest(core) {
  return domainHash("4DM-CROSS-LATTICE-V1", crossCore(core));
}

export async function goldenCrossPoint() {
  const core = crossCore(GOLDEN_CROSS_CORE);
  const h = await crossDigest(core);
  if (h !== GOLDEN_CROSS_H) throw new Error("golden 4DM-CROSS-LATTICE-V1 vector drifted");
  return { ...core, h };
}
