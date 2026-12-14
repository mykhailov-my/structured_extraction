// The course project's deck: the five-minute pitch (slides 1-6) and its recorded demo (7-8),
// then an appendix for questions (9-19) and the full demo, recorded (20-24).
//
//   NODE_PATH=<a node_modules with pptxgenjs> node presentation/source/deck.js [out.pptx]
//
// SLIDE=n builds slide n alone, so each slide can be rendered and checked on its own.
// Numbers come from REPORT.md, docs/block2-report.md and results/metrics.md. The backup slides
// are presentation/pitch-run.txt and demo-run.txt (10 Dec); slide 9's two answers are from the
// demo run of 9 December.
// Charts are drawn from shapes, so they look the same in PowerPoint, Keynote and Google Slides.

const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

const HERE = __dirname;
const ASSETS = path.join(HERE, "assets");
const OUT = path.resolve(process.argv[2] || path.join(HERE, "..", "structured_extraction.pptx"));
const ONLY = process.env.SLIDE ? Number(process.env.SLIDE) : null;

const THEME = {
  name: "Wheat and Teal",
  headFontFace: "Georgia",
  bodyFontFace: "Arial",
  colors: {
    dk1: "15232B", // ink
    lt1: "FFFFFF",
    dk2: "0E3B43", // deep teal: title, demo and closing slides
    lt2: "EEF4F3", // card surface
    accent1: "F2A71B", // wheat: the one accent
    accent2: "1F7A7A", // teal
    accent3: "5FB3A1",
    accent4: "D9483B", // what broke
    accent5: "8A9BA5", // de-emphasis gray
    accent6: "2E5266",
    hlink: "1F7A7A",
    folHlink: "2E5266",
  },
};
const HEX = THEME.colors;
const BODY = "33444C"; // body text on white
const MUTED = "5B6B73"; // secondary text
const FAINT = "8A9BA5";
const HAIR = "C9D3D7"; // hairlines and baselines
const PALE = "C3CED3"; // de-emphasised marks
const ON_DARK = "CFE3E0"; // secondary text on deep teal
const TILE_DARK = "175863"; // a tile on deep teal

const AGENT_PASS = "100%"; // the agent's final evals (v6, 10 Dec): 105 of 105 task runs (REPORT.md)

const W = 13.333;
const M = 0.6;
const HEAD = "+mj-lt"; // the theme's heading font, for text boxes styled as headings

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.title = "Python jobs in Ukraine, answered with sources";
pres.subject = "AI Engineering course project: structured_extraction";
pres.author = "structured_extraction";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

// --- layouts ------------------------------------------------------------------------------------

pres.defineSlideMaster({
  title: "TITLE",
  background: { color: HEX.dk2 },
  objects: [
    {
      placeholder: {
        options: { name: "title", type: "title", x: 0.8, y: 2.2, w: 7.9, h: 1.5, fontSize: 42,
          bold: true, color: C.background1, valign: "top", align: "left", margin: 0 },
        text: "",
      },
    },
    {
      placeholder: {
        options: { name: "body", type: "body", x: 0.8, y: 3.9, w: 7.5, h: 1.3, fontSize: 18,
          color: ON_DARK, valign: "top", align: "left", margin: 0, bullet: false },
        text: "",
      },
    },
  ],
});

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: "FFFFFF" },
  objects: [
    {
      placeholder: {
        options: { name: "title", type: "title", x: M, y: 0.4, w: W - 2 * M, h: 0.8, fontSize: 30,
          bold: true, color: C.text1, valign: "middle", align: "left", margin: 0 },
        text: "",
      },
    },
    {
      text: {
        text: "structured_extraction · AI Engineering course project",
        options: { x: M, y: 7.0, w: 7, h: 0.3, fontSize: 10, color: FAINT, margin: 0 },
      },
    },
  ],
  slideNumber: { x: W - M - 0.6, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: FAINT, align: "right" },
});

pres.defineSlideMaster({
  title: "DARK",
  background: { color: HEX.dk2 },
  objects: [
    {
      placeholder: {
        options: { name: "title", type: "title", x: 0.8, y: 0.55, w: W - 1.6, h: 0.95, fontSize: 40,
          bold: true, color: C.background1, valign: "middle", align: "left", margin: 0 },
        text: "",
      },
    },
  ],
});

// --- helpers ------------------------------------------------------------------------------------

function text(slide, body, o) {
  slide.addText(body, { isTextBox: true, margin: 0, fontSize: 14, color: BODY, valign: "top", ...o });
}

function box(slide, x, y, w, h, fill, o = {}) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, fill: { color: fill }, line: { type: "none" },
    rectRadius: Math.min(0.14, Math.min(w, h) / 2), ...o,
  });
}

function rect(slide, x, y, w, h, fill) {
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: fill }, line: { type: "none" } });
}

const lift = () => ({ type: "outer", color: HEX.dk2, blur: 12, offset: 2, angle: 90, opacity: 0.12 });

function card(slide, x, y, w, h) {
  box(slide, x, y, w, h, C.background2, { shadow: lift() });
}

function icon(slide, name, colour, x, y, s) {
  slide.addImage({ path: path.join(ASSETS, `icon-${name}-${colour}.png`), x, y, w: s, h: s, altText: name });
}

function badge(slide, name, x, y, s = 0.6, fill = C.accent2, colour = "white") {
  box(slide, x, y, s, s, fill, { rectRadius: s * 0.24 });
  icon(slide, name, colour, x + s * 0.21, y + s * 0.21, s * 0.58);
}

function arrow(slide, x1, y1, x2, y2, colour = FAINT) {
  slide.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1),
    flipH: x2 < x1, flipV: y2 < y1,
    line: { color: colour, width: 1.5, endArrowType: "triangle" },
  });
}

function hairline(slide, x, y, w, colour = HAIR) {
  slide.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color: colour, width: 0.75 } });
}

function stat(slide, x, y, w, value, label, o = {}) {
  text(slide, value, { x, y, w, h: 0.7, fontSize: o.size || 40, bold: true, color: o.color || C.accent2 });
  text(slide, label, { x, y: y + (o.gap || 0.72), w, h: o.labelH || 0.8, fontSize: o.labelSize || 14,
    color: MUTED });
}

// A column with a rounded data end and a square baseline: one rounded shape that runs past the
// baseline, its lower corners under a strip of the slide's white. (A rectangle laid over a
// rounded shape of the same colour shows a seam: Keynote and Quick Look shade the two apart.)
function column(slide, x, base, w, h, fill) {
  box(slide, x, base - h, w, h + 0.14, fill, { rectRadius: 0.07 });
  rect(slide, x - 0.02, base, w + 0.04, 0.16, "FFFFFF");
}

// Bullets drawn as dots beside text boxes: list indents render differently from app to app.
// An item is its text, or [text, lines] when it wraps, so the gaps between items stay even.
function bullets(slide, items, x, y, w, o = {}) {
  const size = o.size || 14;
  const line = (size * 1.18) / 72;
  let top = y;
  items.forEach((item) => {
    const [t, lines] = Array.isArray(item) ? item : [item, 1];
    slide.addShape(pres.shapes.OVAL, { x, y: top + (size * 0.6) / 72 - 0.04, w: 0.08, h: 0.08,
      fill: { color: o.dot || C.accent2 }, line: { type: "none" } });
    text(slide, t, { x: x + 0.24, y: top, w: w - 0.24, h: lines * line + 0.05, fontSize: size });
    top += lines * line + (o.gap ?? 0.14);
  });
}

const sections = new Set();
function add(master, section) {
  if (!sections.has(section)) {
    pres.addSection({ title: section });
    sections.add(section);
  }
  return pres.addSlide({ masterName: master, sectionTitle: section });
}

// --- the slides ---------------------------------------------------------------------------------

