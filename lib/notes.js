// Text notes on /pages (formerly /files): write, save, reopen, edit, delete. Plain text kept in Turso (the same database as the file
// records), not in Blob: a note is small, and a row needs no upload, no signed URL and no cleanup cron.
// Notes do not expire (files do, after 30 days). Behind the same vault login as the files (api/files.js).
//
// Every function takes the database client `d` ({ execute, batch } as in @libsql/client), so tests can pass a
// local SQLite one (tests/notes.test.mjs).
import crypto from "node:crypto";

export const MAX_NOTE_CHARS = 200_000;     // one note (~200 KB of Korean text is ~600 KB UTF-8; under the 4.5 MB body cap)
export const MAX_NOTES = 2000;
export const MAX_TITLE_CHARS = 120;

export const NOTES_SCHEMA = [
  `CREATE TABLE IF NOT EXISTS vault_notes (
     id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
     created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)`,
  "CREATE INDEX IF NOT EXISTS vault_notes_updated ON vault_notes(updated_at)",
];

export class NoteError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

// Title: one line, trimmed, capped. An empty title is taken from the body's first non-empty line.
export function cleanTitle(title, body = "") {
  const one = (s) => String(s || "").normalize("NFC").replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  let t = one(title);
  if (!t) t = one(String(body || "").split(/\r?\n/).find((l) => l.trim()) || "");
  if (!t) t = "제목 없음";
  return [...t].slice(0, MAX_TITLE_CHARS).join("");
}

// Body: kept as written (line breaks and spaces), only NFC-normalised, CRLF -> LF and NUL removed.
export function cleanBody(body) {
  return String(body ?? "").normalize("NFC").replace(/\r\n?/g, "\n").replace(/\u0000/g, "");
}

const row = (r) => ({
  id: r.id, title: r.title, body: r.body, createdAt: Number(r.created_at), updatedAt: Number(r.updated_at),
});

export async function listNotes(d) {
  const rows = (await d.execute(
    "SELECT id, title, body, created_at, updated_at FROM vault_notes ORDER BY updated_at DESC, id",
  )).rows;
  return rows.map(row);
}

// Create (no id) or update (id). `baseUpdatedAt` is the updated_at the editor loaded: if the note changed since
// (saved from another device or tab), the save is refused with 409 instead of silently overwriting it.
export async function saveNote(d, { id, title, body, baseUpdatedAt } = {}, now = Date.now()) {
  const b = cleanBody(body);
  if (!b.trim() && !String(title || "").trim()) throw new NoteError(400, "메모가 비어 있습니다.");
  if (b.length > MAX_NOTE_CHARS) throw new NoteError(413, `메모가 너무 깁니다 (최대 ${MAX_NOTE_CHARS.toLocaleString()}자).`);
  const t = cleanTitle(title, b);
  if (!id) {
    const n = Number((await d.execute("SELECT COUNT(*) AS n FROM vault_notes")).rows[0].n);
    if (n >= MAX_NOTES) throw new NoteError(507, `메모가 ${MAX_NOTES}개를 넘었습니다. 오래된 메모를 지운 뒤 저장하세요.`);
    const newId = crypto.randomUUID();
    await d.execute({
      sql: "INSERT INTO vault_notes (id, title, body, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
      args: [newId, t, b, now, now],
    });
    return { id: newId, title: t, body: b, createdAt: now, updatedAt: now };
  }
  const cur = (await d.execute({
    sql: "SELECT id, title, body, created_at, updated_at FROM vault_notes WHERE id = ?", args: [String(id)],
  })).rows[0];
  if (!cur) throw new NoteError(404, "메모를 찾지 못했습니다. 삭제되었을 수 있습니다.");
  if (baseUpdatedAt !== undefined && baseUpdatedAt !== null && Number(baseUpdatedAt) !== Number(cur.updated_at)) {
    throw new NoteError(409, "다른 곳에서 이 메모가 먼저 수정되었습니다. 지금 내용을 복사해 두고 새로고침하세요.");
  }
  const updatedAt = Math.max(now, Number(cur.updated_at) + 1);   // strictly increasing, so the 409 check always works
  // The WHERE on updated_at makes the check and the write one step: a save that lands in between changes 0 rows.
  const r = await d.execute({
    sql: "UPDATE vault_notes SET title = ?, body = ?, updated_at = ? WHERE id = ? AND updated_at = ?",
    args: [t, b, updatedAt, cur.id, Number(cur.updated_at)],
  });
  if (Number(r.rowsAffected) !== 1) {
    throw new NoteError(409, "다른 곳에서 이 메모가 먼저 수정되었습니다. 지금 내용을 복사해 두고 새로고침하세요.");
  }
  return { id: cur.id, title: t, body: b, createdAt: Number(cur.created_at), updatedAt };
}

export async function deleteNote(d, id) {
  const r = await d.execute({ sql: "DELETE FROM vault_notes WHERE id = ?", args: [String(id || "")] });
  if (Number(r.rowsAffected) !== 1) throw new NoteError(404, "메모를 찾지 못했습니다.");
}
