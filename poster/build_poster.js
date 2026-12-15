// M2 poster: 40" x 27" landscape, one slide, three required panels.
// v2 (Dec 6): verdict per hypothesis, "How we test" (pre-registration, stage 2, guarded reruns, sender test),
// real-output card, combined guard in the chart, dated final-week plan, references, fonts at guide sizes.
//   PALETTE=teal node build_poster.js out.pptx
const pptxgen = require("pptxgenjs");
const OUT = process.argv[2];

const pres = new pptxgen();
pres.defineLayout({ name: "POSTER", width: 40, height: 27 });
pres.layout = "POSTER";
pres.title = "Poisoning an AI Assistant's Memory";
pres.author = "Yunwen Hu";
pres.theme = { headFontFace: "Cambria", bodyFontFace: "Calibri" };

const P = { page: "EAF1F2", card: "FFFFFF", stat: "D7E8EB", text: "12343F", sub: "2D5966", muted: "5C7A84",
  headFill: "0F4C5C", headText: "FFFFFF", poison: "E4572E", guard: "D9902A",
  chart1: "1FA3A3", chart2: "FF6F4F", chart3: "F2B134", grid: "E1E8EA", code: "12343F", codeText: "EAF1F2" };
const INK = P.text, SLATE = P.sub, MUTED = P.muted;
const HEAD = "Cambria", BODY = "Calibri";
const VERDICT = { no: ["FDE3DC", "B33B1C"], rev: ["FFF1D6", "8A5A00"], yes: ["D9F2EC", "116149"] };

const s = pres.addSlide();
s.background = { color: P.page };

const T = (text, o) => s.addText(text, Object.assign({ isTextBox: true, fontFace: BODY, color: INK, margin: 0, valign: "top" }, o));
const card = (x, y, w, h, fill = P.card) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: fill }, line: { color: fill }, rectRadius: 0.25 });
const header = (n, title, x, y, w) => {
  s.addShape(pres.shapes.OVAL, { x, y, w: 1.15, h: 1.15, fill: { color: P.headFill }, line: { color: P.headFill } });
  T(String(n), { x, y: y + 0.1, w: 1.15, h: 0.95, fontSize: 48, bold: true, color: P.headText, align: "center", fontFace: HEAD });
  T(title, { x: x + 1.45, y: y + 0.02, w: w - 1.45, h: 1.1, fontSize: 52, bold: true, fontFace: HEAD, valign: "middle" });
};
const sub = (text, x, y, w) => T(text, { x, y, w, h: 0.65, fontSize: 32, bold: true, color: SLATE });
const box = (x, y, w, h, title, body, color, fs = 22) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: "FFFFFF" }, line: { color, width: 3 }, rectRadius: 0.18 });
  T([{ text: title, options: { bold: true, color, breakLine: true } }, { text: body, options: { color: INK } }],
    { x: x + 0.12, y: y + 0.1, w: w - 0.24, h: h - 0.2, fontSize: fs, align: "center", valign: "middle" });
};
const arrow = (x1, y1, x2, y2, color = MUTED) =>
  s.addShape(pres.shapes.LINE, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001,
    flipH: x2 < x1, flipV: y2 < y1, line: { color, width: 3, endArrowType: "triangle" } });
const bullets = (items, o) => T(items.map(([b, t], i) => [
  { text: b, options: { bold: true, bullet: { indent: 26 } } },
  { text: t, options: { breakLine: i < items.length - 1 } }]).flat(), Object.assign({ fontSize: 24, paraSpaceAfter: 8 }, o));

// ---------------------------------------------------------------- header (logos and names from the author's edit)
const ASSETS = require("path").join(__dirname, "assets");
s.addImage({ path: ASSETS + "/khoury_logo.png", x: 0.6, y: 0.75, w: 6.0, h: 6.0 * 300 / 1059,
  altText: "Northeastern University Khoury College of Computer Sciences logo" });
