"use strict";
// The review page (docs/design/review.md section 8). Document text goes into the page only with
// textContent (section 9, rule 5). The token is in the start URL after #: a fragment never goes
// to a server, and each API request sends it in a header.
const TOKEN = location.hash.slice(1);
const $ = (id) => document.getElementById(id);
const PX = 1.4; // screen pixels for one PDF point
const KEYS = /^([1-9yxunsrkwf]|Enter|Escape|ArrowLeft|ArrowRight)$/;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

async function api(path, body) {
  const init = { headers: { "X-Groundgate-Token": TOKEN } };
  if (body !== undefined) {
    init.method = "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const r = await fetch(path, init);
  let data = {};
  try { data = await r.json(); } catch (e) { data = {}; }
  if (!r.ok) throw new Error(data.error || "the server answered " + r.status);
  return data;
}

let queue = [];
const history = [];
let at = -1;
let task = null;
let st = null; // the state of the open task
// The cause of a wrong value (#881), as FAILURES of resolve.py
const FAILURES = [
  ["character", "the reading has a wrong character"],
  ["table_structure", "the reading puts a cell in the wrong row, column or heading"],
  ["reading_order", "the reading has the text in the wrong order"],
  ["missing_region", "the reading does not have a part of the page"],
  ["hidden_text", "the reading has text that a person cannot see"],
  ["place", "the value is right, and its place is wrong"],
  ["extractor", "the reading is right, and the extractor gave a wrong value"],
];
let busy = false; // a task loads or an answer goes to the server: keys wait

function fresh() {
  return { keys: 0, start: performance.now(), reasonSeen: false, mode: null, sel: null,
    parts: [], need: null, check: null, typed: null, again: false, picked: [],
    verdicts: [], at: 0, failure: 0 };
}

// f gives the next cause, and no cause after the last one
function nextFailure() {
  if (task.mode === "audit" && !task.choices.length) return; // a label has no cause
  st.failure = (st.failure + 1) % (FAILURES.length + 1);
  const f = FAILURES[st.failure - 1];
  $("failure").textContent = f ? "Cause: " + f[0] + ". " + f[1][0].toUpperCase() +
    f[1].slice(1) + "." : "";
}

function status(text) { $("status").textContent = text || ""; }

async function load() {
  if (!TOKEN) {
    status("Open the full URL that the terminal shows, with the part after #.");
    return;
  }
  try {
    queue = (await api("/api/queue")).tasks;
  } catch (e) {
    status(e.message);
    return;
  }
  next();
}

function next() {
  const k = queue.length ? queue[0].task : null;
  if (k === null) {
    task = null;
    $("source").replaceChildren(el("p", "note", "No task is left in the queue."));
    for (const id of ["question", "definition", "parts", "choices", "doc", "answered",
      "form-note"]) $(id).replaceChildren();
    $("choices").hidden = false;
    $("source").classList.remove("hide-marks");
    $("correct").hidden = true;
    $("reason").hidden = true;
    progress();
    return;
  }
  history.splice(at + 1);
  history.push(k);
  at = history.length - 1;
  open(k);
}

function progress() {
  const n = queue.length;
  $("progress").textContent = n === 1 ? "1 task is left." : n + " tasks are left.";
}

async function open(k) {
  busy = true;
  try {
    task = await api("/api/task/" + k);
  } catch (e) {
    status(e.message);
    return;
  } finally {
    busy = false;
  }
  st = fresh();
  status("");
  progress();
  $("doc").textContent = "Document: " + (task.document || "(no id)");
  $("question").textContent = task.question;
  $("definition").textContent = task.definition ? "The field: " + task.definition : "";
  $("parts").textContent = "Check each part: " + task.parts.join(", ") + ".";
  $("answered").textContent = task.answered ? "You answered " + task.answered +
    ". A new answer replaces it." : "";
  const list = $("choices");
  list.replaceChildren();
  for (const c of task.choices) {
    const li = el("li");
    li.append(el("span", "", c.shown));
    if (c.context) { // the form context (#916): the place of the choice in its table
      for (const [name, text] of [["Row", c.context.row], ["Column", c.context.column],
        ["Group", c.context.group], ["Unit", c.unit]]) {
        if (text) li.append(el("span", "context", name + ": " + text));
      }
    }
    if (c.quote !== null) li.append(el("span", "quote", "In the text: " + c.quote));
    list.append(li);
  }
  // the form place (#916): the field and the page first, the choices after a selection
  st.hidden = task.form === "place";
  list.hidden = st.hidden;
  $("source").classList.toggle("hide-marks", st.hidden);
  $("form-note").textContent = st.hidden ? "Find the value on the page and select it. " +
    "The choices show after the selection." : "";
  if (task.label) drawLabel();
  if (task.statements) drawStatements();
  if (task.options) drawOptions();
  $("correct").hidden = true;
  $("reason").hidden = true;
  $("reason").replaceChildren();
  $("failure").textContent = "";
  $("typed").value = "";
  $("selected").textContent = "";
  $("outcome").replaceChildren();
  draw(task.view);
}

// A calibrate label (review.md section 11): a blind question with no correction

function drawLabel(focus) {
  const help = task.label.question === "field"
    ? "Press y if it is, w if it is not, u if you are not sure."
    : "Click a key, or press its number, to mark each key that the value gives, then Enter. " +
      "Tab to a key and press Space to mark it. " +
      "Enter with no key marked says that it gives none. Press u if you are not sure.";
  $("parts").textContent += " " + help;
  if (task.label.question !== "key") return;
  const list = $("choices");
  task.label.keys.forEach((k, i) => {
    const li = el("li", st.picked.includes(k) ? "picked" : "", k);
    if (i < 9) li.prepend(el("kbd", "", String(i + 1)));
    li.tabIndex = 0;
    li.setAttribute("role", "checkbox");
    li.setAttribute("aria-checked", String(st.picked.includes(k)));
    li.addEventListener("click", () => pickKey(i));
    li.addEventListener("keydown", (e) => {
      if (e.key !== " ") return;
      e.preventDefault();
      e.stopPropagation();
      if (!st || busy) return;
      st.keys += 1; // a Space press counts as a key, the same as the other keys
      pickKey(i);
    });
    list.append(li);
  });
  if (focus !== undefined) list.children[focus].focus();
}

function pickKey(i) {
  const key = task.label.keys[i];
  st.picked = st.picked.includes(key) ? st.picked.filter((x) => x !== key) : [...st.picked, key];
  $("choices").replaceChildren();
  $("parts").textContent = "Check each part: " + task.parts.join(", ") + ".";
  drawLabel(i);
}

function labelKey(k) {
  const keys = task.label.keys;
  if (k === "u") save("unsure", {});
  else if (task.label.question === "field") {
    if (k === "y") save("confirm", {});
    else if (k === "w") save("wrong", {});
  } else if (/^[1-9]$/.test(k) && Number(k) <= keys.length) {
    pickKey(Number(k) - 1);
  } else if (k === "Enter") {
    save("confirm", { field_keys: keys.filter((x) => st.picked.includes(x)) });
  }
}

// A model text task (review.md section 7): one verdict for each statement

const VERDICT_KEYS = { y: "supported", w: "unsupported", u: "unsure" };

// A closed set (review.md section 7): the option list of the field, with the option of
// each choice marked. A closed set takes no typed value and no new span, except for an audit
// task: n selects the text of one option and types that option (#696).

function drawOptions() {
  const list = el("ul", "options");
  const chosen = task.choices.map((c) => c.option_index);
  task.options.forEach((option, i) => {
    const picked = chosen.includes(i);
    list.append(el("li", picked ? "option picked" : "option", option));
  });
  const box = el("li", "optionlist");
  box.append(el("span", "quote", "The options of the field:"), list);
  $("choices").append(box);
}

function drawStatements() {
  $("parts").textContent = "For each statement, press y if the source supports it, w if it " +
    "does not, u if you are not sure. A marked word is not in the cited text. Press a " +
    "number to go to a statement. Press Enter to save when each statement has a verdict.";
  const list = $("choices");
  list.replaceChildren();
  task.statements.forEach((s, i) => {
    const li = el("li", i === st.at ? "statement picked" : "statement");
    const text = el("span", "said");
    let end = 0;
    for (const [a, b] of s.marks) {
      text.append(s.text.slice(end, a), el("mark", "differs", s.text.slice(a, b)));
      end = b;
    }
    text.append(s.text.slice(end));
    li.append(text);
    if (!s.cites.length) li.append(el("span", "quote", "The statement cites no text."));
    for (const c of s.cites) li.append(el("span", "quote", "Cited text: " + c));
    li.append(el("span", "verdict", st.verdicts[i] || "no verdict yet"));
    list.append(li);
  });
  const now = list.children[st.at];
  if (now) now.scrollIntoView({ block: "nearest" });
}

function statementKey(k) {
  const n = task.statements.length;
  if (VERDICT_KEYS[k]) {
    st.verdicts[st.at] = VERDICT_KEYS[k];
    const open = st.verdicts.findIndex((v, i) => i > st.at && !v);
    if (open >= 0) st.at = open;
    else if (st.at < n - 1) st.at += 1;
    drawStatements();
  } else if (/^[1-9]$/.test(k) && Number(k) <= n) {
    st.at = Number(k) - 1;
    drawStatements();
  } else if (k === "Enter") {
    const missing = st.verdicts.findIndex((v) => !v);
    if (missing >= 0 || st.verdicts.length < n) {
      st.at = missing >= 0 ? missing : st.verdicts.length;
      drawStatements();
      status("Statement " + (st.at + 1) + " has no verdict.");
      return;
    }
    save("confirm", { statements: st.verdicts.map((v, i) => ({ statement: i, verdict: v })) });
  }
}

// The source

function draw(view) {
  const box = $("source");
  box.replaceChildren();
  if (view.kind === "pdf") {
    if (view.note) box.append(el("div", "note", view.note));
    for (const p of view.pages) drawPage(box, p);
    return;
  }
  if (view.frame) {
    const f = el("iframe", "original");
    f.setAttribute("sandbox", "");
    f.setAttribute("referrerpolicy", "no-referrer");
    f.title = "The original page";
    f.src = view.frame;
    box.append(f);
  }
  if (view.note) box.append(el("div", "note", view.note));
  const text = el("div", "text");
  let end = null;
  for (const b of view.blocks) {
    if (end !== null && b.start > end) text.append(el("div", "gap", "…"));
    end = b.start + b.text.length;
    if (b.closed) {
      const d = el("details", "block");
      d.append(el("summary", "", "The middle of the span: " + b.text.length + " characters"));
      d.append(segments(b));
      text.append(d);
    } else {
      const d = el("div", "block");
      d.append(segments(b));
      text.append(d);
    }
  }
  box.append(text);
  const first = box.querySelector("mark.value") || box.querySelector("mark");
  if (first && !st.hidden) first.scrollIntoView({ block: "center" });
}

// One block as text nodes. Each element holds one text node and its offset in data-c, so a
// selection gives offsets in the document text.
function segments(b) {
  const frag = document.createDocumentFragment();
  const cuts = new Set([0, b.text.length]);
  for (const m of b.marks) { cuts.add(m[0] - b.start); cuts.add(m[1] - b.start); }
  const order = [...cuts].sort((x, y) => x - y);
  for (let i = 0; i + 1 < order.length; i++) {
    const s = order[i], e = order[i + 1];
    if (e <= s) continue;
    const covering = b.marks.filter((m) => m[0] - b.start <= s && m[1] - b.start >= e);
    let node;
    if (covering.length) {
      const kind = covering.some((m) => m[2] === "value") ? "value" : "part";
      node = el("mark", kind, b.text.slice(s, e));
      node.dataset.n = covering.flatMap((m) => m[3]).join(" ");
    } else {
      node = el("span", "", b.text.slice(s, e));
    }
    node.dataset.c = String(b.start + s);
    frag.append(node);
  }
  return frag;
}

// The OCR crop of each place, beside the reader's text (review.md §7). On an error or a
// time-out, the image goes away and the page shows the text only.
function drawCrops(box, p) {
  if (!p.crops || !p.crops.length) return;
  const row = el("div", "crops");
  for (const src of p.crops) {
    const img = el("img", "crop");
    img.alt = "The scan at this place, page " + p.page;
    img.addEventListener("error", () => img.remove());
    img.src = src;
    row.append(img);
  }
  box.append(row);
}

function drawPage(box, p) {
  box.append(el("div", "pageno", "Page " + p.page));
  drawCrops(box, p);
  const page = el("div", "page");
  page.style.width = p.width * PX + "px";
  page.style.height = p.height * PX + "px";
  for (const w of p.words) {
    const s = el("span", "w", w[1]);
    s.dataset.c = String(w[0]);
    s.style.left = w[2] * PX + "px";
    s.style.top = w[3] * PX + "px";
    s.style.fontSize = Math.max((w[5] - w[3]) * PX * 0.9, 6) + "px";
    page.append(s, document.createTextNode(" "));
  }
  for (const m of p.marks) {
    const b = el("div", "box " + m[4]);
    b.style.left = m[0] * PX - 3 + "px";
    b.style.top = m[1] * PX - 3 + "px";
    b.style.width = (m[2] - m[0]) * PX + 6 + "px";
    b.style.height = (m[3] - m[1]) * PX + 6 + "px";
    page.append(b);
  }
  box.append(page);
  const first = page.querySelector(".box.value") || page.querySelector(".box");
  if (first && !st.hidden) first.scrollIntoView({ block: "center" });
}

// The selection

function offsetOf(node, off) {
  let e = node;
  let add = 0;
  if (node.nodeType === Node.TEXT_NODE) {
    e = node.parentElement;
    add = off;
  } else if (off > 0 && node.childNodes[off - 1]) {
    // a point after a child: the end of that child
    const prev = node.childNodes[off - 1];
    const owner = prev.nodeType === Node.TEXT_NODE ? prev.parentElement : prev;
    if (owner && owner.dataset && owner.dataset.c !== undefined) {
      return Number(owner.dataset.c) + owner.textContent.length;
    }
  }
  while (e && !(e.dataset && e.dataset.c !== undefined)) e = e.parentElement;
  if (!e || !$("source").contains(e)) return null;
  return Number(e.dataset.c) + add;
}

function selection() {
  const s = window.getSelection();
  if (!s || s.isCollapsed || !s.rangeCount) return null;
  const a = offsetOf(s.anchorNode, s.anchorOffset);
  const b = offsetOf(s.focusNode, s.focusOffset);
  if (a === null || b === null || a === b) return null;
  return { start: Math.min(a, b), end: Math.max(a, b), text: s.toString() };
}

function startCorrection(mode) {
  st.mode = mode;
  st.sel = null;
  st.parts = [];
  st.need = null;
  st.check = null;
  $("correct").hidden = false;
  $("outcome").replaceChildren();
  $("selected").textContent = "";
  const help = mode === "correct"
    ? ["Select the right value in the text, then press Enter.",
      "If the same right value is at more than one place, select one of them. " +
      "Each place gives the same answer."]
    : ["Select the span of the value again, then press Enter."];
  if (mode === "correct" && task.item === "number") {
    help.push("A selection is always necessary. A typed value only replaces the number " +
      "that the page reads from the selection.");
    help.push("The gate needs the value in full. If the selection holds a scale word, " +
      "the page multiplies the number by it. If the scale is in another place, for example " +
      "\"in millions\" in a heading, type the value in full: for 9,776 in millions, " +
      "type 9776000000.");
  } else if (mode === "correct") {
    help.push("A selection is always necessary. A typed value only replaces the text " +
      "that the page reads from the selection.");
  }
  $("correct-help").replaceChildren(...help.map((t) => el("p", "", t)));
}

// The help text when the gate asks for a part of the value
const PART_HELP = {
  sign: "Select the word or the mark that makes the value negative, for example \"loss\".",
  scale: "Select all of the scale words, for example \"in millions\" or \"$m\". " +
    "One letter, such as the \"m\" of \"$m\", is not a scale.",
  unit: "Select the unit as the text writes it, for example \"EUR\" or \"$\".",
  key: "Select the words that give the key, for example the year.",
};

async function onEnter() {
  const s = selection();
  if (st.need && s) {
    st.parts.push({ role: st.need, start: s.start, end: s.end });
    st.need = null;
    window.getSelection().removeAllRanges();
    return check();
  }
  if (s && (!st.sel || s.start !== st.sel.start || s.end !== st.sel.end)) {
    st.sel = s;
    st.parts = [];
    $("selected").textContent = "Selected: " + s.text;
    return check();
  }
  if (!st.sel) {
    status("Select the value in the text first.");
    return;
  }
  if (st.check && st.check.outcome === "admitted") return save(st.mode, {});
  return check();
}

async function check() {
  status("");
  const body = { task: task.task, verdict: st.mode, start: st.sel.start, end: st.sel.end,
    value: $("typed").value || null, parts: st.parts };
  let r;
  try {
    r = await api("/api/check", body);
  } catch (e) {
    st.check = null;
    $("outcome").replaceChildren(el("div", "bad", e.message));
    return;
  }
  st.check = r;
  st.typed = body.value;
  st.again = false;
  const out = $("outcome");
  out.replaceChildren();
  const words = { admitted: "The gate admits ", needs_verification: "The gate flags ",
    rejected: "The gate rejects " };
  out.append(el("div", r.outcome === "admitted" ? "good" : "bad",
    (words[r.outcome] || r.outcome + ": ") + (r.shown === null ? "the value" : r.shown) + "."));
  for (const c of r.codes) out.append(el("div", "", c.code + ": " + c.text));
  // #496: the parts of the value do not agree with the text near the selection
  for (const a of r.ask) out.append(el("div", "bad", a.text));
  if (r.ask.length && r.outcome !== "rejected") {
    if (!r.missing.length && r.ask.some((a) => a.part === "scale")) {
      st.need = "scale";
      window.getSelection().removeAllRanges(); // Enter with no selection saves, not a part
      out.append(el("div", "", "Select the scale words in the text, then press Enter. " +
        PART_HELP.scale));
    }
    out.append(el("div", "", "If the value is right as it is, press the save key two times."));
  }
  if (r.outcome === "rejected") {
    out.append(el("div", "", "Select the value again."));
    st.sel = null;
  } else if (r.missing.length) {
    st.need = r.missing[0];
    out.append(el("div", "", "Select the " + st.need + " in the text, then press Enter. " +
      (PART_HELP[st.need] || "")));
    out.append(el("div", "", "If the text does not give it, press k to keep the codes " +
      "and save the correction."));
  } else if (r.outcome === "admitted") {
    out.append(el("div", "", "Press Enter to save the correction."));
  } else {
    if (r.codes.some((c) => c.code === "SCALE_WORD")) {
      out.append(el("div", "", "The value is not in full. Select the number with its scale " +
        "word, or type the value in full, then press Enter."));
    }
    out.append(el("div", "", "Press k to keep these codes and save the correction."));
  }
}

// The answers

async function save(verdict, more) {
  if (!task) return;
  const body = Object.assign({ task: task.task, verdict: verdict, decision: null,
    reason_seen: st.reasonSeen, keys: st.keys, ms: Math.round(performance.now() - st.start),
    codes_kept: [] }, more);
  // y and u say that the value has no fault, so they take no cause
  if (st.failure && verdict !== "confirm" && verdict !== "unsure") {
    body.failure = FAILURES[st.failure - 1][0];
  }
  if (verdict === "correct" || verdict === "adjust_span") {
    if (!st.check || st.typed !== ($("typed").value || null)) return check();
    if (st.check.ask.length && !st.again) {
      st.again = true;
      status("The parts of the value do not agree. Press the key again to save the value " +
        "as it is.");
      return;
    }
    Object.assign(body, { start: st.sel.start, end: st.sel.end,
      value: $("typed").value || null, parts: st.parts, parts_seen: st.check.ask.length > 0 });
  }
  busy = true;
  try {
    queue = (await api("/api/answer", body)).tasks;
  } catch (e) {
    status(e.message);
    return;
  } finally {
    busy = false;
  }
  window.getSelection().removeAllRanges();
  if (at < history.length - 1) {
    at += 1;
    open(history[at]);
  } else {
    next();
  }
}

async function showReason() {
  let r;
  try {
    r = await api("/api/reason/" + task.task);
  } catch (e) {
    status(e.message);
    return;
  }
  st.reasonSeen = true;
  const box = $("reason");
  box.replaceChildren(el("div", "", "The reason"));
  if (!r.codes.length) box.append(el("div", "", "The task has no code."));
  for (const c of r.codes) box.append(el("div", "", c.code + ": " + c.text));
  for (const c of r.choices) {
    box.append(el("div", "", "Value " + c.n + ": " + c.outcome +
      (c.codes.length ? " (" + c.codes.join(", ") + ")" : "")));
  }
  box.hidden = false;
}

document.addEventListener("keydown", (ev) => {
  if (!task || !st || busy) return;
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.target && ev.target.tagName === "INPUT") {
    if (ev.key === "Enter") { ev.preventDefault(); st.keys += 1; onEnter(); }
    if (ev.key === "Escape") ev.target.blur();
    return;
  }
  const n = task.choices.length;
  const k = ev.key;
  if (!KEYS.test(k)) return;
  ev.preventDefault();
  st.keys += 1; // before the answer, so that the answer counts its own key
  if (st.hidden && /^([1-9]|y|s|r)$/.test(k)) { // the form place: no choice before a selection
    status("Select the place of the value on the page first.");
    return;
  }
  if (task.statements && !/^(ArrowLeft|ArrowRight)$/.test(k)) statementKey(k);
  else if (task.label && !/^(r|ArrowLeft|ArrowRight)$/.test(k)) labelKey(k);
  else if (k === "y" && n === 1) save("confirm", {});
  else if (/^[1-9]$/.test(k) && Number(k) <= n) {
    const c = task.choices[Number(k) - 1];
    if (n === 1) save("confirm", {});
    else save("choose", { decision: c.decision });
  } else if (k === "x") save("not_in_document", {});
  else if (k === "u") save("unsure", {});
  else if (task.options && (k === "s" || (k === "n" && task.mode !== "audit"))) {
    $("outcome").replaceChildren(el("p", "", task.mode === "audit"
      ? "The options are a closed list, so this task takes no new span for a shown value. " +
        "Press n to select the text of one option and type that option, or x if no option " +
        "is in the document."
      : "The options are a closed list, so this task takes no new value and no new span. " +
        "Press x if no option is in the document."));
  } else if (k === "n") startCorrection("correct");
  else if (k === "s" && n > 0) startCorrection("adjust_span");
  else if (k === "r") showReason();
  else if (k === "f") nextFailure();
  else if (k === "k" && st.check && st.check.outcome === "needs_verification") {
    save(st.mode, { codes_kept: st.check.keep });
  } else if (k === "Enter" && st.mode) onEnter();
  else if (k === "Escape" && st.mode) {
    st.mode = null;
    $("correct").hidden = true;
  } else if (k === "ArrowLeft" && at > 0) {
    at -= 1;
    open(history[at]);
  } else if (k === "ArrowRight") {
    if (at < history.length - 1) {
      at += 1;
      open(history[at]);
    } else {
      const later = queue.find((q) => q.task !== task.task);
      if (later) {
        history.push(later.task);
        at = history.length - 1;
        open(later.task);
      }
    }
  }
});

// the form place (#916): a selection on the page shows the choices and the marks
document.addEventListener("selectionchange", () => {
  if (!task || !st || !st.hidden || !selection()) return;
  st.hidden = false;
  $("choices").hidden = false;
  $("source").classList.remove("hide-marks");
  $("form-note").textContent = "";
  status("");
});

load();
