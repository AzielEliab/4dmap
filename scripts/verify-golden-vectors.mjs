#!/usr/bin/env node
/** Independent JS verification of 4DM-RECEIPT-V1 and 4DM-CROSS-LATTICE-V1 golden vectors. */
import { goldenCrossPoint, goldenReceipt, GOLDEN_CROSS_H, GOLDEN_RECEIPT_H } from "../workers/download-tracker/src/receipt.js";

const receipt = await goldenReceipt();
const cross = await goldenCrossPoint();
if (receipt.h !== GOLDEN_RECEIPT_H) {
  console.error("receipt golden mismatch", receipt.h);
  process.exit(1);
}
if (cross.h !== GOLDEN_CROSS_H) {
  console.error("cross-lattice golden mismatch", cross.h);
  process.exit(1);
}
console.log(JSON.stringify({ ok: true, receipt_h: receipt.h, cross_h: cross.h, payload_hash: receipt.payload_hash }, null, 2));