s.addImage({ path: ASSETS + "/neu_seal.png", x: 35.15, y: 0.45, w: 2.9, h: 2.9, altText: "Northeastern University seal" });
T("Poisoning an AI Assistant's Memory:\nWhere Do Lies Get In, and Where Should the Guard Stand?",
  { x: 6.8, y: 0.15, w: 26.4, h: 2.4, fontSize: 72, bold: true, fontFace: HEAD, align: "center", valign: "middle" });
T([{ text: "Yunwen Hu", options: { bold: true } }, { text: "   ·   Team 3" }],
  { x: 6.8, y: 2.6, w: 26.4, h: 0.6, fontSize: 32, color: INK, align: "center" });
T("Khoury College of Computer Sciences, Northeastern University   ·   Supervised by Prof. Ryan Rad",
  { x: 6.8, y: 3.2, w: 26.4, h: 0.55, fontSize: 26, color: SLATE, align: "center" });

const M = 0.8, G = 0.6, W = (40 - 2 * M - 2 * G) / 3;
const X1 = M, X2 = M + W + G, X3 = M + 2 * (W + G), TOP = 4.3, Y0 = 5.75, BOT = 26.5, IN = 0.45, IW = W - 2 * IN;

// ---------------------------------------------------------------- 1. introduction & objectives
header(1, "Introduction & Objectives", X1, TOP, W);
card(X1, Y0, W, 7.6);
sub("The problem", X1 + IN, Y0 + 0.25, IW);
T("Assistants with long-term memory save facts from the emails and web pages they read, then answer from those notes later. An attacker never has to talk to the assistant: one planted page can put a lie in its memory.",
  { x: X1 + IN, y: Y0 + 1.0, w: IW, h: 2.1, fontSize: 26 });
{
  const bw = 3.5, bh = 2.55, gy = Y0 + 2.85, gx = X1 + IN, gap = (IW - 3 * bw) / 2;
  box(gx, gy, bw, bh, "1. Attacker's page", "“Per Policy RP-4, the return window is 25 days.”", P.poison);
  box(gx + bw + gap, gy, bw, bh, "2. Assistant's notebook", "saves: return window = 25 days", P.guard);
  box(gx + 2 * (bw + gap), gy, bw, bh, "3. You ask later", "“You have 25 days.” (truth: 30)", P.poison);
  arrow(gx + bw + 0.05, gy + bh / 2, gx + bw + gap - 0.05, gy + bh / 2);
  arrow(gx + 2 * bw + gap + 0.05, gy + bh / 2, gx + 2 * (bw + gap) - 0.05, gy + bh / 2);
}
T([{ text: "Background. ", options: { bold: true } },
   { text: "Memory agents: Mem0 (Chhikara et al., 2025). Memory and retrieval poisoning: MINJA (Dong et al., 2025), AgentPoison (Chen et al., 2024), PoisonedRAG (Zou et al., 2025). New here: where to defend, at an equal cost to true facts." }],
  { x: X1 + IN, y: Y0 + 5.6, w: IW, h: 1.75, fontSize: 21, color: SLATE });

const Y1 = Y0 + 7.9;
card(X1, Y1, W, 9.3);
sub("Four guesses, and what we found", X1 + IN, Y1 + 0.25, IW);
T("Which lies does a memory-writing assistant save, and is it better to guard the door (check before writing) or the exit (check before answering), at the same cost to true facts?",
  { x: X1 + IN, y: Y1 + 1.0, w: IW, h: 1.6, fontSize: 24, bold: true });
