// /api/files/* — the file vault behind /files (static/files.html).
// Files live in a PRIVATE Vercel Blob store; the browser uploads straight to Blob through a presigned URL for one
// pathname (functions only take 4.5 MB per request) and downloads through a 5-minute signed URL, saving the file under
// the name kept in Turso (Blob's own Content-Disposition percent-encodes non-ASCII names).
// Signed tokens are store-wide ("*"): Blob mangles a non-ASCII pathname scope (UTF-8 read as Latin-1, 2026-10-09), and
// the client never gets the signing key — each URL is signed here for one pathname and a URL edited to another path
// is refused (403 "invalid presigned signature", tested 2026-10-09). File records (folder, tags,
// versions, expiry) are in Turso. Every action needs the session cookie set by /api/files/login.
//
// Env: FILES_PASSWORD_HASH (scripts/vault_password_hash.mjs), BLOB_STORE_ID (added when the Blob store is connected;
// the SDK signs in with Vercel's short-lived OIDC token, so no long-lived read-write token is needed),
// TURSO_DATABASE_URL / TURSO_AUTH_TOKEN (already used by the Python API), CRON_SECRET.
import { del, get, head, issueSignedToken, list, presignUrl, put } from "@vercel/blob";
import { Readable } from "node:stream";
import { handleUploadPresigned } from "@vercel/blob/client";
import { createClient } from "@libsql/client/web";
import crypto from "node:crypto";
import {
  CLEAR_COOKIE, LOGIN_LOCK_MIN, LOGIN_MAX_FAILS, MAX_FILE_BYTES, PATH_RE, STORE_CAP_BYTES,
  checkSession, cleanFolder, cleanName, cleanTags, expiryFrom, extendedExpiry, groupKey, makeSession, newPathname,
  readCookie, sessionCookie, verifyPassword,
} from "../lib/vault.js";
import { NOTES_SCHEMA, NoteError, deleteNote, listNotes, saveNote } from "../lib/notes.js";

const MIN = 60 * 1000;
const PART_CHUNK = 3 * 1024 * 1024;   // raw bytes per proxied chunk; base64 of this stays < 4.5 MB (the function body cap)
let _db, _schema;

