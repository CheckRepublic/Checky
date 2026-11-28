// runAsk resolves on the answer line and lets the command finish its export (docs/adr/0299).
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import { setTimeout } from "node:timers/promises";

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { runAsk } = await import("../src/lib/ask.ts");

let directory, command;
const answer = { id: "n_answer", kind: "answer", level: 4, summary: "Answer", subject: [], valid_from: "2026-11-28T09:30:00Z", payload: { blocks: [] } };
const question = { ...answer, id: "n_question", kind: "question", level: 0, summary: "Question", payload: { text: "q" } };

// A stand-in for "checky ask": prints its line, then works on as long as the question says, then writes a file.
const SCRIPT = `
const [, , outDir, , text] = process.argv;
const fs = require("node:fs");
const line = JSON.parse(process.env.ASK_LINE);
if (/exit 3/.test(text)) { console.error("planned failure"); process.exit(3); }
if (/no key/.test(text)) { console.log(JSON.stringify({ ...line, answer: null, error: "No model is available." })); process.exit(1); }
process.stdout.write(JSON.stringify(line) + "\\n");
setTimeout(() => { fs.writeFileSync(outDir + "/exported", "yes"); process.exit(/export fails/.test(text) ? 2 : 0); }, 2500);
`;

before(async () => {
  directory = await mkdtemp(path.join(tmpdir(), "checky-ask-run-"));
  const script = path.join(directory, "ask.cjs");
  await writeFile(script, SCRIPT);
  command = [process.execPath, script, directory];
  process.env.CHECKY_ASK_CMD = JSON.stringify(command);
  process.env.ASK_LINE = JSON.stringify({ question, answer, notes: [], relations: [], error: null, usage: { input_tokens: 1, output_tokens: 2, cost_usd: 0.5 } });
});

after(async () => {
  delete process.env.CHECKY_ASK_CMD;
  if (directory) await rm(directory, { recursive: true, force: true });
});

test("the answer arrives before the command has written its export, and the command is not stopped", async () => {
  await rm(path.join(directory, "exported"), { force: true });
  const started = performance.now();
  const result = await runAsk("sample", "What matters?", "cto");
  assert.ok(performance.now() - started < 2000, "runAsk waited for the end of the command");
  assert.equal(result.error, null);
  assert.equal(result.answer?.id, "n_answer");
  assert.equal(result.question?.id, "n_question");
  assert.deepEqual(result.usage, { input_tokens: 1, output_tokens: 2, cost_usd: 0.5 });
  assert.equal(existsSync(path.join(directory, "exported")), false);
  for (let waited = 0; !existsSync(path.join(directory, "exported")) && waited < 5000; waited += 50) await setTimeout(50);
  assert.equal(existsSync(path.join(directory, "exported")), true, "the command was stopped before its export");
});

test("a failed export after the answer keeps the answer", async () => {
  await rm(path.join(directory, "exported"), { force: true });
  const result = await runAsk("sample", "export fails", "cto");
  assert.equal(result.error, null);
  assert.equal(result.answer?.id, "n_answer");
  for (let waited = 0; !existsSync(path.join(directory, "exported")) && waited < 5000; waited += 50) await setTimeout(50);
  await setTimeout(100); // the exit is logged, nothing throws
});

test("errors keep the meaning of the exit code", async () => {
  const noKey = await runAsk("sample", "no key", "cto");
  assert.equal(noKey.error, "No model is available.");
  assert.equal(noKey.answer, null);
  assert.equal(noKey.question?.id, "n_question");

  const failed = await runAsk("sample", "exit 3", "cto");
  assert.equal(failed.answer, null);
  assert.match(failed.error ?? "", /failed with exit code 3\. planned failure/);

  process.env.CHECKY_ASK_CMD = JSON.stringify([path.join(directory, "no-such-program")]);
  try {
    const missing = await runAsk("sample", "What matters?", "cto");
    assert.match(missing.error ?? "", /was not found/);
  } finally {
    process.env.CHECKY_ASK_CMD = JSON.stringify(command);
  }
});