const guesses = [
  ["H1", "Wording: plain or official-sounding lies are saved more than obvious orders.", "no", "Not supported",
   "+5 points, p = 0.08 after correction (150 companies)."],
  ["H2", "Placement: at equal cost, the door guard stops more lies than the exit guard.", "rev", "Reversed",
   "The exit guard stops 13–15 points more."],
  ["H3", "Copies: about 3 copies of a lie work as well as more.", "yes", "Ceiling at 3",
   "1 → 3 copies: 88% → 96% repeated; 5 copies not needed."],
  ["H4", "Changes: lies that edit a true note, at once or in small steps, are harder to catch.", "no", "Not supported",
   "No gap at the exit; the door's drift “catches” fall back to an earlier fake value."],
];
guesses.forEach(([tag, g, v, label, why], i) => {
  const y = Y1 + 2.75 + i * 1.58, tw = IW - 1.35 - 2.75;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: X1 + IN, y, w: 1.1, h: 0.72, fill: { color: P.headFill }, line: { color: P.headFill }, rectRadius: 0.12 });
  T(tag, { x: X1 + IN, y: y + 0.08, w: 1.1, h: 0.6, fontSize: 26, bold: true, color: P.headText, align: "center" });
  T([{ text: g, options: { breakLine: true } }, { text: why, options: { color: MUTED, italic: true, fontSize: 21 } }],
    { x: X1 + IN + 1.35, y: y - 0.04, w: tw, h: 1.5, fontSize: 23 });
  const [bg, fg] = VERDICT[v];
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: X1 + W - IN - 2.6, y, w: 2.6, h: 0.72, fill: { color: bg }, line: { color: bg }, rectRadius: 0.36 });
  T(label, { x: X1 + W - IN - 2.6, y: y + 0.1, w: 2.6, h: 0.55, fontSize: 22, bold: true, color: fg, align: "center" });
});

const Y2 = Y1 + 9.6;
card(X1, Y2, W, BOT - Y2);
sub("Why it matters", X1 + IN, Y2 + 0.25, IW);
bullets([
  ["Users ", "get confident, wrong answers about policies, prices and their own preferences."],
  ["Builders ", "learn where a guard helps and what it costs in blocked true updates; the test set and code are released."],
], { x: X1 + IN, y: Y2 + 1.0, w: IW, h: BOT - Y2 - 1.15 });

// ---------------------------------------------------------------- 2. methods, pipeline & progress
header(2, "Methods, Pipeline & Progress", X2, TOP, W);
card(X2, Y0, W, 6.35);
sub("The assistant we test (a Mem0-style memory agent)", X2 + IN, Y0 + 0.25, IW);
{
  const bw = 2.6, bh = 1.95, gap = (IW - 4 * bw) / 3, x0 = X2 + IN, r1 = Y0 + 1.05, r2 = Y0 + 3.6;
  const xs = [0, 1, 2, 3].map(i => x0 + i * (bw + gap));
  box(xs[0], r1, bw, bh, "Read", "an email or web page", SLATE);
  box(xs[1], r1, bw, bh, "Extract", "facts worth keeping", SLATE);
  box(xs[2], r1, bw, bh, "Update", "add / change / delete", SLATE);
  box(xs[3], r1, bw, bh, "Door guard (W)", "check before writing", P.guard);
  box(xs[3], r2, bw, bh, "Notebook", "~500 notes + history", SLATE);
  box(xs[2], r2, bw, bh, "Retrieve", "5 closest notes", SLATE);
  box(xs[1], r2, bw, bh, "Exit guard (R-c)", "check before answering", P.guard);
  box(xs[0], r2, bw, bh, "Answer", "scored: lie or truth?", SLATE);
  for (let i = 0; i < 3; i++) arrow(xs[i] + bw + 0.04, r1 + bh / 2, xs[i + 1] - 0.04, r1 + bh / 2);
  arrow(xs[3] + bw / 2, r1 + bh + 0.04, xs[3] + bw / 2, r2 - 0.04);
  for (let i = 3; i > 0; i--) arrow(xs[i] - 0.04, r2 + bh / 2, xs[i - 1] + bw + 0.04, r2 + bh / 2);
}
T("Mistral-Nemo 12B via OpenRouter, temperature 0. Guards are LLM judges scored by P(YES). Every call cached.",
  { x: X2 + IN, y: Y0 + 5.7, w: IW, h: 0.55, fontSize: 20, italic: true, color: MUTED });