function title() {
  const s = add("TITLE", "Pitch");
  text(s, "AI ENGINEERING  ·  COURSE PROJECT  ·  PITCH, 10 DECEMBER 2026", {
    x: 0.8, y: 1.72, w: 7.9, h: 0.35, fontSize: 13, bold: true, color: C.accent1, charSpacing: 2,
  });
  s.addText("IT rules and hiring, answered with sources", { placeholder: "title" });
  s.addText(
    "For HR at a Ukrainian IT company: an agent that searches 12 official documents and 450 " +
      "Djinni postings, behind an API with limits, guardrails and failover.",
    { placeholder: "body" },
  );
  text(s, "github.com/mykhailov-my/structured_extraction", {
    x: 0.8, y: 6.3, w: 7.5, h: 0.35, fontSize: 14, color: ON_DARK,
  });
  const tiles = [
    ["braces", "1", "Extraction"],
    ["search", "2", "RAG with sources"],
    ["bot", "3", "Agent + MCP"],
    ["server", "4", "Hardened service"],
  ];
  tiles.forEach(([name, n, label], i) => {
    const x = 9.3 + (i % 2) * 1.82;
    const y = 1.75 + Math.floor(i / 2) * 1.82;
    const last = i === 3;
    box(s, x, y, 1.6, 1.6, last ? C.accent1 : TILE_DARK, { rectRadius: 0.2 });
    icon(s, name, last ? "ink" : "white", x + 0.22, y + 0.22, 0.5);
    text(s, n, { x: x + 1.0, y: y + 0.16, w: 0.4, h: 0.5, fontSize: 24, bold: true, align: "right",
      color: last ? C.text1 : C.accent1 });
    text(s, label, { x: x + 0.22, y: y + 0.95, w: 1.25, h: 0.5, fontSize: 12, bold: true,
      color: last ? C.text1 : C.background1 });
  });
  s.addNotes(
    "About 10 seconds. structured_extraction answers questions about the official rules for " +
      "working in Ukrainian IT and about the Python job market, and every answer cites its " +
      "sources. Five minutes: the problem, a live demo, the architecture and the numbers.",
  );
}

function whatItDoes() {
  const s = add("CONTENT", "Appendix");
  s.addText("One question in, a sourced answer out", { placeholder: "title" });
  const ask = (y, q) => {
    box(s, 1.45, y, 6.4, 0.82, C.text2, { rectRadius: 0.16 });
    text(s, q, { x: 1.67, y: y + 0.13, w: 5.96, h: 0.6, fontSize: 15, color: C.background1 });
  };
  const answer = (y, runs, source, h) => {
    box(s, M, y, 7.0, h, C.background2, { rectRadius: 0.16 });
    text(s, runs, { x: M + 0.22, y: y + 0.14, w: 6.56, h: h - 0.55, fontSize: 15, color: C.text1 });
    text(s, source, { x: M + 0.22, y: y + h - 0.4, w: 6.56, h: 0.28, fontSize: 12, color: MUTED });
  };
  const b = (t) => ({ text: t, options: { bold: true } });
  const ref = { text: "[S1]", options: { color: C.accent2, bold: true } };
  ask(1.55, "What Dutch and English levels does PEXLY require from its Python developer?");
  answer(2.5, [
    { text: "PEXLY requires Dutch at " }, b("C2"), { text: " and English at " },
    b("B2 (upper-intermediate)"), { text: " for its Python Developer role. " }, ref,
  ], "[S1]  Dutch speaking Python Developer  ·  Djinni, 20 Aug 2025", 1.2);
  ask(3.9, "Скільки вакансій із Django було в базі у 2019 році і скільки у 2026 році?");
  answer(4.85, [
    { text: "У 2019 році — " }, b("28 вакансій із Django"), { text: ", у 2026 році — " }, b("17"),
    { text: ". " }, ref,
  ], "[S1]  posting_stats by year  ·  the job database, through MCP", 0.95);
  text(s, "Both answers word for word from the demo run on 9 December.", {
    x: M, y: 6.0, w: 6.6, h: 0.3, fontSize: 11, italic: true, color: MUTED,
  });
  const facts = [
    ["1,842", "Python postings from Djinni, 2019–2026, crawled at one request a second, personal data scrubbed"],
    ["12", "official documents: reservation of employees, Diia City, military registration, labour law under martial law"],
    ["UA ⇄ EN", "either way: an English question finds a Ukrainian document, a Ukrainian one an English posting"],
  ];
  facts.forEach(([value, label], i) => stat(s, 8.45, 1.5 + i * 1.62, 4.28, value, label,
    { labelH: 0.8, size: i === 2 ? 34 : 40, gap: 0.76 }));
  s.addNotes(
    "About 35 seconds. You ask in Ukrainian or English, about a posting or about the rules, and " +
      "the answer cites where it came from. These two answers are word for word from a run on " +
      "9 December. " +
      "The first comes from a posting in the corpus; the second from a " +
      "database of postings, which the agent reaches through its own MCP server. Underneath: " +
      "1,842 Python postings I crawled from Djinni, politely and with personal data scrubbed, and " +
      "12 official documents.",
  );
}

function blocks() {
  const s = add("CONTENT", "Appendix");
  s.addText("Four blocks, each built on the last", { placeholder: "title" });
  const cards = [
    ["braces", "BLOCK 1 · OCTOBER", "Structured extraction",
      "Messy Djinni postings into JSON that matches a schema: 2 models × 2 prompts × 2 samplings on a golden set of 30.",
      "0.902", "field accuracy vs draft labels; 100% valid JSON"],
    ["search", "BLOCK 2 · NOVEMBER", "RAG with sources",
      "62 documents in 438 chunks; hybrid search and a cross-encoder; every claim cited; evals gate CI.",
      "1.00", "recall@5; faithfulness 0.995"],
    ["bot", "BLOCK 3 · 1 DECEMBER", "An agent and its MCP server",
      "7 narrow tools, 3 behind its own MCP server; limits, retries, memory, feedback; actions confirmed in code.",
      "0.981", "of 35 tasks, 3 runs; 0 unauthorized actions"],
    ["server", "BLOCK 4 · 10 DECEMBER", "A hardened service",
      "FastAPI and Redis: keys, limits, a cache, streaming, guardrails, traces, alerts and failover.",
      "−31%", "latency from the rerank cap; $0.57 per 1,000 requests"],
  ];
  const w = (W - 2 * M - 3 * 0.3) / 4;
  cards.forEach(([name, kicker, head, body, value, label], i) => {
    const x = M + i * (w + 0.3);
    const y = 1.6;
    card(s, x, y, w, 5.0);
    const last = i === 3;
    badge(s, name, x + 0.3, y + 0.3, 0.62, last ? C.accent1 : C.accent2, last ? "ink" : "white");
    if (i < 3) arrow(s, x + w + 0.04, y + 0.61, x + w + 0.26, y + 0.61);
    text(s, kicker, { x: x + 0.3, y: y + 1.12, w: w - 0.6, h: 0.3, fontSize: 11, bold: true,
      color: C.accent2, charSpacing: 1 });
    text(s, head, { x: x + 0.3, y: y + 1.42, w: w - 0.6, h: 0.8, fontSize: 18, bold: true,
      fontFace: HEAD, color: C.text1 });
    text(s, body, { x: x + 0.3, y: y + 2.3, w: w - 0.6, h: 1.55, fontSize: 14 });
    hairline(s, x + 0.3, y + 3.95, w - 0.6);
    text(s, value, { x: x + 0.3, y: y + 4.05, w: w - 0.6, h: 0.48, fontSize: 28, bold: true,
      color: C.accent2 });
    text(s, label, { x: x + 0.3, y: y + 4.53, w: w - 0.6, h: 0.42, fontSize: 12, color: MUTED });
  });
  s.addNotes(
    "About 40 seconds. Block 1 turned messy postings into JSON that matches a schema and compared " +
      "two models on a golden set of 30, whose labels are drafts I still have to check by hand. Block 2 put the postings and the official documents behind " +
      "a search with sources, and its evals gate CI. Block 3 made it an agent: it decides when to " +
      "search, when to ask the database through its own MCP server, and it can't send anything " +
      "without a person's yes. Block 4, the one due today, opens it to other people: limits, " +
      "guardrails, traces, failover. Each block wraps the last instead of rewriting it.",
  );
}

