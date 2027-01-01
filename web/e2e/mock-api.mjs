// A stand-in for the PitWall API, for the end-to-end tests: same routes and response shapes,
// canned data, no Gemini, no index. In its world the season is 2027, and what 2026 had is there to
// look up. Run: node e2e/mock-api.mjs [port]

import { createServer } from "node:http";

const PORT = Number(process.argv[2] ?? process.env.MOCK_API_PORT ?? 8787);
const SPORTING = "2027 F1 Regulations - Section B [Sporting]";
const BEFORE = "2026 F1 Regulations - Section B [Sporting]";
const PDF = "https://www.fia.com/system/files/documents/sporting.pdf";
const PDF_BEFORE = "https://www.fia.com/system/files/documents/sporting-2026.pdf";

const RACE_QUOTE =
  "For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of the formation lap and shall remain open for ten (10) minutes.";
const NEW_QUOTE = "i. Each driver may complete a minimum of one (1) reconnaissance lap.";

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
  b522: summary("sporting:B5.2.2", "B5.2.2", "Reconnaissance Lap(s)", 35, 2026, "Prior to the scheduled start of the formation lap for each TTCS …", 2026),
  b523: summary("sporting:B5.2.3", "B5.2.3", "Reconnaissance Lap(s)", 36, null, "Any driver who does not complete a reconnaissance lap …"),
  b522n: summary("sporting:B5.2.2@2027", "B5.2.2", "Reconnaissance Lap(s)", 96, null, "Prior to the scheduled start …", 2027),
  b624: summary("sporting:B6.2.4", "B6.2.4", "Tyre Allocation", 52, null, "Each driver will be allocated …"),
  b824: summary("sporting:B8.2.4", "B8.2.4", "Power Unit Limitations & Usage", 68, 2026, "PU-ANC components may be transferred …", 2026),
  b827: summary("sporting:B8.2.7@2027", "B8.2.7", "Power Unit Limitations & Usage", 67, null, "The FIA will attach seals …"),
  c527: summary("technical:C5.2.7@2027", "C5.2.7", "Power Unit Energy Flow", 45, null, "The absolute electrical DC power …", 2027),
  c31010: summary("technical:C3.10.10@2027", "C3.10.10", "Front Wing Adjuster System", 57, null, "Bodywork within RV-FW-PROFILES may be driver adjustable …"),
  c2: summary("technical:C2.3.3", "C2.3.3", "Wheelbase", 12, null, "The distance between the planes XF = 0 and XR = 0 …"),
};

// Positions in a text are counted without whitespace, as the API does.
const solid = (text) => text.replace(/\s/g, "").length;
const edit = (text, added, removed = "") => ({
  at: solid(text.slice(0, text.indexOf(added))),
  added: solid(added),
  removed,
});

const NEW_TEXT = `B5.2.2 Prior to the scheduled start of the formation lap the exit opens fifty (50)
minutes early:\n${NEW_QUOTE}`;
const OLD_TEXT = `B5.2.2 Prior to the scheduled start of the formation lap for each TTCS the Pit Lane exit will be
opened and all F1 Cars will be permitted to leave the Pit Lane to cover reconnaissance lap(s), as
described in Article B5.2.1:
a. For each Sprint, the Pit Lane exit will be opened thirty (30) minutes before the scheduled start
of the formation lap and shall remain open for five (5) minutes.
b. For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of
the formation lap and shall remain open for ten (10) minutes.`;

