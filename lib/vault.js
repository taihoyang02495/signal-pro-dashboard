// File vault (/files) — pure helpers shared by api/files.js and tests/vault.test.mjs.
// No I/O here: password hashing, the session cookie, file-name and pathname rules, expiry dates.
import crypto from "node:crypto";

export const SESSION_DAYS = 30;
export const RETENTION_DAYS = 30;
export const EXTEND_DAYS = 30;
export const MAX_FILE_BYTES = 100 * 1024 * 1024;     // one file
export const STORE_CAP_BYTES = 900 * 1024 * 1024;    // Hobby includes 1 GB; Blob locks for 30 days if it is exceeded
export const LOGIN_MAX_FAILS = 5;
export const LOGIN_LOCK_MIN = 15;
export const COOKIE = "vault_session";
const DAY = 24 * 60 * 60 * 1000;

// ---- password: "scrypt$N$r$p$<salt b64>$<hash b64>", made by scripts/vault_password_hash.mjs
const SCRYPT = { N: 1 << 15, r: 8, p: 1, keylen: 32 };

export function hashPassword(password, salt = crypto.randomBytes(16)) {
  const { N, r, p, keylen } = SCRYPT;
  const key = crypto.scryptSync(password.normalize("NFC"), salt, keylen, { N, r, p, maxmem: 128 * N * r * 2 });
  return `scrypt$${N}$${r}$${p}$${salt.toString("base64")}$${key.toString("base64")}`;
}

export function verifyPassword(password, stored) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 6 || parts[0] !== "scrypt" || typeof password !== "string" || !password) return false;
  const [N, r, p] = parts.slice(1, 4).map(Number);
  const salt = Buffer.from(parts[4], "base64");
  const want = Buffer.from(parts[5], "base64");
  let got;
  try {
    got = crypto.scryptSync(password.normalize("NFC"), salt, want.length, { N, r, p, maxmem: 128 * N * r * 2 });
  } catch {
    return false;
  }
  return got.length === want.length && crypto.timingSafeEqual(got, want);
}

// ---- session cookie: "<expiry ms>.<HMAC>". The key is derived from the stored password hash, so changing the
// password signs every device out.
function sessionKey(passwordHash) {
  return crypto.createHash("sha256").update(`vault-session|${passwordHash}`).digest();
}

export function makeSession(passwordHash, now = Date.now()) {
  const exp = now + SESSION_DAYS * DAY;
  const sig = crypto.createHmac("sha256", sessionKey(passwordHash)).update(`v1.${exp}`).digest("base64url");
  return `${exp}.${sig}`;
}

export function checkSession(value, passwordHash, now = Date.now()) {
  if (!passwordHash || typeof value !== "string") return false;
  const m = /^(\d{13})\.([A-Za-z0-9_-]{43})$/.exec(value);
  if (!m || Number(m[1]) <= now) return false;
  const want = crypto.createHmac("sha256", sessionKey(passwordHash)).update(`v1.${m[1]}`).digest();
  const got = Buffer.from(m[2], "base64url");
  return got.length === want.length && crypto.timingSafeEqual(got, want);
}

export function sessionCookie(value) {
  return `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${SESSION_DAYS * 24 * 3600}`;
}

export const CLEAR_COOKIE = `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0`;

export function readCookie(header, name = COOKIE) {
  for (const part of String(header || "").split(";")) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i).trim() === name) return part.slice(i + 1).trim();
  }
  return null;
}

// ---- names
const BAD_CHARS = /[\u0000-\u001f\u007f/\\?#%*:|"<>]/g;

export function cleanName(name) {
  const s = String(name || "").normalize("NFC").replace(BAD_CHARS, "_").replace(/\s+/g, " ").trim()
    .replace(/^\.+/, "");
  if (!s) return "";
  if (s.length <= 150) return s;
  const dot = s.lastIndexOf(".");
  const ext = dot > 0 && s.length - dot <= 12 ? s.slice(dot) : "";
  return s.slice(0, 150 - ext.length) + ext;
}

export function cleanFolder(folder) {
  return String(folder || "").normalize("NFC").split("/").map((p) => cleanName(p)).filter(Boolean).join("/").slice(0, 120);
}

export function cleanTags(tags) {
  const list = Array.isArray(tags) ? tags : String(tags || "").split(",");
  const out = [];
  for (const t of list) {
    const c = cleanName(t).replace(/,/g, " ").slice(0, 40);
    if (c && !out.includes(c)) out.push(c);
  }
  return out.slice(0, 20);
}

// Blob pathname for a new upload: vault/<random id>/<file name>. The id keeps every version apart; the name shown and
// saved on download is the one in Turso, so a rename leaves the blob where it is.
export const PATH_RE = /^vault\/[0-9a-f]{32}\/[^/]{1,150}$/;

export function newPathname(name) {
  return `vault/${crypto.randomBytes(16).toString("hex")}/${cleanName(name)}`;
}

// Same folder + same name (case-insensitive) = versions of one file. "//" cannot occur inside a cleaned folder
// (empty segments are dropped) and "/" cannot occur in a cleaned name, so the key is unambiguous. It is plain text:
// it goes through HTML attributes and the database (a NUL separator did not survive either, 2026-10-09).
export function groupKey(folder, name) {
  return `${cleanFolder(folder).toLowerCase()}//${cleanName(name).toLowerCase()}`;
}

// ---- dates
export function expiryFrom(uploadedMs) {
  return uploadedMs + RETENTION_DAYS * DAY;
}

export const MAX_AHEAD_DAYS = 90;   // repeated "extend" clicks stop at 90 days from today

export function extendedExpiry(expiresMs, now = Date.now()) {
  return Math.min(Math.max(expiresMs, now) + EXTEND_DAYS * DAY, now + MAX_AHEAD_DAYS * DAY);
}

export function daysLeft(expiresMs, now = Date.now()) {
  return Math.ceil((expiresMs - now) / DAY);
}