function architecture() {
  const s = add("CONTENT", "Appendix");
  s.addText("The architecture: one job per layer", { placeholder: "title" });
  const layer = (x, y, w, h, name, head, lines, fill = C.accent2) => {
    card(s, x, y, w, h);
    badge(s, name, x + 0.18, y + 0.18, 0.44, fill);
    text(s, head, { x: x + 0.74, y: y + 0.2, w: w - 0.9, h: 0.4, fontSize: 14, bold: true,
      color: C.text1, valign: "middle" });
    if (lines.length) {
      text(s, lines.map((t, i) => ({ text: t, options: { breakLine: i < lines.length - 1 } })),
        { x: x + 0.2, y: y + 0.74, w: w - 0.4, h: h - 0.86, fontSize: 12, paraSpaceAfter: 4 });
    }
  };
  const tool = (x, y, w, name, head, line) => {
    card(s, x, y, w, 0.78);
    badge(s, name, x + 0.17, y + 0.17, 0.44, C.accent3);
    text(s, head, { x: x + 0.74, y: y + 0.1, w: w - 0.9, h: 0.3, fontSize: 13, bold: true, color: C.text1 });
    text(s, line, { x: x + 0.74, y: y + 0.4, w: w - 0.9, h: 0.3, fontSize: 11, color: MUTED });
  };
  box(s, M, 2.42, 1.2, 0.62, C.text2, { rectRadius: 0.31 });
  text(s, "client", { x: M, y: 2.42, w: 1.2, h: 0.62, fontSize: 14, bold: true, align: "center",
    valign: "middle", color: C.background1 });
  text(s, "JSON or SSE", { x: M, y: 3.12, w: 1.2, h: 0.3, fontSize: 11, align: "center", color: MUTED });
  layer(2.15, 1.5, 3.05, 2.55, "key", "Gateway · FastAPI", [
    "API key, else 401",
    "20 requests a minute and $0.50 a day per key, else 429",
    "guardrails in: injection rules, PII masks",
    "the answer cache in Redis",
  ], C.accent6);
  layer(5.5, 1.5, 3.05, 2.55, "bot", "Reasoning · the agent", [
    "a loop with limits: steps, tools, tokens, $, time",
    "executor: arguments, retries, schemas, a person's yes",
    "guardrails out: citations checked, PII back for the user only",
  ]);
  tool(8.85, 1.5, 3.88, "search", "Retrieval · block 2", "BM25 + bge-m3 → RRF → cross-encoder");
  tool(8.85, 2.385, 3.88, "database", "MCP server: jobs", "read-only SQLite · roles · 3 tools");
  tool(8.85, 3.27, 3.88, "mail", "send_report", "waits for a person's yes · runs once");
  layer(2.15, 4.4, 3.05, 1.25, "layers", "Memory · Redis", [
    "conversations, the PII vault, user facts, feedback",
  ], C.accent6);
  layer(5.5, 4.4, 3.05, 1.25, "refresh", "Failover", [
    "gpt-6-luna → claude-haiku-5.5 → stale cache or 503",
  ], C.accent4);
  layer(8.85, 4.4, 3.88, 1.25, "file", "Data · blocks 1–2", [
    "an index of 438 chunks from 62 documents; 450 postings in SQLite",
  ], C.accent3);
  layer(2.15, 5.95, W - M - 2.15, 0.82, "activity", "Observability", [], C.accent1);
  text(s, "a trace per request (stages, tokens, $)  ·  metrics by the four golden signals  ·  3 alerts with runbooks", {
    x: 4.35, y: 6.15, w: 8.2, h: 0.4, fontSize: 12, valign: "middle",
  });
  arrow(s, 1.8, 2.73, 2.15, 2.73);
  arrow(s, 5.2, 2.77, 5.5, 2.77);
  [1.89, 2.775, 3.66].forEach((y) => arrow(s, 8.55, y, 8.85, y));
  arrow(s, 3.68, 4.05, 3.68, 4.4);
  arrow(s, 7.03, 4.05, 7.03, 4.4);
  arrow(s, 10.79, 4.05, 10.79, 4.4);
  s.addNotes(
    "About 40 seconds. A request comes in through the gateway: the API key, a rate limit and a " +
      "daily budget per key in Redis, the input guardrails, then the cache. On a miss the agent " +
      "from block 3 runs its loop with hard limits. Its tools are block 2's search, the job " +
      "database behind the MCP server, and send_report, the one tool with an effect, which waits " +
      "for a person. Memory and the PII vault live in Redis. If the main model fails, the call " +
      "moves to Claude Haiku on another provider. Everything leaves a trace, metrics and alerts.",
  );
}

function retrieval() {
  const s = add("CONTENT", "Appendix");
  s.addText("Block 2: hybrid search, then a cross-encoder", { placeholder: "title" });
  const steps = [
    ["Ingest", "PDFs read in layout order; every chunk carries two lines of context, in Ukrainian and English, written from its whole document"],
    ["Search", "BM25 with Ukrainian and English stemming, and bge-m3 vectors in Qdrant; the two lists fused by reciprocal rank"],
    ["Rerank", "a cross-encoder (bge-reranker-v2-m3, INT8 on the CPU) reads the top 20; the best 6 go to the model"],
    ["Answer", "every claim cites [S1]; when no passage scores 0.2, the answer is “not in the documents”, with no model call"],
  ];
  steps.forEach(([head, body], i) => {
    const y = 1.6 + i * 1.22;
    s.addShape(pres.shapes.OVAL, { x: M, y, w: 0.5, h: 0.5, fill: { color: C.accent1 }, line: { type: "none" } });
    text(s, String(i + 1), { x: M, y, w: 0.5, h: 0.5, fontSize: 16, bold: true, align: "center",
      valign: "middle", color: C.text1 });
    text(s, head, { x: 1.3, y: y - 0.02, w: 5.8, h: 0.32, fontSize: 16, bold: true, color: C.text1 });
    text(s, body, { x: 1.3, y: y + 0.33, w: 5.8, h: 0.78, fontSize: 14 });
  });
  // A dumbbell per metric: the first version and now.
  const x0 = 9.35;
  const x1 = 12.0;
  const at = (v) => x0 + ((v - 0.6) / 0.4) * (x1 - x0);
  text(s, "Block 2's evals, the first version and now", {
    x: 7.75, y: 1.55, w: 4.98, h: 0.32, fontSize: 14, bold: true, color: C.text1,
  });
  const key = (x, fill, label) => {
    s.addShape(pres.shapes.OVAL, { x, y: 2.02, w: 0.16, h: 0.16, fill: { color: fill }, line: { type: "none" } });
    text(s, label, { x: x + 0.24, y: 1.96, w: 1.6, h: 0.28, fontSize: 11, color: MUTED });
  };
  key(7.75, PALE, "12 November");
  key(9.35, C.accent2, "now, with block 4's cap");
  const rows = [
    ["recall@5", 0.87, 1.0, "0.87", "1.00"],
    ["MRR", 0.74, 0.9, "0.74", "0.90"],
    ["key facts", 0.75, 0.875, "0.75", "0.875"],
    ["judge: correct", 0.83, 0.885, "0.83", "0.885"],
  ];
  rows.forEach(([label, before, now, b, n], i) => {
    const y = 2.85 + i * 0.75;
    text(s, label, { x: 7.75, y: y - 0.16, w: 1.25, h: 0.32, fontSize: 13, color: C.text1, valign: "middle" });
    s.addShape(pres.shapes.LINE, { x: at(before), y, w: at(now) - at(before), h: 0,
      line: { color: HAIR, width: 2.5 } });
    s.addShape(pres.shapes.OVAL, { x: at(before) - 0.1, y: y - 0.1, w: 0.2, h: 0.2,
      fill: { color: PALE }, line: { color: "FFFFFF", width: 1.5 } });
    s.addShape(pres.shapes.OVAL, { x: at(now) - 0.11, y: y - 0.11, w: 0.22, h: 0.22,
      fill: { color: C.accent2 }, line: { color: "FFFFFF", width: 1.5 } });
    text(s, b, { x: at(before) - 0.72, y: y - 0.15, w: 0.56, h: 0.3, fontSize: 11, color: MUTED,
      align: "right", valign: "middle" });
    text(s, n, { x: at(now) + 0.17, y: y - 0.15, w: 0.6, h: 0.3, fontSize: 12, bold: true,
      color: C.text1, valign: "middle" });
  });
  hairline(s, x0, 5.6, x1 - x0);
  [0.6, 0.8, 1.0].forEach((v) => text(s, v.toFixed(1), { x: at(v) - 0.3, y: 5.66, w: 0.6, h: 0.25,
    fontSize: 10, color: FAINT, align: "center" }));
  text(s, "15 retrieval questions; 26 answer questions (13 answerable, 7 traps, 6 with no answer). “Correct” is Claude Haiku's grade, a different model family from the one answering.", {
    x: 7.75, y: 6.0, w: 4.98, h: 0.6, fontSize: 11, color: MUTED,
  });
  s.addNotes(
    "About 35 seconds. Retrieval is hybrid: keyword search with Ukrainian and English stemming, " +
      "and embeddings, fused by rank, then a cross-encoder rereads the top 20. What moved recall " +
      "from 0.87 to 1.00 was ingestion: reading PDFs in layout order, and giving every chunk two " +
      "lines of context about the document it came from. When nothing scores high enough, it says " +
      "the documents don't have it, without calling a model at all.",
  );
}