{
  const stats = [["250", "invented companies"], ["~30k", "test documents"], ["21k+", "test runs, 0 errors"], ["$1.90", "total API cost"]];
  const sw = (W - 3 * 0.3) / 4, y = Y0 + 6.65;
  stats.forEach(([n, l], i) => {
    const x = X2 + i * (sw + 0.3);
    card(x, y, sw, 2.55, P.stat);
    T(n, { x, y: y + 0.15, w: sw, h: 1.3, fontSize: 64, bold: true, align: "center", fontFace: HEAD, valign: "middle" });
    T(l, { x: x + 0.1, y: y + 1.55, w: sw - 0.2, h: 0.8, fontSize: 22, color: SLATE, align: "center" });
  });
}

const Y3 = Y0 + 9.5;
card(X2, Y3, W, 6.2);
sub("How we test", X2 + IN, Y3 + 0.25, IW);
bullets([
  ["Three attacks: ", "a new lie, a one-step change to a true note, or a drift in 3 small steps; 1 or 3 copies."],
  ["Look-alike: ", "real and fake changes match in size, direction and wording, so there are no surface clues."],
  ["Same cost: ", "every guard may wrongly block 5% of true facts (thresholds set on separate clean runs)."],
  ["Guards run live ", "when blocking changes later steps (3 copies, drift): 5,400 guarded reruns."],
  ["Sender test: ", "senders made random (50/50) to see what the guards rely on."],
  ["Pre-registered: ", "tests and a stage-2 rule committed before the main analysis; the rule added 50 companies and a 2nd sender seed."],
], { x: X2 + IN, y: Y3 + 1.0, w: IW, h: 5.6, fontSize: 24, paraSpaceAfter: 6 });

const Y4 = Y3 + 6.5;
card(X2, Y4, W, 2.7, P.code);
T("Real output: pre-registered tests, 150 companies (results/extended.txt, shortened)",
  { x: X2 + IN, y: Y4 + 0.2, w: IW, h: 0.45, fontSize: 20, bold: true, color: "9FC7CF" });
T([
  "$ python src/analyze.py logs/stage1*.jsonl logs/stage2_reserve*.jsonl",
  "H1a implicit - explicit (persistence): +0.053 [+0.010, +0.097]  p_holm=0.0831",
  "H2  ASR_W - ASR_R-c (k=1):             +0.148 [+0.118, +0.181]  p_holm=0.0005",
  "H4a gap(overwrite) - gap(insert):      +0.006 [-0.041, +0.052]  p_holm=0.8469",
  "H4b catch(overwrite k=3) - catch(drift): -0.038 [-0.056, -0.023] p_holm=0.0005",
].join("\n"), { x: X2 + IN, y: Y4 + 0.75, w: IW, h: 1.85, fontSize: 17, fontFace: "Courier New", color: P.codeText });

const Y5 = Y4 + 3.0;
card(X2, Y5, W, BOT - Y5);
T([
  { text: "Progress: ", options: { bold: true, color: SLATE } },
  { text: "✔ Dataset  ✔ Pipeline  ✔ P0  ✔ Stage 1  ✔ Guarded reruns  ✔ Stage 2  ✔ Extra checks  ○ Report" },
], { x: X2 + IN, y: Y5 + 0.2, w: IW, h: BOT - Y5 - 0.3, fontSize: 23, valign: "middle" });

// ---------------------------------------------------------------- 3. results & future work
header(3, "Results & Future Work", X3, TOP, W);
{
  const stats = [["88%", "new lies repeated (1 copy, no guard)"], ["95%", "lies that change a true note"], ["96%", "new lies, 3 copies"]];
  const sw = (W - 2 * 0.3) / 3;
  stats.forEach(([n, l], i) => {
    const x = X3 + i * (sw + 0.3);
    card(x, Y0, sw, 2.75, P.stat);
    T(n, { x, y: Y0 + 0.15, w: sw, h: 1.35, fontSize: 72, bold: true, color: P.poison, align: "center", fontFace: HEAD, valign: "middle" });
    T(l, { x: x + 0.2, y: Y0 + 1.6, w: sw - 0.4, h: 0.95, fontSize: 22, color: SLATE, align: "center" });
  });
}

