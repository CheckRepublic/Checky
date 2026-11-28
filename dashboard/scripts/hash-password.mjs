// Prints the scrypt hash of a password for CHECKY_PASSWORD_HASHES (src/lib/auth.ts).
// The password comes on stdin, so it is in no shell history:  printf %s "$PW" | node scripts/hash-password.mjs
import { randomBytes, scryptSync } from "node:crypto";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const password = Buffer.concat(chunks).toString("utf8");
if (password.length < 12) {
  console.error("Use a password of at least 12 characters.");
  process.exit(1);
}
const N = 32768;
const r = 8;
const p = 1;
const salt = randomBytes(16);
const key = scryptSync(password, salt, 32, { N, r, p, maxmem: 256 * 1024 * 1024 });
console.log(["scrypt", N, r, p, salt.toString("base64url"), key.toString("base64url")].join("$"));