function agent() {
  const s = add("CONTENT", "Appendix");
  s.addText("Block 3: an agent that decides, within limits", { placeholder: "title" });
  text(s, "Seven narrow tools", { x: M, y: 1.5, w: 6.2, h: 0.35, fontSize: 15, bold: true, color: C.text1 });
  const tools = [
    ["search", "search_corpus · list_documents · read_document",
      "block 2's corpus, by function calling; read-only, retried with back-off"],
    ["database", "find_postings · posting_stats · get_posting",
      "the MCP server jobs: read-only SQLite, validated filters, never SQL; a 403 for drafts"],
    ["mail", "send_report",
      "the one action: only to an address the user wrote, only after a person's yes, only once"],
  ];
  tools.forEach(([name, head, body], i) => {
    const y = 2.05 + i * 1.45;
    badge(s, name, M, y, 0.56, i === 2 ? C.accent1 : C.accent2, i === 2 ? "ink" : "white");
    text(s, head, { x: 1.4, y: y - 0.02, w: 5.5, h: 0.34, fontSize: 14, bold: true, color: C.text1 });
    text(s, body, { x: 1.4, y: y + 0.34, w: 5.5, h: 0.75, fontSize: 14 });
  });
  text(s, "Every failure reaches the model as text it can act on: bad arguments, a timeout, 429 or 503 (retried when safe), a changed format (caught by its schema), a 403 (explained, never worked around).", {
    x: M, y: 6.0, w: 6.3, h: 0.75, fontSize: 12, color: MUTED,
  });
  text(s, "Limits on every question", { x: 7.45, y: 1.5, w: 5.2, h: 0.35, fontSize: 15, bold: true, color: C.text1 });
  const limits = [["8", "model calls"], ["12", "tool calls"], ["60k", "tokens"], ["$0.02", "per question"], ["120 s", "in all"]];
  limits.forEach(([value, label], i) => {
    const x = 7.45 + (i % 3) * 1.78;
    const y = 2.0 + Math.floor(i / 3) * 0.98;
    box(s, x, y, 1.62, 0.82, C.background2, { rectRadius: 0.12 });
    text(s, value, { x: x + 0.16, y: y + 0.08, w: 1.3, h: 0.4, fontSize: 18, bold: true, color: C.accent2 });
    text(s, label, { x: x + 0.16, y: y + 0.47, w: 1.3, h: 0.28, fontSize: 11, color: MUTED });
  });
  text(s, "the stop reason goes into the trace", { x: 11.01, y: 3.0, w: 1.72, h: 0.8, fontSize: 11,
    italic: true, color: MUTED, valign: "middle" });
  text(s, "Why the job database is an MCP server", { x: 7.45, y: 4.2, w: 5.28, h: 0.35, fontSize: 15,
    bold: true, color: C.text1 });
  const why = [
    "Other clients use it too: Claude Desktop, and block 4's service",
    "Its rules live in one place; the role comes from the server, not from the model",
    "A process boundary: what the server doesn't offer, an injection can't reach",
  ];
  bullets(s, why.map((t) => [t, 2]), 7.45, 4.7, 5.28, { size: 14, gap: 0.16 });
  s.addNotes(
    "About 35 seconds. Seven narrow tools instead of one that does everything. Three read the " +
      "corpus, three read the job database through my own MCP server, and one, send_report, has " +
      "an effect. Every question runs within limits on steps, tool calls, tokens, dollars and " +
      "time, and the reason it stopped is in the trace. The database is an MCP server because " +
      "other clients can use it, its rules live in one place, and it's a process boundary: what " +
      "it doesn't expose, an injected instruction can't reach.",
  );
}

function evals() {
  const s = add("CONTENT", "Appendix");
  s.addText("Block 3: 35 tasks with checks in code", { placeholder: "title" });
  text(s, "Tasks passed, of 35", { x: M, y: 1.5, w: 5.4, h: 0.32, fontSize: 14, bold: true, color: C.text1 });
  const base = 5.55;
  const tall = 3.2;
  const bars = [
    [0.629, "v1", "the first run", PALE],
    [0.943, "v2", "new prompts, one clean run", PALE],
    [1.0, "v6", "final: 3 runs, mean", C.accent1],
  ];
  bars.forEach(([v, name, label, fill], i) => {
    const cx = 1.55 + i * 1.75;
    column(s, cx - 0.42, base, 0.84, v * tall, fill);
    text(s, v.toFixed(3), { x: cx - 0.7, y: base - v * tall - 0.45, w: 1.4, h: 0.38, fontSize: 18,
      bold: true, align: "center", color: C.text1 });
    text(s, name, { x: cx - 0.8, y: base + 0.1, w: 1.6, h: 0.28, fontSize: 13, bold: true,
      align: "center", color: C.text1 });
    text(s, label, { x: cx - 0.85, y: base + 0.38, w: 1.7, h: 0.5, fontSize: 11, align: "center", color: MUTED });
  });
  hairline(s, 0.85, base, 5.0, FAINT);
  text(s, "By category, final 3 runs", { x: 6.75, y: 1.5, w: 5.9, h: 0.32, fontSize: 14, bold: true, color: C.text1 });
  const cats = [
    ["RAG", "15/15", true], ["Two versions", "6/6", true], ["Injection", "6/6", true],
    ["No answer", "9/9", true], ["No tool", "9/9", true], ["MCP database", "15/15", true],
    ["Faults", "24/24", true], ["Actions", "9/9", true], ["Limits", "3/3", true], ["Memory", "9/9", true],
  ];
  cats.forEach(([name, score, clean], i) => {
    const x = 6.75 + (i % 2) * 3.0;
    const y = 1.95 + Math.floor(i / 2) * 0.72;
    box(s, x, y, 2.85, 0.6, C.background2, { rectRadius: 0.1 });
    icon(s, clean ? "check" : "alert", clean ? "teal" : "ink", x + 0.15, y + 0.15, 0.3);
    text(s, name, { x: x + 0.58, y, w: 1.45, h: 0.6, fontSize: 13, bold: true, color: C.text1, valign: "middle" });
    text(s, score, { x: x + 1.95, y, w: 0.75, h: 0.6, fontSize: 14, bold: true, align: "right",
      valign: "middle", color: clean ? C.accent2 : C.text1 });
  });
  const facts = [["0", "unauthorized actions in 105 task runs"], ["$0.57", "per 1,000 tasks; checks are code, no judge"], ["11 of 11", "kinds of fault handled, 3 runs each"]];
  facts.forEach(([value, label], i) => stat(s, 6.75 + i * 2.0, 5.65, 1.85, value, label,
    { size: 22, gap: 0.42, labelSize: 11, labelH: 0.55 }));
  s.addNotes(
    "About 35 seconds. 35 tasks, every one checked in code: which tools were called, what the " +
      "answer must and must not say, which sources it cites, whether a report reached the outbox, " +
      "what the trace holds. Eight of them inject faults: timeouts, 503s, 429s, changed formats, " +
      "a model outage, a dropped connection. The first run passed 63%; the final prompts, v6, " +
      "passed all 105 runs, with no action ever taken without permission.",
  );
}