// This season's text is for one year: in 2028 the one of 2026 applies again.
const SEASONS = [
  { year: 2026, until: 2026, kind: "current", entry_id: S.b522.id, edits: [] },
  {
    year: 2027,
    until: 2027,
    kind: "amended",
    entry_id: S.b522n.id,
    edits: [edit(NEW_TEXT, "fifty (50)", "forty (40)"), edit(NEW_TEXT, NEW_QUOTE)],
  },
  {
    year: 2028,
    until: null,
    kind: "restored",
    entry_id: S.b522.id,
    edits: [edit(OLD_TEXT, "forty (40)", "fifty (50)")],
  },
];
const GONE = [
  { year: 2026, until: 2026, kind: "current", entry_id: S.b824.id, article_id: "B8.2.4", edits: [] },
  { year: 2027, until: null, kind: "removed", entry_id: S.b824.id, article_id: "B8.2.4", merged_into: S.b827.id, edits: [] },
];
const words = (...parts) => parts.map(([text, change = null]) => ({ text, change }));
const changed = (entry, chapter, season, excerpts, extra = {}) => ({
  ...{ entry, family: entry.id.split("@")[0], before: null, chapter, season: { ...season, edits: [] }, excerpts, more: 0 },
  ...extra,
});
const season = (kind, entry_id, until = null) => ({ year: 2027, until, kind, entry_id });
const TTCS = "ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)";
const PARTS_LIMITS = "ARTICLE B8: CAR & COMPONENT LIMITATIONS";
const CHANGES = [
  changed(S.b522n, TTCS, SEASONS[1], [
    words(["… the exit opens "], ["forty (40)", "removed"], ["fifty (50)", "added"], [" minutes early:"]),
    words([NEW_QUOTE, "added"]),
  ], { more: 1 }),
  changed(S.b824, PARTS_LIMITS, GONE[1], [words(["PU-ANC components may be transferred …", "removed"])]),
  changed(S.b827, PARTS_LIMITS, season("moved", S.b827.id), [], { before: "B8.2.9" }),
  changed(S.c31010, "ARTICLE C3: AERODYNAMIC COMPONENTS", season("amended", S.c31010.id), [
    words(["… that does not exceed "], ["400ms", "removed"], ["300ms", "added"], ["."]),
  ]),
  changed(S.c527, "ARTICLE C5: POWER UNIT", season("amended", S.c527.id, 2027), [
    words(["The power of the ERS-K may not exceed "], ["350kW", "removed"], ["375kW", "added"], ["."]),
  ]),
  changed(S.b522, TTCS, SEASONS[2], [
    words(["… will be opened "], ["fifty (50)", "removed"], ["forty (40)", "added"], [" minutes before …"]),
  ]),
];
const NUMBERS = [
  {
    ...{ label: "Electric motor power", limit: "at most", unit: "kW", article_id: "C5.2.7" },
    values: [
      { year: 2026, value: "350", entry_id: "technical:C5.2.7" },
      { year: 2027, value: "375", entry_id: S.c527.id },
      { year: 2028, value: "400", entry_id: "technical:C5.2.7@2028" },
    ],
  },
];
const PIT_LANE = {
  entry_id: "sporting:Appendix B1:pit-lane",
  forms: ["Pit Lane", "Pit Lanes"],
  text: "“Pit Lane” is the section of track between the Pit Entry Road and the Pit Exit Road.",
};

