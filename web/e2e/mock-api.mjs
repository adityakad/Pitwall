// A stand-in for the PitWall API, for the end-to-end tests: same routes and response shapes,
// canned data, no Gemini, no index. Run: node e2e/mock-api.mjs [port]

import { createServer } from "node:http";

const PORT = Number(process.argv[2] ?? process.env.MOCK_API_PORT ?? 8787);
const SPORTING = "2026 F1 Regulations - Section B [Sporting]";
const PDF = "https://www.fia.com/system/files/documents/sporting.pdf";

const RACE_QUOTE =
  "For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of the formation lap and shall remain open for ten (10) minutes.";
const FUTURE_QUOTE = "i. Each driver may complete a minimum of one (1) reconnaissance lap.";

const SOFT_ROW = "| Soft Specification | 8 | 6 |";
const TYRE_COLUMNS = ["", "Standard Format Competition", "Alternative Format Competition"];

const summary = (id, article_id, title, page, applies_from = null, lead = "", applies_until = null) => ({
  id,
  document: id.split(":")[0],
  article_id,
  title,
  page,
  applies_from,
  applies_until,
  lead,
});

const S = {
  b521: summary("sporting:B5.2.1", "B5.2.1", "Reconnaissance Lap(s)", 35, null, "The Pit Lane exit will be opened for reconnaissance laps …"),
  b522: summary("sporting:B5.2.2", "B5.2.2", "Reconnaissance Lap(s)", 35, null, "Prior to the scheduled start of the formation lap for each TTCS …", 2026),
  b523: summary("sporting:B5.2.3", "B5.2.3", "Reconnaissance Lap(s)", 36, null, "Any driver who does not complete a reconnaissance lap …"),
  b522f: summary("sporting:B5.2.2@2027", "B5.2.2", "Reconnaissance Lap(s)", 96, 2027, "Prior to the scheduled start …", 2027),
  b624: summary("sporting:B6.2.4", "B6.2.4", "Tyre Allocation", 52, null, "Each driver will be allocated …"),
  c2: summary("technical:C2.3.3", "C2.3.3", "Wheelbase", 12, null, "The distance between the planes XF = 0 and XR = 0 …"),
};

// Positions in a text are counted without whitespace, as the API does.
const solid = (text) => text.replace(/\s/g, "").length;
const edit = (text, added, removed = "") => ({
  at: solid(text.slice(0, text.indexOf(added))),
  added: solid(added),
  removed,
});

const FUTURE_TEXT = `B5.2.2 Prior to the scheduled start of the formation lap the exit opens fifty (50)
minutes early:\n${FUTURE_QUOTE}`;
const CURRENT_TEXT = `B5.2.2 Prior to the scheduled start of the formation lap for each TTCS the Pit Lane exit will be
opened and all F1 Cars will be permitted to leave the Pit Lane to cover reconnaissance lap(s), as
described in Article B5.2.1:
a. For each Sprint, the Pit Lane exit will be opened thirty (30) minutes before the scheduled start
of the formation lap and shall remain open for five (5) minutes.
b. For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of
the formation lap and shall remain open for ten (10) minutes.`;

// The change is for one year: in 2028 the current text applies again.
const SEASONS = [
  { year: 2026, until: 2026, kind: "current", entry_id: S.b522.id, edits: [] },
  {
    year: 2027,
    until: 2027,
    kind: "amended",
    entry_id: S.b522f.id,
    edits: [edit(FUTURE_TEXT, "fifty (50)", "forty (40)"), edit(FUTURE_TEXT, FUTURE_QUOTE)],
  },
  {
    year: 2028,
    until: null,
    kind: "restored",
    entry_id: S.b522.id,
    edits: [edit(CURRENT_TEXT, "forty (40)", "fifty (50)")],
  },
];
const CHANGES = [
  { entry: S.b522f, chapter: "ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)", season: SEASONS[1], text: FUTURE_TEXT },
  { entry: S.b522, chapter: "ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)", season: SEASONS[2], text: CURRENT_TEXT },
];
const PIT_LANE = {
  entry_id: "sporting:Appendix B1:pit-lane",
  forms: ["Pit Lane", "Pit Lanes"],
  text: "“Pit Lane” is the section of track between the Pit Entry Road and the Pit Exit Road.",
};

const entry = (s, text, extra) => ({
  ...s,
  document_title: s.document === "sporting" ? SPORTING : "2026 F1 Regulations - Section C [Technical]",
  issue: s.document === "sporting" ? "Issue 09" : "Issue 21",
  heading_path: ["ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)", "B5.2 Reconnaissance Lap(s)"],
  page_end: s.page,
  text,
  pdf_url: `${PDF}#page=${s.page}`,
  versions: [],
  seasons: s.applies_from ? [] : [{ year: 2026, until: null, kind: "current", entry_id: s.id, edits: [] }],
  terms: [],
  references: {},
  same_as: null,
  previous: null,
  next: null,
  ...extra,
});

