import fs from "node:fs";
import path from "node:path";

import tense from "./src_data/simple_tense.mjs";
import sva from "./src_data/simple_sva.mjs";
import articles from "./src_data/simple_articles.mjs";
import plurals from "./src_data/simple_plurals.mjs";
import preps from "./src_data/simple_prepositions.mjs";
import complexA from "./src_data/complex_a.mjs";
import complexB from "./src_data/complex_b.mjs";
import complexC from "./src_data/complex_c.mjs";
import paraA from "./src_data/paragraphs_a.mjs";
import paraB from "./src_data/paragraphs_b.mjs";
import preserveA from "./src_data/preserve_a.mjs";
import preserveB from "./src_data/preserve_b.mjs";
import preserveRevert from "./src_data/preserve_revert.mjs";
import preservePreponed from "./src_data/preserve_preponed.mjs";
import discussFix from "./src_data/discuss_fix.mjs";
import evalSet from "./src_data/eval.mjs";

const simple = [
  ...tense.map((p) => [...p, "tense"]),
  ...sva.map((p) => [...p, "sva"]),
  ...articles.map((p) => [...p, "articles"]),
  ...plurals.map((p) => [...p, "plurals"]),
  ...preps.map((p) => [...p, "prepositions"])
];
const complex = [...complexA, ...complexB, ...complexC].map((p) => [...p, "complex"]);
const paragraphs = [...paraA, ...paraB].map((p) => [...p, "paragraph"]);
const discuss = discussFix.map((p) => [...p, "discuss"]);
const preserve = [
  ...preserveA,
  ...preserveB,
  ...preserveRevert,
  ...preservePreponed
].map((s) => [s, s, "preserve"]);

const training = [...simple, ...complex, ...paragraphs, ...discuss, ...preserve];

const norm = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();

const fail = [];
const counts = {
  tense: tense.length,
  sva: sva.length,
  articles: articles.length,
  plurals: plurals.length,
  prepositions: preps.length,
  complex: complex.length,
  paragraph: paragraphs.length,
  discuss: discuss.length,
  preserve: preserve.length,
  total: training.length
};

if (tense.length !== 50) fail.push(`tense ${tense.length}/50`);
if (sva.length !== 40) fail.push(`sva ${sva.length}/40`);
if (articles.length !== 40) fail.push(`articles ${articles.length}/40`);
if (plurals.length !== 35) fail.push(`plurals ${plurals.length}/35`);
if (preps.length !== 35) fail.push(`prepositions ${preps.length}/35`);
if (complex.length !== 150) fail.push(`complex ${complex.length}/150`);
if (paragraphs.length !== 50) fail.push(`paragraphs ${paragraphs.length}/50`);
if (discuss.length !== 8) fail.push(`discuss ${discuss.length}/8`);
if (preserve.length !== 192) fail.push(`preserve ${preserve.length}/192`);
if (training.length !== 600) fail.push(`total ${training.length}/600`);

// preserve must be identical
for (const [input, output] of preserve) {
  if (input !== output) fail.push(`preserve changed: ${input}`);
}

// duplicate detection across the whole training set
const seen = new Map();
const dupes = [];
for (const [input, output, cat] of training) {
  const key = norm(input);
  if (seen.has(key)) dupes.push(`${cat} duplicates ${seen.get(key)}: ${input}`);
  else seen.set(key, cat);
  if (!input.trim() || !output.trim()) fail.push(`empty pair in ${cat}`);
  if (input === output && cat !== "preserve") fail.push(`unchanged non-preserve pair in ${cat}: ${input}`);
}
if (dupes.length) fail.push(...dupes);

// eval checks
const evalNorm = new Set();
for (const [input, output, kind] of evalSet) {
  if (evalNorm.has(norm(input))) fail.push(`duplicate eval case: ${input}`);
  evalNorm.add(norm(input));
  if (seen.has(norm(input))) fail.push(`eval case leaked into training: ${input}`);
  if (kind === "keep" && input !== output) fail.push(`keep case changed: ${input}`);
  if (kind === "fix" && input === output) fail.push(`fix case unchanged: ${input}`);
}
if (evalSet.length !== 20) fail.push(`eval ${evalSet.length}/20`);

const line = (input, output) =>
  `{"input": ${JSON.stringify(input)}, "output": ${JSON.stringify(output)}}`;

const writeJsonl = (file, rows) => {
  const body = rows.map(([i, o]) => line(i, o)).join("\n") + "\n";
  fs.writeFileSync(file, body, "utf8");
  return Buffer.byteLength(body, "utf8");
};

const outDir = process.cwd();
const trainBytes = writeJsonl(path.join(outDir, "gram_dataset.jsonl"), training);
const evalBytes = writeJsonl(path.join(outDir, "gram_eval_hard.jsonl"), evalSet);

console.log("category counts:", counts);
console.log("eval cases:", evalSet.length, "| keep:", evalSet.filter((e) => e[2] === "keep").length);
console.log("bytes:", { trainBytes, evalBytes });
if (fail.length) {
  console.error("FAILED CHECKS:");
  for (const f of fail) console.error(" -", f);
  process.exitCode = 1;
} else {
  console.log("all checks passed");
}
