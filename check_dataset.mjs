import fs from "node:fs";

const train = fs.readFileSync("gram_dataset.jsonl", "utf8").split("\n").filter(Boolean).map(JSON.parse);
const evalRows = fs.readFileSync("gram_eval_hard.jsonl", "utf8").split("\n").filter(Boolean).map(JSON.parse);
const norm = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();

const outputSeen = new Map();
for (const r of train) {
  const k = norm(r.output);
  outputSeen.set(k, (outputSeen.get(k) || 0) + 1);
}
console.log("duplicate outputs:", [...outputSeen].filter(([, n]) => n > 1));

const trainAll = new Set(train.flatMap((r) => [norm(r.input), norm(r.output)]));
const evalAll = new Set(evalRows.flatMap((r) => [norm(r.input), norm(r.output)]));
console.log("eval->train overlap:", [...evalAll].filter((s) => trainAll.has(s)));

const sentenceCount = (s) => (s.match(/[.!?](\s|$)/g) || []).length;
const paras = train.slice(200 + 150, 200 + 150 + 50);
const badParas = paras.filter((r) => {
  const n = sentenceCount(r.input);
  return n < 3 || n > 5;
});
console.log("paragraphs outside 3-5 sentences:", badParas.length);

const words = (s) => s.toLowerCase().replace(/[^a-z0-9' ]/g, " ").split(/\s+/).filter(Boolean);
const lcs = (a, b) => {
  const dp = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = 1; i <= a.length; i++)
    for (let j = 1; j <= b.length; j++)
      dp[i][j] = a[i - 1] === b[j - 1] ? dp[i - 1][j - 1] + 1 : Math.max(dp[i - 1][j], dp[i][j - 1]);
  return dp[a.length][b.length];
};
const diffs = train.slice(0, 200).map((r) => {
  const a = words(r.input), b = words(r.output);
  return { edits: Math.max(a.length, b.length) - lcs(a, b), r };
});
const hist = {};
for (const d of diffs) hist[d.edits] = (hist[d.edits] || 0) + 1;
console.log("simple edit-distance histogram:", hist);
console.log("simple with >=4 edits:");
for (const d of diffs.filter((x) => x.edits >= 4)) console.log(" ", d.edits, d.r.input, "=>", d.r.output);

const lengths = train.map((r) => words(r.input).length);
console.log("word length min/max/avg:", Math.min(...lengths), Math.max(...lengths), (lengths.reduce((a, b) => a + b, 0) / lengths.length).toFixed(1));