const ENTRIES = {
  [S.b521.id]: entry(S.b521, "B5.2.1 The Pit Lane exit will be opened for reconnaissance laps.", { next: S.b522 }),
  [S.b522.id]: entry(
    S.b522,
    CURRENT_TEXT,
    {
      versions: [S.b522f],
      seasons: SEASONS,
      terms: [PIT_LANE],
      references: { "B5.2.1": S.b521.id },
      previous: S.b521,
      next: S.b523,
    },
  ),
  [S.b523.id]: entry(S.b523, "B5.2.3 Any driver who does not complete a reconnaissance lap may start from the Pit Lane.", { previous: S.b522 }),
  [S.b522f.id]: entry(S.b522f, FUTURE_TEXT, {
    heading_path: ["APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS", "Changes for 2027"],
    versions: [S.b522],
    seasons: SEASONS,
  }),
  [S.b624.id]: entry(
    S.b624,
    `B6.2.4 Each driver will be allocated the following sets of tyres:
| ${TYRE_COLUMNS.join(" | ")} |
|---|---|---|
| Hard Specification | 2 | 2 |
${SOFT_ROW}
Any set that is not used must be returned.`,
    { heading_path: ["ARTICLE B6: TYRES", "B6.2 Tyre Allocation"] },
  ),
  [S.c2.id]: entry(S.c2, "C2.3.3 The distance between the planes XF = 0 and XR = 0 must be less than or equal to 3400mm.", {
    heading_path: ["ARTICLE C2: CONVENTIONS AND FUNDAMENTAL DIMENSIONS"],
  }),
};

const DOCUMENTS = [
  { key: "sporting", title: SPORTING, issue: "Issue 09", entries: 4, pdf_url: PDF },
  { key: "technical", title: "2026 F1 Regulations - Section C [Technical]", issue: "Issue 21", entries: 1, pdf_url: null },
];

const CONTENTS = {
  sporting: {
    document: DOCUMENTS[0],
    chapters: [
      {
        heading: "ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)",
        sections: [{ heading: "B5.2 Reconnaissance Lap(s)", entries: [S.b521, S.b522, S.b523] }],
      },
      {
        heading: "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS",
        sections: [{ heading: "Changes for 2027", entries: [S.b522f] }],
      },
    ],
  },
  technical: {
    document: DOCUMENTS[1],
    chapters: [{ heading: "ARTICLE C2: CONVENTIONS AND FUNDAMENTAL DIMENSIONS", sections: [{ heading: null, entries: [S.c2] }] }],
  },
};

const citation = (s, quote, table_heading = null) => ({
  article_id: s.article_id,
  chunk_id: s.id,
  entry_id: s.id,
  document: s.document,
  document_title: SPORTING,
  title: s.title,
  page: s.page,
  applies_from: s.applies_from,
  applies_until: s.applies_until,
  quote,
  table_heading,
});

const passage = (s, ranks, added = null) => ({
  entry_id: s.id,
  article_id: s.article_id,
  title: s.title,
  document: s.document,
  applies_from: s.applies_from,
  ranks,
  scores: Object.fromEntries(Object.keys(ranks).map((stage) => [stage, 0.5])),
  added,
});

function answer(question, history) {
  const followUp = history.length > 0;
  return {
    question,
    answer: followUp
      ? "In 2027 only, each driver may complete at least one reconnaissance lap (Art. B5.2.2, 2027 version)."
      : "For each Race, the pit lane exit opens forty minutes before the formation lap and stays open for ten minutes (Art. B5.2.2). In 2027 only, each driver may complete at least one reconnaissance lap (Art. B5.2.2, 2027 version).",
    refused: false,
    refusal_reason: null,
    citations: followUp
      ? [citation(S.b522f, FUTURE_QUOTE)]
      : [citation(S.b522, RACE_QUOTE), citation(S.b522f, FUTURE_QUOTE)],
    cited_article_ids: ["B5.2.2"],
    read_entry_ids: [S.b522.id, S.b521.id, S.b522f.id],
    read: [
      passage(S.b522, { bm25: 1, vector: 2, rrf: 1 }),
      passage(S.b521, { bm25: 14, vector: 1, rrf: 2 }),
      passage(S.b522f, {}, "other_year"),
    ],
    search_terms: [],
    retrieval_setup: "hybrid",
    usage: { model: "gemini-3.5-flash-lite", input_tokens: 1825, output_tokens: 227, cost_usd: 0.001115 },
    latency_ms: 1234.5,
    timings_ms: { retrieval: 40.1, generation: 1190.2, verify: 0.5 },
    standalone_question: followUp ? "When is the pit lane exit opened for reconnaissance laps from 2027?" : null,
    condense_usage: followUp ? { model: "gemini-3.1-flash-lite", input_tokens: 200, output_tokens: 20, cost_usd: 0.0001 } : null,
    trace_id: null,
    cached: false,
    share: SHARED_TOKEN,
  };
}

const SHARED_TOKEN = "hY47DsIwDIav.dPeERld8gIC-4EeyRW_SkQ";
function shared() {
  const { question, answer: text, citations } = answer("When is the pit lane exit opened before the race?", []);
  return { question, answer: text, refused: false, refusal_reason: null, citations, answered_on: "2026-12-22", outdated: false };
}

