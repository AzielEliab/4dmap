/**
 * RFC 8785 JCS helpers for 4DM-RECEIPT-V1 and 4DM-CROSS-LATTICE-V1.
 * Legacy 4DM-CARD serialization is unchanged.
 * Author: Aziel Eliab only.
 */

export class JcsError extends Error {
  constructor(message) {
    super(message);
    this.code = "JCS_REFUSE";
    this.refused = true;
  }
}

function rejectLoneSurrogates(text, path) {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = text.charCodeAt(i + 1);
      if (!(next >= 0xdc00 && next <= 0xdfff)) throw new JcsError(`lone surrogate at ${path}`);
      i += 1;
      continue;
    }
    if (code >= 0xdc00 && code <= 0xdfff) throw new JcsError(`lone surrogate at ${path}`);
  }
}

function checkValue(value, path = "$") {
  if (value === null || typeof value === "boolean") return;
  if (typeof value === "string") {
    rejectLoneSurrogates(value, path);
    return;
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new JcsError(`non-finite number at ${path}`);
    if (!Number.isInteger(value)) throw new JcsError(`floating-point number at ${path} is refused; use a decimal string`);
    if (Math.abs(value) > Number.MAX_SAFE_INTEGER) throw new JcsError(`integer at ${path} exceeds safe range; use a string`);
    return;
  }
  if (Array.isArray(value)) {
    value.forEach((item, i) => checkValue(item, `${path}[${i}]`));
    return;
  }
  if (value && typeof value === "object") {
    for (const key of Object.keys(value)) {
      rejectLoneSurrogates(key, `${path}.<key>`);
      checkValue(value[key], `${path}.${key}`);
    }
    return;
  }
  throw new JcsError(`unsupported JSON type at ${path}`);
}

export function canonicalize(value) {
  checkValue(value);
  if (Array.isArray(value)) return value.map(canonicalize);
  if (value && typeof value === "object") {
    const out = {};
    for (const key of Object.keys(value).sort()) out[key] = canonicalize(value[key]);
    return out;
  }
  return value;
}

export function jcsDumps(value) {
  return JSON.stringify(canonicalize(value));
}

export function parseStrict(text) {
  const seenStack = [];
  return JSON.parse(text, function revive(key, value) {
    return value;
  });
}

export async function sha256Hex(bytes) {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function utf8(text) {
  return new TextEncoder().encode(text);
}

export async function domainHash(domain, core) {
  const prefix = utf8(domain);
  const zero = new Uint8Array([0]);
  const body = utf8(jcsDumps(core));
  const material = new Uint8Array(prefix.length + 1 + body.length);
  material.set(prefix, 0);
  material.set(zero, prefix.length);
  material.set(body, prefix.length + 1);
  return sha256Hex(material);
}