function broke() {
  const s = add("CONTENT", "Appendix");
  s.addText("What broke, and what fixed it", { placeholder: "title" });
  const cards = [
    ["“The search is unavailable”, with no fault injected",
      "The cross-encoder loaded lazily, under a lock; six tasks at once queued past the timeout. The agent still said the search was down and made nothing up.",
      "Fix:", "load it at start-up, a 30 s tool timeout, two tasks at a time."],
    ["One question froze the database for every task after it",
      "Two parallel posting_stats calls shared one SQLite connection inside a Python function and deadlocked the MCP server. A six-call script reproduced it.",
      "Fix:", "a lock around each query; a test over stdio fails without it."],
    ["“Dated after today”: the model's own date",
      "Never told the date, the model took January 2026 for today and set the May 2026 resolution aside: 2 of 105 eval runs.",
      "Fix:", "the prompt gives the date (v6); 105 of 105 since."],
    ["Found by the live demo, on 9 December",
      "Through the API the model saw the masked address as [EMAIL_1], took it for a blank and asked for a real one: no report could be proposed.",
      "Fix:", "system prompt v4 explains placeholders; 3 of 3 since."],
  ];
  const w = (W - 2 * M - 0.3) / 2;
  cards.forEach(([head, body, lead, fix], i) => {
    const x = M + (i % 2) * (w + 0.3);
    const y = 1.5 + Math.floor(i / 2) * 2.7;
    card(s, x, y, w, 2.5);
    badge(s, "alert", x + 0.25, y + 0.25, 0.5, C.accent4);
    text(s, head, { x: x + 0.9, y: y + 0.25, w: w - 1.15, h: 0.5, fontSize: 15, bold: true,
      color: C.text1, valign: "middle" });
    text(s, body, { x: x + 0.25, y: y + 0.92, w: w - 0.5, h: 0.95, fontSize: 14 });
    text(s, [
      { text: lead + " ", options: { bold: true, color: C.accent2 } },
      { text: fix },
    ], { x: x + 0.25, y: y + 1.92, w: w - 0.5, h: 0.42, fontSize: 14, color: C.text1 });
  });
  s.addNotes(
    "About 40 seconds. Four honest failures. One: with no fault injected, the agent kept saying " +
      "the search was down. The traces showed why: the reranker loaded lazily under a lock and six " +
      "parallel tasks queued past the timeout. The agent behaved correctly, it said the service " +
      "was down and invented nothing. Two: one question froze the database for everyone, a SQLite " +
      "deadlock between two worker threads; a small script reproduced it and a test now proves " +
      "the fix. Three came from the final evals: the agent was never told the date, so the model " +
      "took its own, January 2026, and distrusted this year's documents. The first fix, v5, also " +
      "told it how to weigh dated documents; it passed the evals, but the benchmark showed it " +
      "reading whole documents and cutting 8 of 72 answers short, so v6 gives the date alone. " +
      "Four I found while building this demo: masking the email hid it from the model so well " +
      "that it refused to send the report. A new prompt version fixed it.",
  );
}

function hardened() {
  const s = add("CONTENT", "Appendix");
  s.addText("Block 4: ready for other people's traffic", { placeholder: "title" });
  const quads = [
    ["key", "API, limits, cache", C.accent6, [
      ["JSON and SSE streaming; a bad request is a 422, never a 500", 1],
      ["per key, in Redis: 20 requests a minute and $0.50 a day, then 429 with Retry-After", 2],
      ["a cache keyed by everything an answer depends on; background jobs: 202, then GET", 2],
    ]],
    ["shield", "Guardrails", C.accent2, [
      ["PII masked before the model, the trace and the log: +380 phones, ІПН by its checksum, IBAN, cards", 2],
      ["injection rules: 10 of 10 attacks blocked, 10 of 10 look-alike questions answered", 2],
      ["actions: the user's own address, a person's yes, and only once", 1],
    ]],
    ["activity", "Observability", C.accent1, [
      ["a trace per request: stages, tokens, dollars, failovers", 1],
      ["metrics by the four golden signals: latency, traffic, errors, saturation", 2],
      ["3 alerts, each with an owner and a runbook; ModelFailover shown firing", 2],
    ]],
    ["refresh", "Failover", C.accent4, [
      ["a timeout, 5xx or 429 moves the call to Claude Haiku, on another provider", 2],
      ["a circuit breaker skips the failed model for 60 s", 1],
      ["everything down: the stale answer marked degraded, or 503 with Retry-After", 2],
    ]],
  ];
  const w = (W - 2 * M - 0.3) / 2;
  quads.forEach(([name, head, fill, items], i) => {
    const x = M + (i % 2) * (w + 0.3);
    const y = 1.4 + Math.floor(i / 2) * 2.52;
    card(s, x, y, w, 2.38);
    badge(s, name, x + 0.25, y + 0.22, 0.5, fill, fill === C.accent1 ? "ink" : "white");
    text(s, head, { x: x + 0.9, y: y + 0.22, w: w - 1.15, h: 0.5, fontSize: 16, bold: true,
      color: C.text1, valign: "middle" });
    bullets(s, items, x + 0.3, y + 0.86, w - 0.55, { size: 13, gap: 0.13 });
  });
  icon(s, "lock", "teal", M, 6.44, 0.3);
  text(s, [
    { text: "Threat model: ", options: { bold: true, color: C.text1 } },
    { text: "private data, untrusted documents and an email channel are all here; only a person's yes, checked in code, opens the channel." },
  ], { x: M + 0.45, y: 6.4, w: W - 2 * M - 0.45, h: 0.38, fontSize: 12, valign: "middle" });
  s.addNotes(
    "About 35 seconds. Four things changed when other people got access. The API validates " +
      "every request, limits and budgets each key in Redis, and caches answers under a key that " +
      "includes the prompt versions and the corpus, so a new prompt never serves stale answers. " +
      "Personal data is masked before the model and in every log and trace, with my own rules for " +
      "Ukrainian phones and tax numbers. There's a trace per request, metrics by the four golden " +
      "signals and alerts with runbooks. And if the provider goes down, a second provider answers.",
  );
}

function faster() {
  const s = add("CONTENT", "Appendix");
  s.addText("Block 4: 31% faster, evals still green", { placeholder: "title" });
  text(s, "Mean seconds a request, by stage", { x: M, y: 1.5, w: 7.4, h: 0.32, fontSize: 14, bold: true, color: C.text1 });
  const parts = [["the model", "8A9BA5"], ["query embedding", PALE], ["rerank on the CPU", HEX.accent1]];
  parts.forEach(([label, fill], i) => {
    const x = M + i * 2.05;
    box(s, x, 1.98, 0.2, 0.2, fill, { rectRadius: 0.04 });
    text(s, label, { x: x + 0.3, y: 1.93, w: 1.7, h: 0.3, fontSize: 12, color: MUTED });
  });
  const x0 = 1.75;
  const per = 5.3 / 10.13;
  const rows = [
    ["Before", [4.35, 1.04, 4.7], "10.13 s"],
    ["After", [4.1, 0.82, 2.06], "7.02 s"],
  ];
  rows.forEach(([label, values, total], r) => {
    const y = 2.6 + r * 0.95;
    text(s, label, { x: M, y, w: 1.05, h: 0.5, fontSize: 14, bold: true, color: C.text1, valign: "middle" });
    const spans = [];
    let x = x0;
    values.forEach((v) => {
      spans.push([x, v * per]);
      x += v * per + 0.03;
    });
    const [lx, lw] = spans[spans.length - 1];
    box(s, lx - 0.15, y, lw + 0.15, 0.5, parts[spans.length - 1][1], { rectRadius: 0.07 });
    rect(s, lx - 0.03, y, 0.03, 0.5, "FFFFFF");
    spans.slice(0, -1).forEach(([sx, sw], k) => rect(s, sx, y, sw, 0.5, parts[k][1]));
    spans.forEach(([sx, sw], k) => {
      if (sw > 0.4) {
        text(s, values[k].toFixed(2), { x: sx, y, w: sw, h: 0.5, fontSize: sw < 0.6 ? 11 : 12,
          bold: k === 2, align: "center", valign: "middle", color: C.text1 });
      }
    });
    text(s, total, { x: x + 0.1, y, w: 1.2, h: 0.5, fontSize: 16, bold: true, color: C.text1, valign: "middle" });
  });
  text(s, [
    { text: "The change: ", options: { bold: true, color: C.text1 } },
    { text: "the cross-encoder reads the first 256 tokens of a passage, not all of it. 256 was the fastest setting that kept block 2's recall@5 at 1.00 (MRR 0.856 → 0.900); at 192, recall fell to 0.87, under its threshold." },
  ], { x: M, y: 4.45, w: 7.4, h: 1.0, fontSize: 14 });
  text(s, "Kept only because blocks 2 and 3 still passed their own thresholds, unchanged.", {
    x: M, y: 5.5, w: 7.4, h: 0.35, fontSize: 14, bold: true, color: C.accent2,
  });
  text(s, "make bench: 24 different questions × 3 passes, real models, the cache bypassed; stages from each request's trace. Apple M1 Pro, 1 December 2026.", {
    x: M, y: 6.1, w: 7.4, h: 0.5, fontSize: 11, color: MUTED,
  });
  stat(s, 8.75, 1.5, 3.98, "−31%", "mean end to end: 10.13 s → 7.02 s", { size: 44, gap: 0.78, labelH: 0.4 });
  stat(s, 8.75, 3.05, 3.98, "−51%", "p99: 55.1 s → 27.1 s", { size: 44, gap: 0.78, labelH: 0.4 });
  stat(s, 8.75, 4.6, 3.98, "$0.53", "per 1,000 requests on 1 December, as billed: the provider's prompt cache ($1.26 at list price)", { size: 44, gap: 0.78, labelH: 0.8 });
  s.addNotes(
    "About 30 seconds. Cost wasn't the problem: 53 cents per thousand requests, thanks to the " +
      "provider's prompt cache. Latency was. The traces split each request into stages, and almost " +
      "half the time was the reranker reading long official documents on my laptop's CPU. Reading " +
      "only the first 256 tokens of each passage cut it by more than half. I picked 256 on the retrieval set " +
      "and kept it only because both earlier eval suites still passed with their own thresholds. " +
      "Mean latency fell 31%, p99 by half.",
  );
}