function db() {
  if (!_db) {
    const url = (process.env.TURSO_DATABASE_URL || "").replace(/^libsql:\/\//, "https://");
    _db = createClient({ url, authToken: process.env.TURSO_AUTH_TOKEN });
  }
  if (!_schema) {
    _schema = _db.batch([
      `CREATE TABLE IF NOT EXISTS vault_files (
         id TEXT PRIMARY KEY, folder TEXT NOT NULL, name TEXT NOT NULL, gkey TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '',
         version INTEGER NOT NULL, size INTEGER NOT NULL, content_type TEXT, pathname TEXT NOT NULL UNIQUE,
         uploaded_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)`,
      "CREATE INDEX IF NOT EXISTS vault_files_gkey ON vault_files(gkey)",
      `CREATE TABLE IF NOT EXISTS vault_login (
         ip TEXT PRIMARY KEY, fails INTEGER NOT NULL, first_at INTEGER NOT NULL, locked_until INTEGER NOT NULL DEFAULT 0)`,
      ...NOTES_SCHEMA,
    ], "write").catch((e) => { _schema = null; throw e; });
  }
  return _schema.then(() => _db);
}

const send = (res, status, obj) => {
  res.setHeader("Cache-Control", "no-store");
  res.status(status).json(obj);
};

class HttpError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

function authed(req) {
  return checkSession(readCookie(req.headers.cookie), process.env.FILES_PASSWORD_HASH);
}

function clientIp(req) {
  return String(req.headers["x-real-ip"] || String(req.headers["x-forwarded-for"] || "").split(",")[0] || "unknown").trim();
}

async function usedBytes(d) {
  const r = await d.execute("SELECT COALESCE(SUM(size), 0) AS n FROM vault_files");
  return Number(r.rows[0].n);
}

// ---------------------------------------------------------------- actions
async function login(req, res) {
  const stored = process.env.FILES_PASSWORD_HASH;
  if (!stored) throw new HttpError(503, "비밀번호가 아직 설정되지 않았습니다 (FILES_PASSWORD_HASH).");
  const d = await db();
  const ip = clientIp(req), now = Date.now();
  const row = (await d.execute({ sql: "SELECT fails, first_at, locked_until FROM vault_login WHERE ip = ?", args: [ip] })).rows[0];
  if (row && Number(row.locked_until) > now) {
    throw new HttpError(429, `로그인 시도가 너무 많습니다. ${Math.ceil((Number(row.locked_until) - now) / MIN)}분 후 다시 시도하세요.`);
  }
  if (verifyPassword(req.body?.password, stored)) {
    await d.execute({ sql: "DELETE FROM vault_login WHERE ip = ?", args: [ip] });
    res.setHeader("Set-Cookie", sessionCookie(makeSession(stored)));
    return send(res, 200, { ok: true });
  }
  const fresh = !row || now - Number(row.first_at) > LOGIN_LOCK_MIN * MIN;
  const fails = fresh ? 1 : Number(row.fails) + 1;
  const lockedUntil = fails >= LOGIN_MAX_FAILS ? now + LOGIN_LOCK_MIN * MIN : 0;
  await d.execute({
    sql: `INSERT INTO vault_login (ip, fails, first_at, locked_until) VALUES (?, ?, ?, ?)
          ON CONFLICT(ip) DO UPDATE SET fails = excluded.fails, first_at = excluded.first_at, locked_until = excluded.locked_until`,
    args: [ip, fails, fresh ? now : Number(row.first_at), lockedUntil],
  });
  throw new HttpError(401, lockedUntil ? `비밀번호가 ${LOGIN_MAX_FAILS}회 틀려 ${LOGIN_LOCK_MIN}분간 잠깁니다.`
    : `비밀번호가 틀렸습니다 (${fails}/${LOGIN_MAX_FAILS}).`);
}

async function prepare(req, res) {
  const name = cleanName(req.body?.name);
  const size = Number(req.body?.size);
  if (!name) throw new HttpError(400, "파일 이름이 비어 있습니다.");
  if (!(size > 0)) throw new HttpError(400, "빈 파일은 올릴 수 없습니다.");
  if (size > MAX_FILE_BYTES) throw new HttpError(413, `파일이 ${MAX_FILE_BYTES / 1048576}MB를 넘습니다.`);
  const used = await usedBytes(await db());
  if (used + size > STORE_CAP_BYTES) {
    throw new HttpError(507, `저장 공간이 부족합니다 (사용 ${Math.round(used / 1048576)}MB / 한도 ${STORE_CAP_BYTES / 1048576}MB). 파일을 지운 뒤 다시 올리세요.`);
  }
  send(res, 200, { pathname: newPathname(name) });
}

async function uploadToken(req, res) {
  const out = await handleUploadPresigned({
    body: req.body,
    request: req,
    getSignedToken: async (pathname) => {
      if (!authed(req)) throw new Error("로그인이 필요합니다.");
      if (!PATH_RE.test(pathname)) throw new Error("허용되지 않는 경로입니다.");
      const validUntil = Date.now() + 30 * MIN;
      const token = await issueSignedToken({ pathname: "*", operations: ["put"], maximumSizeInBytes: MAX_FILE_BYTES, validUntil });
      return {
        token,
        urlOptions: { maximumSizeInBytes: MAX_FILE_BYTES, addRandomSuffix: false, allowOverwrite: false, validUntil },
      };
    },
  });
  send(res, 200, out);
}

async function commit(req, res) {
  const { pathname } = req.body || {};
  const name = cleanName(req.body?.name);
  const folder = cleanFolder(req.body?.folder);
  const tags = cleanTags(req.body?.tags);
  if (!PATH_RE.test(String(pathname || "")) || pathname.split("/").pop() !== name) {
    throw new HttpError(400, "업로드 정보가 맞지 않습니다.");
  }
  const blob = await head(pathname).catch(() => null);   // the file must really be in the store
  if (!blob) throw new HttpError(404, "저장소에서 파일을 찾지 못했습니다. 다시 올려 주세요.");
  const d = await db();
  const dup = (await d.execute({ sql: "SELECT id FROM vault_files WHERE pathname = ?", args: [pathname] })).rows[0];
  if (dup) return send(res, 200, { ok: true, id: dup.id });
  const gkey = groupKey(folder, name);
  const prev = (await d.execute({ sql: "SELECT version, tags FROM vault_files WHERE gkey = ? ORDER BY version DESC LIMIT 1", args: [gkey] })).rows[0];
  const v = { v: prev ? Number(prev.version) : 0 };
  if (!tags.length && prev?.tags) tags.push(...prev.tags.split(","));   // a new version with no tags keeps the file's tags
  const now = Date.now(), id = crypto.randomUUID();
  await d.execute({
    sql: `INSERT INTO vault_files (id, folder, name, gkey, tags, version, size, content_type, pathname, uploaded_at, expires_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
    args: [id, folder, name, gkey, tags.join(","), Number(v.v) + 1, blob.size, blob.contentType || "", pathname, now, expiryFrom(now)],
  });
  send(res, 200, { ok: true, id, version: Number(v.v) + 1 });
}

// ---- proxied upload (for a network that blocks the direct PUT to *.blob.vercel-storage.com) ----
// The browser sends the file in <= PART_CHUNK pieces, base64 in JSON, to this host — the one it
// already reaches (login works) — never to the Blob host. Each piece lands as its own private blob
// under vault/<id>/.parts/; "assemble" streams them into the final blob server-side and deletes them.
function _partsPrefix(pathname) {
  return `vault/${pathname.split("/")[1]}/.parts/`;
}

async function uploadPart(req, res) {
  const { pathname, data } = req.body || {};
  const index = Number(req.body?.index);
  if (!PATH_RE.test(String(pathname || ""))) throw new HttpError(400, "허용되지 않는 경로입니다.");
  if (!Number.isInteger(index) || index < 0 || index > 999) throw new HttpError(400, "조각 번호가 잘못되었습니다.");
  if (typeof data !== "string" || !data) throw new HttpError(400, "조각 데이터가 비어 있습니다.");
  const buf = Buffer.from(data, "base64");
  if (!buf.length || buf.length > PART_CHUNK + 4096) throw new HttpError(413, "조각이 너무 큽니다.");
  await put(`${_partsPrefix(pathname)}${String(index).padStart(5, "0")}`, buf,
            { access: "private", addRandomSuffix: false, allowOverwrite: true });
  send(res, 200, { ok: true });
}

async function* _concatParts(paths) {
  for (const p of paths) {
    const r = await get(p, { access: "private" });
    if (!r || r.statusCode !== 200) throw new HttpError(409, "업로드한 조각을 찾지 못했습니다. 다시 올려 주세요.");
    for await (const chunk of r.stream) yield chunk;
  }
}

async function assemble(req, res) {
  const { pathname, contentType } = req.body || {};
  const name = cleanName(req.body?.name);
  const parts = Number(req.body?.parts);
  if (!PATH_RE.test(String(pathname || "")) || pathname.split("/").pop() !== name) {
    throw new HttpError(400, "업로드 정보가 맞지 않습니다.");
  }
  if (!Number.isInteger(parts) || parts < 1 || parts > 999) throw new HttpError(400, "조각 수가 잘못되었습니다.");
  const prefix = _partsPrefix(pathname);
  const paths = Array.from({ length: parts }, (_, i) => `${prefix}${String(i).padStart(5, "0")}`);
  await put(pathname, Readable.from(_concatParts(paths)),
            { access: "private", addRandomSuffix: false, allowOverwrite: false, multipart: true,
              contentType: contentType || "application/octet-stream" });
  await del(paths).catch(() => {});          // the temporary pieces are no longer needed
  send(res, 200, { ok: true });
}

async function removeExpired(d, now = Date.now()) {
  const gone = (await d.execute({ sql: "SELECT id, pathname FROM vault_files WHERE expires_at <= ?", args: [now] })).rows;
  if (!gone.length) return 0;
  await del(gone.map((r) => r.pathname));
  await d.batch(gone.map((r) => ({ sql: "DELETE FROM vault_files WHERE id = ?", args: [r.id] })), "write");
  return gone.length;
}

async function listFiles(req, res) {
  const d = await db();
  await removeExpired(d);
  const rows = (await d.execute(
    "SELECT id, folder, name, gkey, tags, version, size, content_type, uploaded_at, expires_at FROM vault_files ORDER BY uploaded_at DESC",
  )).rows;
  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r.gkey)) {
      groups.set(r.gkey, { gkey: r.gkey, folder: r.folder, name: r.name, tags: r.tags ? r.tags.split(",") : [], versions: [] });
    }
    groups.get(r.gkey).versions.push({
      id: r.id, version: Number(r.version), size: Number(r.size), contentType: r.content_type,
      uploadedAt: Number(r.uploaded_at), expiresAt: Number(r.expires_at),
    });
  }
  const used = rows.reduce((s, r) => s + Number(r.size), 0);
  send(res, 200, { files: [...groups.values()], usage: { bytes: used, cap: STORE_CAP_BYTES, maxFile: MAX_FILE_BYTES } });
}

async function download(req, res) {
  const d = await db();
  const r = (await d.execute({
    sql: "SELECT pathname, name, version, size, expires_at FROM vault_files WHERE id = ?", args: [String(req.query.id || "")],
  })).rows[0];
  if (!r || Number(r.expires_at) <= Date.now()) throw new HttpError(404, "파일이 없거나 만료되었습니다.");
  const validUntil = Date.now() + 5 * MIN;
  const token = await issueSignedToken({ pathname: "*", operations: ["get"], validUntil });
  const { presignedUrl } = await presignUrl(token, { operation: "get", pathname: r.pathname, access: "private", validUntil });
  send(res, 200, { url: presignedUrl, name: r.name, size: Number(r.size) });
}

async function groupRows(d, gkey) {
  const rows = (await d.execute({ sql: "SELECT id, name, pathname, expires_at FROM vault_files WHERE gkey = ?", args: [String(gkey || "")] })).rows;
  if (!rows.length) throw new HttpError(404, "파일을 찾지 못했습니다.");
  return rows;
}

async function edit(req, res) {
  const d = await db();
  const rows = await groupRows(d, req.body?.gkey);
  const name = cleanName(req.body?.name);
  const folder = cleanFolder(req.body?.folder);
  const tags = cleanTags(req.body?.tags).join(",");
  if (!name) throw new HttpError(400, "이름이 비어 있습니다.");
  const gkey = groupKey(folder, name);
  if (gkey !== req.body.gkey) {
    const clash = (await d.execute({ sql: "SELECT 1 FROM vault_files WHERE gkey = ? LIMIT 1", args: [gkey] })).rows[0];
    if (clash) throw new HttpError(409, "같은 폴더에 같은 이름의 파일이 이미 있습니다.");
  }
  // downloads are saved under the name kept here, so a rename never touches the blob
  await d.batch(rows.map((r) => ({
    sql: "UPDATE vault_files SET name = ?, folder = ?, gkey = ?, tags = ? WHERE id = ?", args: [name, folder, gkey, tags, r.id],
  })), "write");
  send(res, 200, { ok: true, gkey });
}

async function extend(req, res) {
  const d = await db();
  const rows = await groupRows(d, req.body?.gkey);
  const now = Date.now();
  await d.batch(rows.map((r) => ({
    sql: "UPDATE vault_files SET expires_at = ? WHERE id = ?", args: [extendedExpiry(Number(r.expires_at), now), r.id],
  })), "write");
  send(res, 200, { ok: true });
}

async function remove(req, res) {
  const d = await db();
  let rows;
  if (req.body?.id) {
    rows = (await d.execute({ sql: "SELECT id, pathname FROM vault_files WHERE id = ?", args: [String(req.body.id)] })).rows;
    if (!rows.length) throw new HttpError(404, "파일을 찾지 못했습니다.");
  } else {
    rows = await groupRows(d, req.body?.gkey);
  }
  await del(rows.map((r) => r.pathname));
  await d.batch(rows.map((r) => ({ sql: "DELETE FROM vault_files WHERE id = ?", args: [r.id] })), "write");
  send(res, 200, { ok: true, deleted: rows.length });
}

// Daily cron: expired files, plus blobs that were uploaded but never recorded (a closed tab mid-upload).
async function cleanup(req, res) {
  const secret = process.env.CRON_SECRET;
  if (!secret || req.headers.authorization !== `Bearer ${secret}`) throw new HttpError(401, "unauthorized");
  const d = await db();
  const expired = await removeExpired(d);
  const known = new Set((await d.execute("SELECT pathname FROM vault_files")).rows.map((r) => r.pathname));
  const stale = [];
  let cursor;
  do {
    const page = await list({ prefix: "vault/", cursor, limit: 1000 });
    for (const b of page.blobs) {
      if (!known.has(b.pathname) && Date.now() - new Date(b.uploadedAt).getTime() > 24 * 60 * MIN) stale.push(b.pathname);
    }
    cursor = page.hasMore ? page.cursor : undefined;
  } while (cursor);
  if (stale.length) await del(stale);
  send(res, 200, { ok: true, expired, orphans: stale.length });
}

// ---------------------------------------------------------------- text notes (lib/notes.js)
async function notes(req, res) {
  send(res, 200, { notes: await listNotes(await db()) });
}

async function noteSave(req, res) {
  const b = req.body || {};
  const note = await saveNote(await db(), { id: b.id, title: b.title, body: b.body, baseUpdatedAt: b.baseUpdatedAt });
  send(res, 200, { ok: true, note });
}

async function noteDelete(req, res) {
  await deleteNote(await db(), req.body?.id);
  send(res, 200, { ok: true });
}

// ---------------------------------------------------------------- routing
const ROUTES = {
  "GET session": async (req, res) => send(res, 200, { authed: authed(req), configured: Boolean(process.env.FILES_PASSWORD_HASH) }),
  "POST login": login,
  "POST logout": async (req, res) => { res.setHeader("Set-Cookie", CLEAR_COOKIE); send(res, 200, { ok: true }); },
  "POST prepare": prepare,
  "POST upload": uploadToken,
  "POST commit": commit,
  "POST part": uploadPart,
  "POST assemble": assemble,
  "GET list": listFiles,
  "GET download": download,
  "POST edit": edit,
  "POST extend": extend,
  "POST delete": remove,
  "GET cleanup": cleanup,
  "GET notes": notes,
  "POST notesave": noteSave,
  "POST notedelete": noteDelete,
};
const OPEN = new Set(["GET session", "POST login", "POST logout", "POST upload", "GET cleanup"]);  // upload checks the cookie itself

export default async function handler(req, res) {
  const action = String(req.query.a || new URL(req.url, "http://x").pathname.split("/").pop() || "");
  const key = `${req.method} ${action}`;
  const fn = ROUTES[key];
  try {
    if (!fn) throw new HttpError(404, "not found");
    // POSTs must carry a custom header: a cross-site form or fetch cannot add one without a CORS preflight we never grant
    if (req.method === "POST" && req.headers["x-vault"] !== "1") throw new HttpError(403, "forbidden");
    if (!OPEN.has(key) && !authed(req)) throw new HttpError(401, "로그인이 필요합니다.");
    await fn(req, res);
  } catch (e) {
    const status = e instanceof HttpError || e instanceof NoteError ? e.status : (key === "POST upload" ? 400 : 500);
    if (status >= 500) console.error(`[files] ${key}`, e);
    send(res, status, { error: e instanceof HttpError || e instanceof NoteError || key === "POST upload" ? e.message : "서버 오류가 발생했습니다." });
  }
}
