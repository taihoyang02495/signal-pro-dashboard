// node --test tests/vault.test.mjs — the file vault's auth, naming and expiry rules (lib/vault.js).
import assert from "node:assert/strict";
import test from "node:test";
import * as V from "../lib/vault.js";

const DAY = 24 * 3600 * 1000;
const HASH = V.hashPassword("correct horse battery");

test("password: right one passes, wrong / empty / malformed fail", () => {
  assert.ok(V.verifyPassword("correct horse battery", HASH));
  assert.ok(!V.verifyPassword("correct horse batterY", HASH));
  assert.ok(!V.verifyPassword("", HASH));
  assert.ok(!V.verifyPassword(undefined, HASH));
  assert.ok(!V.verifyPassword("x", "plain-text"));
  assert.notEqual(V.hashPassword("same"), V.hashPassword("same"), "salted");
});

test("session: valid for 30 days, tamper-proof, tied to the password hash", () => {
  const now = Date.UTC(2026, 9, 9);
  const s = V.makeSession(HASH, now);
  assert.ok(V.checkSession(s, HASH, now + 29 * DAY));
  assert.ok(!V.checkSession(s, HASH, now + 30 * DAY + 1), "expired");
  const [exp, sig] = s.split(".");
  assert.ok(!V.checkSession(`${Number(exp) + DAY}.${sig}`, HASH, now), "expiry edited");
  assert.ok(!V.checkSession(s, V.hashPassword("another password"), now), "password changed -> signed out");
  assert.ok(!V.checkSession(s, undefined, now), "not configured");
  assert.ok(!V.checkSession("garbage", HASH, now));
});

test("cookie header: flags and parsing", () => {
  const c = V.sessionCookie("abc");
  for (const flag of ["HttpOnly", "Secure", "SameSite=Strict", "Path=/", `Max-Age=${30 * 24 * 3600}`]) assert.ok(c.includes(flag), flag);
  assert.equal(V.readCookie(`a=1; ${V.COOKIE}=xyz; b=2`), "xyz");
  assert.equal(V.readCookie("a=1"), null);
});

test("names: Korean kept, path characters removed, long names keep the extension", () => {
  assert.equal(V.cleanName("SK하이닉스 3Q 프리뷰.docx"), "SK하이닉스 3Q 프리뷰.docx");
  assert.equal(V.cleanName("../a/b\\c?.xlsx"), "_a_b_c_.xlsx");
  assert.equal(V.cleanName("..."), "");
  const long = V.cleanName("x".repeat(300) + ".xlsm");
  assert.equal(long.length, 150);
  assert.ok(long.endsWith(".xlsm"));
  assert.equal(V.cleanFolder("/리서치//MU/ "), "리서치/MU");
  assert.deepEqual(V.cleanTags("memory, MU,memory, ,a,b"), ["memory", "MU", "a", "b"]);
});

test("pathnames: new ones match the accepted pattern, others do not", () => {
  const p = V.newPathname("모델 v2.xlsx");
  assert.match(p, V.PATH_RE);
  assert.ok(p.endsWith("/모델 v2.xlsx"));
  for (const bad of ["vault/abc/x.xlsx", "other/0123456789abcdef0123456789abcdef/x.xlsx",
    "vault/0123456789abcdef0123456789abcdef/a/b.xlsx", "vault/0123456789abcdef0123456789abcdef/"]) {
    assert.doesNotMatch(bad, V.PATH_RE, bad);
  }
});

test("versions: same folder + same name (any case) is one file", () => {
  assert.equal(V.groupKey("MU", "Model.xlsx"), V.groupKey("mu", "model.XLSX"));
  assert.notEqual(V.groupKey("MU", "Model.xlsx"), V.groupKey("SNDK", "Model.xlsx"));
  assert.notEqual(V.groupKey("a/b", "c.xlsx"), V.groupKey("a", "b/c.xlsx"), "a slash in a name cannot fake a folder");
  assert.doesNotMatch(V.groupKey("리서치/MU", "모델.xlsx"), /[\u0000-\u001f]/, "no control characters");
});

test("expiry: 30 days, extend adds 30 days from the later of expiry or today, at most 90 days ahead", () => {
  const now = Date.UTC(2026, 9, 9);
  assert.equal(V.expiryFrom(now), now + 30 * DAY);
  assert.equal(V.extendedExpiry(now + 2 * DAY, now), now + 32 * DAY);
  assert.equal(V.extendedExpiry(now - 5 * DAY, now), now + 30 * DAY);
  assert.equal(V.extendedExpiry(now + 80 * DAY, now), now + 90 * DAY);
  assert.equal(V.daysLeft(now + 2.5 * DAY, now), 3);
});