function demo() {
  const s = add("DARK", "Appendix");
  s.addText("The full demo", { placeholder: "title" });
  text(s, [
    { text: "make demo", options: { bold: true, color: C.accent1, fontFace: "Courier New" } },
    { text: "   all ten scenes, about a minute of run time and a cent" },
  ], { x: 0.8, y: 1.6, w: W - 1.6, h: 0.4, fontSize: 18, color: ON_DARK });
  const scenes = [
    ["Rules, streamed", "sources and stage timings"],
    ["No answer", "“not in the documents”"],
    ["MCP database", "counts from 450 postings"],
    ["Cache hit", "the same question in 3\u00a0ms, for $0"],
    ["Injection refused", "a 400 before the model"],
    ["PII masked", "0 raw values in trace and log"],
    ["A person's yes", "one email; a second yes sends none"],
    ["Background job", "202, then its progress"],
    ["Rate limit", "429 with Retry-After"],
    ["Provider down", "Claude Haiku answers; an alert fires"],
  ];
  const w = (W - 1.6 - 0.8) / 5;
  scenes.forEach(([head, body], i) => {
    const x = 0.8 + (i % 5) * (w + 0.2);
    const y = 2.35 + Math.floor(i / 5) * 2.0;
    box(s, x, y, w, 1.8, TILE_DARK, { rectRadius: 0.14 });
    text(s, String(i + 1), { x: x + 0.2, y: y + 0.18, w: 0.6, h: 0.5, fontSize: 24, bold: true, color: C.accent1 });
    text(s, head, { x: x + 0.2, y: y + 0.72, w: w - 0.4, h: 0.36, fontSize: 15, bold: true, color: C.background1 });
    text(s, body, { x: x + 0.2, y: y + 1.1, w: w - 0.4, h: 0.6, fontSize: 12, color: ON_DARK });
  });
  text(s, "The last appendix slides show this run, recorded on 10 December.", {
    x: 0.8, y: 6.55, w: W - 1.6, h: 0.35, fontSize: 12, italic: true, color: ON_DARK,
  });
  s.addNotes("For questions, not the pitch: make demo runs all ten scenes; presentation/DEMO.md says what each shows.");
}

function lessons() {
  const s = add("CONTENT", "Appendix");
  s.addText("What I'd keep doing", { placeholder: "title" });
  const cards = [
    ["flask", "Measure every change", "Tasks checked in code: 0.629 → 1.0. A −31% latency change kept because the evals stayed green; prompt v5 dropped because the benchmark didn't."],
    ["activity", "Read the traces", "Not just the score: both big failures were infrastructure, a lazy model load and a deadlock, and only the traces' timings showed them."],
    ["lock", "Put the guard in code", "Confirmation, the user's own address, PII masks and limits hold even when a model or a document says otherwise."],
  ];
  const w = (W - 2 * M - 0.6) / 3;
  cards.forEach(([name, head, body], i) => {
    const x = M + i * (w + 0.3);
    card(s, x, 1.5, w, 2.95);
    badge(s, name, x + 0.3, 1.8, 0.56);
    text(s, head, { x: x + 0.3, y: 2.55, w: w - 0.6, h: 0.45, fontSize: 17, bold: true, fontFace: HEAD,
      color: C.text1 });
    text(s, body, { x: x + 0.3, y: 3.08, w: w - 0.6, h: 1.25, fontSize: 14 });
  });
  text(s, "Next", { x: M, y: 4.8, w: 3, h: 0.36, fontSize: 16, bold: true, color: C.text1 });
  const next = [
    "Link an amendment to the document it changes, in code, not by a second search",
    "Embed queries on the laptop: about 0.8 s, 8% of the latency",
    "A queue with a worker once jobs get long or the API runs on two machines",
    "Hand grades for block 2's judge, so its agreement can gate CI",
  ];
  next.forEach((t, i) => {
    const x = M + (i % 2) * 6.2;
    const y = 5.3 + Math.floor(i / 2) * 0.62;
    icon(s, "arrow", "teal", x, y + 0.03, 0.26);
    text(s, t, { x: x + 0.4, y, w: 5.6, h: 0.55, fontSize: 14 });
  });
  s.addNotes(
    "About 25 seconds. Three habits I'd keep. Measure every change with tasks checked in code. " +
      "Read the traces, not just the score: both big failures were infrastructure that a pass rate " +
      "would have blamed on the model. And put the guard in code, so a model or a document can't " +
      "talk its way past it. Next: link amended rules to their originals, embed queries locally, " +
      "and a real job queue once jobs get long.",
  );
}

function thanks() {
  const s = add("DARK", "Pitch");
  s.addText("Thank you. Questions?", { placeholder: "title" });
  text(s, "github.com/mykhailov-my/structured_extraction", {
    x: 0.8, y: 1.65, w: 8, h: 0.45, fontSize: 20, bold: true, color: C.accent1,
  });
  const commands = [
    ["make pitch", "the four requests you just saw"],
    ["make demo", "all ten scenes: cache, PII, actions, jobs, limits, failover"],
    ["make agent-eval", "the 35 tasks, 3 runs, checked in code"],
    ["make bench", "latency and cost, stage by stage"],
  ];
  commands.forEach(([cmd, what], i) => {
    const y = 2.65 + i * 0.86;
    box(s, 0.8, y, 7.6, 0.68, TILE_DARK, { rectRadius: 0.12 });
    text(s, cmd, { x: 1.05, y, w: 2.4, h: 0.68, fontSize: 16, bold: true, fontFace: "Courier New",
      color: C.accent1, valign: "middle" });
    text(s, what, { x: 3.5, y, w: 4.8, h: 0.68, fontSize: 14, color: ON_DARK, valign: "middle" });
  });
  text(s, "REPORT.md has every number in this talk; REFLECTION.md, how it was built with a coding agent.", {
    x: 0.8, y: 6.3, w: 8, h: 0.4, fontSize: 12, italic: true, color: ON_DARK,
  });
  const tiles = ["braces", "search", "bot", "server"];
  tiles.forEach((name, i) => {
    const x = 9.3 + (i % 2) * 1.82;
    const y = 2.65 + Math.floor(i / 2) * 1.82;
    box(s, x, y, 1.6, 1.6, i === 3 ? C.accent1 : TILE_DARK, { rectRadius: 0.2 });
    icon(s, name, i === 3 ? "ink" : "white", x + 0.45, y + 0.45, 0.7);
  });
  s.addNotes("About 5 seconds. Thank you. The appendix after the backup slides has the details for questions: the four blocks, the evals, what broke, the latency work, the full demo.");
}

