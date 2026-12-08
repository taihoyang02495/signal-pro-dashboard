// node --test tests/notes.test.mjs — text notes on /files (lib/notes.js), against a local SQLite database
// that answers like @libsql/client ({ rows, rowsAffected }).
import assert from "node:assert/strict";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import * as N from "../lib/notes.js";

function fakeDb() {
  const s = new DatabaseSync(":memory:");
  for (const q of N.NOTES_SCHEMA) s.exec(q);
  return {
    async execute(q) {
      const { sql, args = [] } = typeof q === "string" ? { sql: q } : q;
      const st = s.prepare(sql);
      if (/^\s*select/i.test(sql)) return { rows: st.all(...args), rowsAffected: 0 };
      return { rows: [], rowsAffected: Number(st.run(...args).changes) };
    },
  };
}

test("title: given, else first non-empty line, else '제목 없음'; one line, capped", () => {
  assert.equal(N.cleanTitle("  SK하이닉스  메모 "), "SK하이닉스 메모");
  assert.equal(N.cleanTitle("", "\n\n  첫 줄 제목\n둘째 줄"), "첫 줄 제목");
  assert.equal(N.cleanTitle("", "   \n"), "제목 없음");
  assert.equal(N.cleanTitle("a\tb\nc"), "a b c");
  assert.equal([...N.cleanTitle("가".repeat(500))].length, N.MAX_TITLE_CHARS);
});

test("body: kept as written, CRLF -> LF, NUL removed", () => {
  assert.equal(N.cleanBody("  들여쓰기\r\n줄\r끝  "), "  들여쓰기\n줄\n끝  ");
  assert.equal(N.cleanBody("a\u0000b"), "ab");
  assert.equal(N.cleanBody(undefined), "");
});

test("create, list newest first, update, delete", async () => {
  const d = fakeDb();
  const a = await N.saveNote(d, { title: "", body: "MU 3Q 체크\n- HBM 비중" }, 1000);
  assert.equal(a.title, "MU 3Q 체크");
  const b = await N.saveNote(d, { title: "TSMC", body: "CoWoS" }, 2000);
  assert.deepEqual((await N.listNotes(d)).map((n) => n.id), [b.id, a.id]);

  const a2 = await N.saveNote(d, { id: a.id, title: "MU", body: "수정됨", baseUpdatedAt: a.updatedAt }, 3000);
  assert.equal(a2.updatedAt, 3000);
  assert.equal(a2.createdAt, 1000);
  const list = await N.listNotes(d);
  assert.equal(list[0].id, a.id);
  assert.equal(list[0].body, "수정됨");
  assert.equal(list.length, 2);

  await N.deleteNote(d, b.id);
  assert.deepEqual((await N.listNotes(d)).map((n) => n.id), [a.id]);
  await assert.rejects(N.deleteNote(d, b.id), (e) => e.status === 404);
});

test("a save over a newer version (other device/tab) is refused with 409, nothing overwritten", async () => {
  const d = fakeDb();
  const n = await N.saveNote(d, { body: "v1" }, 1000);
  await N.saveNote(d, { id: n.id, body: "기기 A", baseUpdatedAt: n.updatedAt }, 2000);
  await assert.rejects(N.saveNote(d, { id: n.id, body: "기기 B", baseUpdatedAt: n.updatedAt }, 3000), (e) => e.status === 409);
  assert.equal((await N.listNotes(d))[0].body, "기기 A");
});

test("updatedAt strictly increases even when the clock does not, so the 409 check holds", async () => {
  const d = fakeDb();
  const n = await N.saveNote(d, { body: "x" }, 5000);
  const n2 = await N.saveNote(d, { id: n.id, body: "y", baseUpdatedAt: n.updatedAt }, 5000);
  assert.ok(n2.updatedAt > n.updatedAt);
  await assert.rejects(N.saveNote(d, { id: n.id, body: "z", baseUpdatedAt: n.updatedAt }, 5000), (e) => e.status === 409);
});

test("refused: empty note, too long, unknown id", async () => {
  const d = fakeDb();
  await assert.rejects(N.saveNote(d, { title: " ", body: " \n " }), (e) => e.status === 400);
  await assert.rejects(N.saveNote(d, { body: "a".repeat(N.MAX_NOTE_CHARS + 1) }), (e) => e.status === 413);
  await assert.rejects(N.saveNote(d, { id: "nope", body: "x" }), (e) => e.status === 404);
  assert.equal((await N.listNotes(d)).length, 0);
});