function tableAnswer(question) {
  return {
    ...answer(question, []),
    answer: "Six sets on a sprint weekend, eight otherwise (Art. B6.2.4).",
    citations: [citation(S.b624, SOFT_ROW, TYRE_COLUMNS)],
    cited_article_ids: ["B6.2.4"],
    read_entry_ids: [S.b624.id],
    read: [passage(S.b624, { bm25: 1, vector: 1, rrf: 1 })],
  };
}

function refusal(question) {
  return {
    ...answer(question, []),
    answer: "The regulations provided do not cover race results.",
    refused: true,
    refusal_reason: "not_supported",
    citations: [],
    cited_article_ids: [],
  };
}

function deletedRule(question) {
  return {
    ...refusal(question),
    answer:
      "The FIA has deleted the “Rain Hazard” rule, so it no longer applies. Issue 09 of the Sporting Regulations still shows it on page 8, as Art. B1.5.11, with a line through it. Its number now belongs to “Normal & Low Grip Condition(s)”.",
    refusal_reason: "deleted_rule",
    timings_ms: { retrieval: 40.1, generation: 1190.2 },
    deleted: {
      article_id: "B1.5.11",
      title: "Rain Hazard",
      text: "If the Official Weather Service predicts that the probability of precipitation is greater than 40% at some point during the Sprint or the Race at a Competition, or at the sole discretion of the Race Director, a “Rain Hazard” may be declared.",
      document: "sporting",
      issue: "Issue 09",
      page: 8,
      pdf_url: "https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf",
      number_now: "Normal & Low Grip Condition(s)",
    },
  };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST",
  "Access-Control-Allow-Headers": "Content-Type",
};

function json(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json", ...CORS });
  res.end(JSON.stringify(body));
}

async function readJson(req) {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  return raw ? JSON.parse(raw) : {};
}

async function askStream(req, res) {
  const { question = "", history = [] } = await readJson(req);
  if (/limit/i.test(question)) {
    return json(res, 429, { detail: "You're asking quickly: please wait a minute and try again." });
  }
  res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", ...CORS });
  const send = async (event, data, pause = 120) => {
    res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    await sleep(pause);
  };
  if (history.length) {
    await send("stage", { stage: "condensing" });
    await send("rewritten", { question: answer(question, history).standalone_question });
  }
  await send("stage", { stage: "retrieving" });
  await send("sources", {
    passages: [S.b522, S.b522f].map((s) => ({
      entry_id: s.id, article_id: s.article_id, title: s.title, document: s.document, page: s.page, applies_from: s.applies_from,
    })),
  });
  await send("stage", { stage: "generating" }, 400);
  if (/fail/i.test(question)) {
    await send("error", { status: 502, detail: "Answer generation failed" }, 0);
  } else if (/monaco/i.test(question)) {
    await send("answer", refusal(question), 0);
  } else if (/rain hazard/i.test(question)) {
    await send("answer", deletedRule(question), 0);
  } else if (/softs/i.test(question)) {
    await send("answer", tableAnswer(question), 0);
  } else {
    await send("stage", { stage: "verifying" });
    await send("answer", answer(question, history), 0);
  }
  res.end();
}

function search(q) {
  const id = q.trim().replace(/^art(icle)?\.?\s*/i, "").toUpperCase();
  const exact = Object.values(S).filter((s) => s.article_id.toUpperCase() === id);
  const hits = exact.length
    ? exact.map((s) => ({ entry: s, snippet: ENTRIES[s.id].text.slice(0, 120), exact: true }))
    : /reconnaissance|pit lane/i.test(q)
      ? [S.b522, S.b521].map((s) => ({ entry: s, snippet: ENTRIES[s.id].text.slice(0, 120), exact: false }))
      : [];
  return hits;
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", `http://localhost:${PORT}`);
  const path = decodeURIComponent(url.pathname);
  try {
    if (req.method === "OPTIONS") {
      res.writeHead(204, CORS);
      return res.end();
    }
    if (path === "/health") return json(res, 200, { status: "ok", version: "mock", retrieval_setup: "hybrid", detail: null });
    if (path === "/ask/stream" && req.method === "POST") return await askStream(req, res);
    if (path === "/regulations") return json(res, 200, DOCUMENTS);
    if (path === "/regulations/changes") return json(res, 200, CHANGES);
    if (path === `/shared/${SHARED_TOKEN}`) return json(res, 200, shared());
    if (path === "/regulations/search") return json(res, 200, search(url.searchParams.get("q") ?? ""));
    const contents = path.match(/^\/regulations\/([^/]+)\/contents$/);
    if (contents) return CONTENTS[contents[1]] ? json(res, 200, CONTENTS[contents[1]]) : json(res, 404, { detail: "No document" });
    if (path.startsWith("/regulations/entries/")) {
      const found = ENTRIES[path.slice("/regulations/entries/".length)];
      return found ? json(res, 200, found) : json(res, 404, { detail: "No entry" });
    }
    json(res, 404, { detail: "Not found" });
  } catch (err) {
    json(res, 500, { detail: String(err) });
  }
});

server.listen(PORT, () => console.log(`mock PitWall API on http://localhost:${PORT}`));