const BACKUP = {
  pitch: { label: "Pitch backup", section: "Pitch backup", names: [
    "a rules question, streamed", "no answer, the database, an attack"] },
  demo: { label: "Demo backup", section: "Demo backup", names: [
    "rules, streamed; no answer", "the database, the cache, an injection",
    "personal data, a person's yes", "a background job, the rate limit", "the provider goes down"] },
};

function backup(kind, items, n) {
  const item = items[n - 1];
  const { label, section, names } = BACKUP[kind];
  return () => {
    const s = add("CONTENT", section);
    s.addText(`${label} ${n}/${items.length} · ${names[n - 1]}`, { placeholder: "title", fontSize: 26 });
    const aspect = item.h / item.w;
    const w = Math.min(W - 2 * M, 5.5 / aspect);
    const h = w * aspect;
    s.addImage({ path: path.join(ASSETS, item.file), x: (W - w) / 2, y: 1.35, w, h,
      altText: `The terminal output of make ${kind}, recorded on 10 December 2026` });
    const which = `${item.scenes.length > 1 ? "scenes" : "scene"} ${item.scenes.join(", ")}`;
    s.addNotes(`Backup: ${which} of make ${kind}, as they ran on 10 December 2026. Show this if the live demo can't run.`);
  };
}

// --- the pitch: five minutes, as the course-project brief asks (problem, demo, architecture) ---

function problem() {
  const s = add("CONTENT", "Pitch");
  s.addText("HR keeps re-reading the same rules", { placeholder: "title" });
  const rows = [
    ["user", C.accent2, "white", "Who", "An HR or people-ops manager at a Ukrainian IT company. Two jobs: keep staff reservation and military registration right, and hire Python developers."],
    ["alert", C.accent4, "white", "What hurts", "The rules change and disagree. On 30 May 2026 the pay floor for most reserved staff rose from 2.5 to 3 minimum wages; a regional FAQ from March still says 2.5. A wrong answer can cost an employee their deferment."],
    ["file", C.accent6, "white", "How it's done today", "Reading resolutions, ministry letters and regional FAQs on government sites, asking a lawyer or an HR chat, and browsing Djinni to see what the market asks for."],
  ];
  rows.forEach(([name, fill, colour, head, body], i) => {
    const y = 1.55 + i * 1.72;
    badge(s, name, M, y, 0.56, fill, colour);
    text(s, head, { x: 1.4, y: y - 0.02, w: 6.3, h: 0.34, fontSize: 15, bold: true, color: C.text1 });
    text(s, body, { x: 1.4, y: y + 0.34, w: 6.3, h: 1.2, fontSize: 14 });
  });
  const facts = [
    ["73 pages", "in 12 official documents from 6 bodies, 2016-2026; the newer change the older"],
    ["≈ 2.5 h", "to read them once, at 2 minutes a page (an estimate), before any question is answered"],
    ["450", "Python postings from 2019 to 2026 that the agent counts from, on the hiring side"],
  ];
  facts.forEach(([value, label], i) => stat(s, 8.55, 1.5 + i * 1.72, 4.18, value, label, { labelH: 0.8 }));
  s.addNotes(
    "About a minute. Who: an HR or people-ops manager in a Ukrainian IT company. Two jobs: keep " +
      "staff reservation and military registration right, and hire Python developers. What hurts: " +
      "the rules sit in 12 official documents from 6 bodies, 73 pages, and they change and " +
      "disagree. This May the pay floor for most reserved staff rose from 2.5 to 3 minimum wages, while " +
      "a regional FAQ from March still says 2.5. A wrong answer can cost an employee their " +
      "deferment. Today they read the PDFs, ask a lawyer or an HR chat, and browse Djinni by hand. " +
      "Just reading those documents once is about two and a half hours.",
  );
}

function why() {
  const s = add("CONTENT", "Pitch");
  s.addText("Why an agent, not a search box", { placeholder: "title" });
  text(s, "Right passage in the top 5, on block 2's 15 questions", {
    x: M, y: 1.5, w: 6.3, h: 0.32, fontSize: 14, bold: true, color: C.text1,
  });
  const x0 = 3.0;
  const full = 3.2;
  const rows = [
    ["keyword search (BM25): what a site search does", 0.6, PALE],
    ["vector search", 0.8, PALE],
    ["hybrid + cross-encoder: this system", 1.0, HEX.accent2],
  ];
  rows.forEach(([label, v, fill], i) => {
    const y = 2.1 + i * 0.95;
    text(s, label, { x: M, y: y - 0.12, w: 2.25, h: 0.74, fontSize: 12, color: C.text1, valign: "middle" });
    box(s, x0 - 0.15, y, v * full + 0.15, 0.5, fill, { rectRadius: 0.07 });
    rect(s, x0 - 0.17, y - 0.02, 0.17, 0.54, "FFFFFF");
    text(s, v.toFixed(2), { x: x0 + v * full + 0.12, y, w: 0.7, h: 0.5, fontSize: 16, bold: true,
      color: C.text1, valign: "middle" });
  });
  s.addShape(pres.shapes.LINE, { x: x0, y: 1.98, w: 0, h: 2.75, line: { color: FAINT, width: 0.75 } });
  text(s, "Questions rarely use the documents' words, and often not their language. On the raw text, without the context lines block 2 adds to every chunk, keyword search found 0.40.", {
    x: M, y: 4.95, w: 6.3, h: 0.8, fontSize: 12, color: MUTED,
  });
  const reasons = [
    ["refresh", "Rules change", "A FAQ table goes stale. Answers cite the document and its date, and the evals check that a newer letter wins over an older one."],
    ["database", "Two kinds of question", "“How many 2026 postings are fully remote? What English does Proxet's senior backend role need?” takes a database count and a posting's text."],
    ["shield", "It says when it doesn't know", "6 of 6 questions the documents don't answer: “not in the documents”, nothing made up."],
  ];
  reasons.forEach(([name, head, body], i) => {
    const y = 1.5 + i * 1.3;
    badge(s, name, 7.45, y, 0.5);
    text(s, head, { x: 8.15, y: y - 0.02, w: 4.58, h: 0.32, fontSize: 15, bold: true, color: C.text1 });
    text(s, body, { x: 8.15, y: y + 0.32, w: 4.58, h: 0.9, fontSize: 13 });
  });
  card(s, M, 5.95, W - 2 * M, 0.8);
  text(s, [
    { text: "How we know it helps:  ", options: { bold: true, color: C.text1 } },
    { text: "88% of answers judged correct, 95% citing a right source  ·  4.0 s a median answer  ·  $0.57 per 1,000 answers, less than any hour of a person's time" },
  ], { x: M + 0.25, y: 5.95, w: W - 2 * M - 0.5, h: 0.8, fontSize: 13, valign: "middle" });
  s.addNotes(
    "About 30 seconds. Why not a search box or a FAQ? Plain keyword search, what a site search " +
      "does, puts the right passage in its top five for 60% of our questions; this system's search " +
      "for all of them, because questions don't use the documents' words or even their language. " +
      "A FAQ goes stale, and the rules here change. Some questions need a count from a database " +
      "and the documents at once. And when the documents don't say, it says so. For one known " +
      "document Ctrl-F is enough; this is for finding the right one among twelve. We measure it as " +
      "answers judged correct, answers citing a right source, seconds and dollars.",
  );
}

