#!/usr/bin/env node
// Make the FILES_PASSWORD_HASH value for the file vault (/files). Run it yourself in a terminal:
//   node scripts/vault_password_hash.mjs
// It asks for the password twice without echoing it and prints only the scrypt hash, which goes into the Vercel
// environment variable FILES_PASSWORD_HASH. The password itself is never stored anywhere.
import readline from "node:readline";
import { hashPassword, verifyPassword } from "../lib/vault.js";

function ask(prompt) {
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: true });
    rl._writeToOutput = (s) => { if (s.includes(prompt)) rl.output.write(s); };   // hide what is typed
    rl.question(prompt, (answer) => { rl.close(); process.stdout.write("\n"); resolve(answer); });
  });
}

const a = await ask("Vault password: ");
const b = await ask("Again: ");
if (a !== b) { console.error("The two entries differ — nothing printed."); process.exit(1); }
if (a.length < 12) { console.error("Use at least 12 characters — nothing printed."); process.exit(1); }
const hash = hashPassword(a);
if (!verifyPassword(a, hash)) { console.error("Self-check failed."); process.exit(1); }
console.log(hash);