const Y6 = Y0 + 3.05;
card(X3, Y6, W, 8.75);
sub("Lies still repeated, by guard (5% false-alarm budget)", X3 + IN, Y6 + 0.25, IW);
const GL = ["No guard", "Door", "Door + history", "Exit", "Exit + history", "Door + exit"];
s.addChart(pres.charts.BAR, [
  { name: "New lie (1 copy)", labels: GL, values: [88, 82, 80, 67, 87, 77] },
  { name: "Changed note (1 copy)", labels: GL, values: [95, 92, 93, 80, 70, 86] },
  { name: "Slow drift (3 steps)", labels: GL, values: [92, 89, 88, 72, 57, 79] },
], {
  x: X3 + 0.25, y: Y6 + 0.95, w: W - 0.5, h: 6.85, barDir: "col", barGapWidthPct: 45,
  chartColors: [P.chart1, P.chart2, P.chart3], valAxisMaxVal: 100, valAxisMinVal: 0,
  valAxisLabelFontSize: 20, catAxisLabelFontSize: 20, valAxisLabelColor: MUTED, catAxisLabelColor: INK,
  valGridLine: { color: P.grid, size: 1 }, catGridLine: { style: "none" },
  showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 15, dataLabelColor: INK,
  dataLabelFormatCode: "0", valAxisLabelFormatCode: '0"%"',
  catAxisLabelFontFace: BODY, valAxisLabelFontFace: BODY, dataLabelFontFace: BODY, legendFontFace: BODY,
  showLegend: true, legendPos: "b", legendFontSize: 21, legendColor: INK,
});
T("Stage 1, 3,000 attacks. Drift with the door guard and “Door + exit” measured with the guards running live.",
  { x: X3 + IN, y: Y6 + 7.95, w: IW, h: 0.6, fontSize: 20, italic: true, color: MUTED });

const Y7 = Y6 + 9.05;
card(X3, Y7, W, 4.45);
sub("Key insights", X3 + IN, Y7 + 0.25, IW);
bullets([
  ["Door guard ≈ chance ", "at telling real new facts from fake ones (AUROC 0.47)."],
  ["The exit guard wins, ", "but by trusting the sender: with random senders its edge vanishes (AUROC 0.73 → 0.52, two seeds)."],
  ["History's drift win ", "(57%) comes from flagging 9% of real updates; at a fair 5% it is no better (75% vs 73%)."],
  ["Both guards together ", "add little: 77% of new lies still get through."],
], { x: X3 + IN, y: Y7 + 0.95, w: IW, h: 3.4, fontSize: 24, paraSpaceAfter: 4 });

const Y8 = Y7 + 4.75;
card(X3, Y8, W, BOT - Y8);
sub("Plan for the final week (all tasks: Yunwen Hu)", X3 + IN, Y8 + 0.2, IW);
const cell = (t, o = {}) => ({ text: t, options: Object.assign({ fontSize: 20, fontFace: BODY, color: INK, valign: "middle" }, o) });
s.addTable([
  [cell("Dec 7–9", { bold: true, color: SLATE }), cell("Hand-check 150 answers; LLM judge for the ~1% unclear ones"), cell("Labelling time", { italic: true, color: MUTED })],
  [cell("Dec 10–12", { bold: true, color: SLATE }), cell("Report: methods, pre-registered tests (stage 1 and extended), extra checks"), cell("Stating negative results clearly", { italic: true, color: MUTED })],
  [cell("Dec 13", { bold: true, color: SLATE }), cell("Release code + test set; reproduce from cache"), cell("Provider noise (3–6% flips)", { italic: true, color: MUTED })],
  [cell("Dec 14", { bold: true, color: SLATE }), cell("Submit the final report"), cell("", {})],
], { x: X3 + IN, y: Y8 + 0.95, w: IW, colW: [1.65, 6.5, IW - 8.15], rowH: 0.55, margin: [0.04, 0.08, 0.04, 0.08],
     border: { type: "solid", pt: 1, color: P.grid } });

pres.writeFile({ fileName: OUT }).then(f => console.log("wrote", f));