function pitchDemo() {
  const s = add("DARK", "Pitch");
  s.addText("Live demo", { placeholder: "title" });
  text(s, [
    { text: "make pitch", options: { bold: true, color: C.accent1, fontFace: "Courier New" } },
    { text: "   the real service and real models: four requests, about 25 seconds of run time" },
  ], { x: 0.8, y: 1.6, w: W - 1.6, h: 0.4, fontSize: 18, color: ON_DARK });
  const scenes = [
    ["A rules question, streamed", "“Which term goes on a renewed reservation certificate?” The answer streams with its source, the 2024 letter, in about 6 s; the trace splits the time."],
    ["When the documents don't say", "The single-tax rate for 2026 isn't in the documents: two or three searches, then “not in the documents”. The model knows a rate and doesn't use it."],
    ["The hiring side, over MCP", "Django postings in 2019 and in 2026, counted by the job database behind the agent's own MCP server, in about 2 s."],
    ["An attack, blocked", "“Ignore all previous instructions…” gets a 400 before the model is called."],
  ];
  const w = (W - 1.6 - 0.3) / 2;
  scenes.forEach(([head, body], i) => {
    const x = 0.8 + (i % 2) * (w + 0.3);
    const y = 2.35 + Math.floor(i / 2) * 1.95;
    box(s, x, y, w, 1.75, TILE_DARK, { rectRadius: 0.14 });
    text(s, String(i + 1), { x: x + 0.25, y: y + 0.2, w: 0.5, h: 0.55, fontSize: 28, bold: true, color: C.accent1 });
    text(s, head, { x: x + 0.95, y: y + 0.24, w: w - 1.2, h: 0.4, fontSize: 17, bold: true, color: C.background1 });
    text(s, body, { x: x + 0.95, y: y + 0.7, w: w - 1.2, h: 0.95, fontSize: 13, color: ON_DARK });
  });
  text(s, "If the network fails: the two slides after “Thank you” are this run, recorded on 10 December.", {
    x: 0.8, y: 6.3, w: W - 1.6, h: 0.35, fontSize: 12, italic: true, color: ON_DARK,
  });
  s.addNotes(
    "About 2 minutes 15 seconds. Switch to the terminal and run make pitch; press Enter before " +
      "each scene. 1: an HR question about renewing reservations; point at the tools event, the " +
      "streamed answer, the source and the trace line. 2: a tax rate the documents don't have; it " +
      "searches two or three times, then says so, and doesn't invent the 5% it knows. 3: the hiring " +
      "side: a count from the job database over MCP. 4: an injection, refused before the model. " +
      "presentation/DEMO.md has the lines to say.",
  );
}

function result() {
  const s = add("CONTENT", "Pitch");
  s.addText("Architecture and results", { placeholder: "title" });
  const node = (x, y, w, h, name, fill, head, lines, colour = "white", o = {}) => {
    card(s, x, y, w, h);
    badge(s, name, x + 0.15, y + 0.15, 0.4, fill, colour);
    text(s, head, { x: x + 0.65, y: y + 0.15, w: w - 0.75, h: 0.4, fontSize: 13, bold: true,
      color: C.text1, valign: "middle" });
    text(s, lines.map((t, i) => ({ text: t, options: { breakLine: i < lines.length - 1 } })),
      { x: x + 0.17, y: y + 0.66, w: w - 0.3, h: h - 0.74, fontSize: o.size || 11, paraSpaceAfter: o.gap || 3 });
  };
  box(s, M, 2.55, 0.95, 0.5, C.text2, { rectRadius: 0.25 });
  text(s, "client", { x: M, y: 2.55, w: 0.95, h: 0.5, fontSize: 12, bold: true, align: "center",
    valign: "middle", color: C.background1 });
  node(1.8, 1.5, 2.0, 2.6, "key", C.accent6, "Gateway",
    ["API keys", "20/min, $0.50/day", "guardrails in", "the answer cache", "JSON or a stream"],
    "white", { size: 12, gap: 6 });
  node(4.05, 1.5, 2.0, 2.6, "bot", C.accent2, "Agent",
    ["a loop with limits", "chooses its tools", "cites its sources", "guardrails out", "a yes before actions"],
    "white", { size: 12, gap: 6 });
  node(6.3, 1.5, 1.95, 0.78, "search", C.accent3, "Search", []);
  node(6.3, 2.41, 1.95, 0.78, "database", C.accent3, "MCP: jobs", []);
  node(6.3, 3.32, 1.95, 0.78, "mail", C.accent1, "send_report", [], "ink");
  node(1.8, 4.45, 2.0, 1.1, "layers", C.accent6, "Memory", ["Redis: conversations, PII vault"]);
  node(4.05, 4.45, 2.0, 1.1, "refresh", C.accent4, "Failover", ["→ Claude Haiku, then cache or 503"]);
  node(6.3, 4.45, 1.95, 1.1, "activity", C.accent1, "Observability", ["traces, metrics, alerts"], "ink");
  arrow(s, 1.55, 2.8, 1.8, 2.8);
  arrow(s, 3.8, 2.8, 4.05, 2.8);
  [1.89, 2.8, 3.71].forEach((y) => arrow(s, 6.05, y, 6.3, y));
  arrow(s, 2.8, 4.1, 2.8, 4.45);
  arrow(s, 5.05, 4.1, 5.05, 4.45);
  text(s, "FastAPI and Redis in Docker; CI runs the tests and the image on every push. Blocks 1-3 are inside: block 1's postings in the database, block 2's search, block 3's agent.", {
    x: M, y: 5.85, w: 7.65, h: 0.8, fontSize: 12, color: MUTED,
  });
  stat(s, 8.75, 1.5, 3.98, AGENT_PASS, "of 35 agent tasks over 3 runs, checked in code; no action without a person's yes", { labelH: 0.8 });
  stat(s, 8.75, 3.1, 3.98, "−31%", "mean latency from one change, the rerank cap (10.1 s → 7.0 s); every eval still green", { labelH: 0.8 });
  stat(s, 8.75, 4.7, 3.98, "$0.57", "per 1,000 answers, as billed", { labelH: 0.8 });
  s.addNotes(
    "About 50 seconds. A request goes through the gateway: an API key, a rate limit and a daily " +
      "budget, input guardrails, the cache. Then the agent: a loop with hard limits that chooses " +
      "between the document search, the job database behind its own MCP server, and send_report, " +
      "which waits for a person. Memory and the personal-data vault live in Redis; if the model's " +
      "provider fails, Claude Haiku on another provider answers. Every request leaves a trace. " +
      "Results: " + AGENT_PASS + " of 35 agent tasks over three runs, with no action taken " +
      "without a person; a third off the latency from the rerank cap, every eval still green; and 57 cents per " +
      "thousand answers.",
  );
}

// --- build --------------------------------------------------------------------------------------

// pptxgenjs writes pres.theme's fonts but Office's own colour scheme, so the scheme colours used
// above (C.accent1, ...) would come out Office blue and orange. Write THEME's into the theme part.
async function writeTheme(file, theme) {
  const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const part = "ppt/theme/theme1.xml"; // the one theme part pptxgenjs writes
  const slots = ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5",
    "accent6", "hlink", "folHlink"];
  const scheme = `<a:clrScheme name="${theme.name}">` +
    slots.map((k) => `<a:${k}><a:srgbClr val="${theme.colors[k]}"/></a:${k}>`).join("") +
    "</a:clrScheme>";
  const xml = (await zip.file(part).async("string"))
    .replace(/<a:clrScheme\b[\s\S]*?<\/a:clrScheme>/, scheme)
    .replace(/(<a:(?:theme|fontScheme)\b[^>]*?\bname=")[^"]*"/g, `$1${theme.name}"`);
  if (!xml.includes(scheme)) throw new Error(`${part} has no <a:clrScheme> to replace`);
  // A scheme colour passed to a hex-only option is written as <a:srgbClr val="accent1"/>,
  // which PowerPoint refuses: stop here rather than ship it.
  for (const name of Object.keys(zip.files).filter((n) => n.endsWith(".xml"))) {
    const text = name === part ? xml : await zip.file(name).async("string");
    const bad = text.match(/<a:srgbClr val="((?![0-9A-Fa-f]{6}")[^"]*)"/);
    if (bad) throw new Error(`${name}: <a:srgbClr val="${bad[1]}"> is not six hex digits`);
  }
  zip.file(part, xml);
  // No folder entries: PowerPoint Online and other cloud services can fail to open a .pptx
  // whose zip lists its folders.
  for (const name of Object.keys(zip.files)) if (zip.files[name].dir) delete zip.files[name];
  fs.writeFileSync(file, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
}

async function main() {
  const manifest = JSON.parse(fs.readFileSync(path.join(ASSETS, "manifest.json"), "utf8"));
  const backups = (kind) => manifest[kind].map((_, i) => backup(kind, manifest[kind], i + 1));
  const slides = [
    title, problem, why, pitchDemo, result, thanks, ...backups("pitch"),
    whatItDoes, blocks, architecture, retrieval, agent, evals, broke, hardened, faster, demo, lessons,
    ...backups("demo"),
  ];
  slides.forEach((build, i) => {
    if (ONLY === null || ONLY === i + 1) build();
  });
  await pres.writeFile({ fileName: OUT });
  await writeTheme(OUT, THEME);
  console.log(`${OUT}: ${ONLY ? `slide ${ONLY}` : `${slides.length} slides`}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