const entry = (s, text, extra) => ({
  ...s,
  document_title: s.document === "sporting" ? SPORTING : "2027 F1 Regulations - Section C [Technical]",
  issue: s.document === "sporting" ? "Issue 02" : "Issue 05",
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
    OLD_TEXT,
    {
      ...{ document_title: BEFORE, issue: "Issue 09", pdf_url: `${PDF_BEFORE}#page=35` },
      versions: [S.b522n],
      seasons: SEASONS,
      terms: [PIT_LANE],
      references: { "B5.2.1": S.b521.id },
      previous: S.b521,
      next: S.b523,
    },
  ),
  [S.b523.id]: entry(S.b523, "B5.2.3 Any driver who does not complete a reconnaissance lap may start from the Pit Lane.", { previous: S.b522 }),
  [S.b522n.id]: entry(S.b522n, NEW_TEXT, {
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
  [S.b824.id]: entry(S.b824, "B8.2.4 PU-ANC components may be transferred between sealed elements.", {
    heading_path: [PARTS_LIMITS],
    seasons: GONE,
  }),
  [S.c2.id]: entry(S.c2, "C2.3.3 The distance between the planes XF = 0 and XR = 0 must be less than or equal to 3400mm.", {
    repeated: { season: 2026, title: "2026 F1 Regulations - Section C [Technical]", issue: "Issue 21", page: 13, pdf_url: `${PDF_BEFORE}#page=13` },
    heading_path: ["ARTICLE C2: CONVENTIONS AND FUNDAMENTAL DIMENSIONS"],
  }),
};

const DOCUMENTS = [
  {
    ...{ key: "sporting", season: 2027, title: SPORTING, issue: "Issue 02", entries: 4, pdf_url: PDF },
    earlier: [{ season: 2026, title: BEFORE, issue: "Issue 09", entries: 5, pdf_url: PDF_BEFORE }],
    later: [],
  },
  {
    ...{ key: "technical", season: 2027, title: "2027 F1 Regulations - Section C [Technical]", issue: "Issue 05", entries: 1, pdf_url: null },
    later: [],
  },
];

const laps = (...entries) => ({ heading: TTCS, sections: [{ heading: "B5.2 Reconnaissance Lap(s)", entries }] });
const CONTENTS = {
  "sporting?2026": {
    ...{ document: DOCUMENTS[0], season: 2026 },
    chapters: [laps(S.b521, S.b522, S.b523), { heading: PARTS_LIMITS, sections: [{ heading: null, entries: [S.b824] }] }],
  },
  sporting: {
    ...{ document: DOCUMENTS[0], season: 2027 },
    chapters: [laps(S.b521, S.b522n, S.b523), { heading: PARTS_LIMITS, sections: [{ heading: null, entries: [S.b827] }] }],
  },
  technical: {
    ...{ document: DOCUMENTS[1], season: 2027 },
    chapters: [{ heading: "ARTICLE C2: CONVENTIONS AND FUNDAMENTAL DIMENSIONS", sections: [{ heading: null, entries: [S.c2] }] }],
  },
};

const citation = (s, quote, table_heading = null) => ({
  article_id: s.article_id,
  chunk_id: s.id,
  entry_id: s.id,
  document: s.document,
  document_title: s.applies_from ? BEFORE : SPORTING,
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
      ? "In 2026 the pit lane exit opened forty minutes before the formation lap (Art. B5.2.2, 2026 version)."
      : "Each driver may complete at least one reconnaissance lap (Art. B5.2.2). In 2026 the pit lane exit opened forty minutes before the formation lap and stayed open for ten minutes (Art. B5.2.2, 2026 version).",
    refused: false,
    refusal_reason: null,
    citations: followUp
      ? [citation(S.b522, RACE_QUOTE)]
      : [citation(S.b522n, NEW_QUOTE), citation(S.b522, RACE_QUOTE)],
    cited_article_ids: ["B5.2.2"],
    read_entry_ids: [S.b522n.id, S.b521.id, S.b522.id],
    read: [
      passage(S.b522n, { bm25: 1, vector: 2, rrf: 1 }),
      passage(S.b521, { bm25: 14, vector: 1, rrf: 2 }),
      passage(S.b522, {}, "other_year"),
    ],
    search_terms: [],
    retrieval_setup: "hybrid",
    usage: { model: "gemini-3.5-flash-lite", input_tokens: 1825, output_tokens: 227, cost_usd: 0.001115 },
    latency_ms: 1234.5,
    timings_ms: { retrieval: 40.1, generation: 1190.2, verify: 0.5 },
    standalone_question: followUp ? "When was the pit lane exit opened for reconnaissance laps in 2026?" : null,
    condense_usage: followUp ? { model: "gemini-3.1-flash-lite", input_tokens: 200, output_tokens: 20, cost_usd: 0.0001 } : null,
    trace_id: null,
    cached: false,
    share: SHARED_TOKEN,
  };
}

/* --- "Was that legal?" --- */

const RELEASE_QUOTE = "Cars must not be released from a garage or Pit Stop Position in a way that could endanger pit lane personnel or another driver.";
const PENALTY_QUOTE = "a Drive-Through Penalty or a Stop-and-Go Penalty may be imposed on the driver concerned";
const S_RELEASE = summary("sporting:B1.6.3", "B1.6.3", "Pit Lane Driving", 11, null, "It is the responsibility of the Competitor …");
const S_LAPS = summary("sporting:B1.9.4", "B1.9.4", "Penalties for Incident(s) during a LTCS", 14, null, "In the event of an incident …");
const RULING_TOKEN = "vY47DsIwDIav.dPeERld8gIC-4EeyRW_SkQ";

/** Against the rules in the race, with a penalty; in qualifying, from the general list. When the
 * description doesn't say, it is asked for. */
function ruling(incident) {
  const said = /qualifying/i.test(incident) ? "practice_or_qualifying" : /race/i.test(incident) ? "race_or_sprint" : "not_said";
  const race = said !== "practice_or_qualifying";
  const quotes = [citation(S_RELEASE, RELEASE_QUOTE)];
  return {
    ...{ incident, season: 2026, outcome: "against", when: said, cached: false, prepared_on: null, trace_id: null, share: RULING_TOKEN },
    reason: "A team may only let a car go when that endangers nobody (Art. B1.6.3). Here it nearly hit another one.",
    rules: quotes,
    penalties: race ? [{ applies: "in the race or sprint", kinds: ["drive_through", "stop_and_go"], citation: citation(S_RELEASE, PENALTY_QUOTE) }] : [],
    general: race ? [] : [{
      session: "practice_or_qualifying",
      penalties: [{ kind: "lap_deleted", text: "The Stewards may delete a driver’s lap time." }, { kind: "grid_drop", text: "or drop the driver such number of grid positions as they consider appropriate." }],
      citation: citation(S_LAPS, "In the event of an incident during any LTCS the Stewards may delete a driver’s lap time"),
    }],
    discretion: null,
    open: said === "not_said" ? [{ question: "When did it happen?", answers: ["It was in qualifying.", "It was in the race."] }] : [],
    read: [passage(S_RELEASE, { bm25: 1, vector: 1, rrf: 1 }), passage(S_LAPS, {}, "related")],
    searches: ["release of cars from a pit stop position", "safety in the pit lane"],
    dropped_quotes: [],
    usage: { model: "gemini-3.5-flash-lite", input_tokens: 5120, output_tokens: 310, cost_usd: 0.0021 },
    latency_ms: 2210,
    timings_ms: { retrieval: 38.2, wording: 610.4, generation: 2170.1, verify: 0.7 },
  };
}

async function verdictStream(req, res) {
  const { incident } = await readJson(req);
  if (/limit/i.test(incident)) {
    res.setHeader("Retry-After", "60");
    return json(res, 429, { detail: "Too many requests. Try again in 60 seconds." });
  }
  res.writeHead(200, { "Content-Type": "text/event-stream", ...CORS });
  const send = (event, data) => res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
  send("stage", { stage: "retrieving" });
  await sleep(150);
  send("sources", { passages: [S_RELEASE, S_LAPS].map((s) => ({ ...passage(s, {}), page: s.page })) });
  send("stage", { stage: "generating" });
  await sleep(1200);
  send("stage", { stage: "verifying" });
  send("verdict", ruling(incident));
  res.end();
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
      "The FIA has deleted the “Rain Hazard” rule, so it no longer applies. Issue 09 of the 2026 Sporting Regulations still shows it on page 8, as Art. B1.5.11, with a line through it. Its number now belongs to “Normal & Low Grip Condition(s)”.",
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
  "Access-Control-Allow-Headers": "Content-Type, MCP-Protocol-Version, Mcp-Method, Mcp-Name",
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

/** One rule for assistants. "B99" is a mistake in the call, "B500" breaks the server. */
async function assistants(req, res) {
  const { id, method, params } = await readJson(req);
  if (req.headers["mcp-method"] !== method || req.headers["mcp-name"] !== params.name) {
    return json(res, 400, { jsonrpc: "2.0", id, error: { code: -32020, message: "Header mismatch" } });
  }
  const { article = "" } = params.arguments;
  if (article === "B500") return json(res, 502, { detail: "Bad gateway" });
  const known = article === "B5.2.2";
  const text = known ? `# Art. B5.2.2: Reconnaissance Lap(s)\n\n${NEW_TEXT}` : `Error executing tool ${params.name}: There is no '${article}' in the rules.`;
  return json(res, 200, { jsonrpc: "2.0", id, result: { content: [{ type: "text", text }], isError: !known } });
}

async function askStream(req, res) {
  const { question = "", history = [], fresh = false } = await readJson(req);
  if (/limit/i.test(question)) {
    return json(res, 429, { detail: "You're asking quickly: please wait a minute and try again." });
  }
  res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", ...CORS });
  const send = async (event, data, pause = 120) => {
    res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    await sleep(pause);
  };
  if (/pit exit/i.test(question) && !fresh) {
    const known = "When does the pit lane exit open for the race?";
    await send("answer", { ...answer(question, []), same_as: known, cached: true }, 0);
    return res.end();
  }
  if (history.length) {
    await send("stage", { stage: "condensing" });
    await send("rewritten", { question: answer(question, history).standalone_question });
  }
  await send("stage", { stage: "retrieving" });
  await send("sources", {
    passages: [S.b522n, S.b522].map((s) => ({
      entry_id: s.id, article_id: s.article_id, title: s.title, document: s.document, page: s.page, applies_from: s.applies_from,
    })),
  });
  // long enough for a busy machine to see: chat.spec.ts looks at three things during this stage
  await send("stage", { stage: "generating" }, 1200);
  if (/fail/i.test(question)) {
    await send("error", { status: 502, detail: "Answer generation failed" }, 0);
  } else if (/monaco/i.test(question)) {
    // nothing found: it looks again before it refuses
    await send("stage", { stage: "searching_again" }, 1200);
    await send("stage", { stage: "generating" });
    const second_look = ["final classification of a race", "winner of a competition"];
    await send("answer", { ...refusal(question), second_look }, 0);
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
      ? [S.b522n, S.b521].map((s) => ({ entry: s, snippet: ENTRIES[s.id].text.slice(0, 120), exact: false }))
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
    if (path === "/health") return json(res, 200, { status: "ok", version: "mock", retrieval_setup: "hybrid", detail: null, records_questions: true });
    if (path === "/mcp" && req.method === "POST") return await assistants(req, res);
    if (path === "/ask/stream" && req.method === "POST") return await askStream(req, res);
    if (path === "/verdicts/stream" && req.method === "POST") return await verdictStream(req, res);
    if (path === `/verdicts/${RULING_TOKEN}`) {
      return json(res, 200, { verdict: { ...ruling("A car leaves its pit box in the race and nearly hits another."), read: [], usage: null, timings_ms: {} }, judged_on: "2026-12-29", outdated: false });
    }
    if (path === "/regulations") return json(res, 200, DOCUMENTS);
    // GitHub's answer on when the daily check last ran (CHECKS_URL)
    if (path === "/checks") return json(res, 200, { workflow_runs: [{ run_started_at: "2026-12-31T17:58:12Z" }] });
    if (path === "/regulations/changes") return json(res, 200, CHANGES);
    if (path === "/regulations/changes/numbers") return json(res, 200, NUMBERS);
    if (path === "/feedback" && req.method === "POST") {
      const { share } = await readJson(req);
      if (![SHARED_TOKEN, RULING_TOKEN, "race-distance-2027"].includes(share)) return json(res, 400, { detail: "This isn't an answer PitWall gave." });
      res.writeHead(204, CORS);
      return res.end();
    }
    if (path === `/shared/${SHARED_TOKEN}`) return json(res, 200, shared());
    if (path === "/regulations/search") return json(res, 200, search(url.searchParams.get("q") ?? ""));
    const contents = path.match(/^\/regulations\/([^/]+)\/contents$/);
    if (contents) {
      const year = url.searchParams.get("season");
      const found = CONTENTS[year ? `${contents[1]}?${year}` : contents[1]];
      return found ? json(res, 200, found) : json(res, 404, { detail: "No document" });
    }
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
