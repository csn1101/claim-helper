"use strict";

// The page's logic. Everything shown is put in with textContent and never parsed as HTML, so text from a letter
// can never run as code. The visual effects live in fx.js and are optional.

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";

const reducedMotion = () => !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) node.append(child);
  return node;
}

function svg(tag, attributes = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  return node;
}

const LABELS = {
  claim_number: "Claim number", policy_number: "Policy number", letter_date: "Date of the letter",
  claim_amount_inr: "Amount claimed (Rs.)", admission_date: "Admitted", discharge_date: "Discharged",
  decision: "Decision", clause_cited: "Clause cited",
};
const STATUS_TEXT = {
  agree: "checked twice", ai_only: "read by AI only", rules_only: "unconfirmed", conflict: "disagreement",
  confirmed: "confirmed by you",
};
const PLAN_STATUS_TEXT = { ready: "Ready", provisional: "Please check", blocked: "We need you" };
const STEP_STATUS_TEXT = { to_do: "To do", waiting: "Waiting", available: "Open now", overdue: "Overdue", done: "Done", info: "Good to know" };

let basePayload = null;   // the text that was last analysed (read from the picture, if there was one)
let lastResult = null;
let previewUrl = null;
let progressTimer = null;

// ---------- small helpers ----------

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return response.json();
}

function readPicture(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

function followUpFields() {
  const out = {};
  if ($("complaint_date").value) out.complaint_date = $("complaint_date").value;
  if ($("insurer_reply").value) out.insurer_reply = $("insurer_reply").value;
  if ($("insurer_reply_date").value) out.insurer_reply_date = $("insurer_reply_date").value;
  return out;
}

const dayNumber = (iso) => { const [y, m, d] = iso.split("-").map(Number); return Date.UTC(y, m - 1, d) / 86400000; };
function todayNumber() { const now = new Date(); return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86400000; }

function animateNumber(node, target) {
  if (reducedMotion() || target === 0) { node.textContent = String(target); return; }
  const start = performance.now(), length = 1100;
  function tick(now) {
    const t = Math.min(1, (now - start) / length);
    node.textContent = String(Math.round(target * (1 - Math.pow(1 - t, 3))));
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

function scrollToResult(box) {
  if (box.scrollIntoView) box.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  if (box.focus) box.focus({ preventScroll: true });
}

// ---------- the busy state ----------

function startProgress() {
  const list = $("progress");
  const steps = Array.from(list.children);
  list.hidden = false;
  steps.forEach((item) => { item.className = ""; });
  let at = 0;
  steps[0].className = "active";
  clearInterval(progressTimer);
  progressTimer = setInterval(() => {
    if (at < steps.length - 1) { steps[at].className = "done"; at += 1; steps[at].className = "active"; }
  }, 1300);
  document.body.classList.add("busy");
}

function stopProgress() {
  clearInterval(progressTimer);
  const list = $("progress");
  Array.from(list.children).forEach((item) => { item.className = "done"; });
  setTimeout(() => { list.hidden = true; }, 700);
  document.body.classList.remove("busy");
}

// ---------- analysing ----------

async function analyse(confirmed) {
  const button = $("analyse");
  button.disabled = true;
  $("status").textContent = "Working";
  startProgress();
  try {
    let payload;
    if (confirmed && basePayload) {
      payload = { ...basePayload, ...followUpFields() };  // re-use the text that was read, so no second reading
    } else {
      payload = followUpFields();
      const file = $("file").files[0];
      if (file) payload.image_base64 = await readPicture(file);
      else payload.text = $("text").value;
    }
    if (confirmed) payload.confirmed = confirmed;
    const answer = await post("/api/analyse", payload);
    if (answer.ok) basePayload = { text: answer.text_read !== undefined ? answer.text_read : payload.text };
    if (answer.usage) {
      $("usage").textContent = `AI tokens used since the server started: ${answer.usage.input_tokens} in, ${answer.usage.output_tokens} out (${answer.usage.calls} calls, ${answer.usage.cached} reused).`;
    }
    render(answer);
  } catch (problem) {
    render({ ok: false, error: "Something went wrong talking to this page's server. Is it still running?" });
  } finally {
    button.disabled = false;
    $("status").textContent = "Finished";
    stopProgress();
  }
}

function render(answer) {
  const box = $("result");
  box.replaceChildren();
  box.hidden = false;
  $("empty").hidden = true;
  $("draft-section").hidden = true;
  if (!answer.ok) {
    box.append(el("p", { class: "alert", text: answer.error }));
    scrollToResult(box);
    return;
  }
  const result = answer.result;
  lastResult = result;
  let order = 0;
  const reveal = (node) => { node.classList.add("reveal"); node.style.setProperty("--i", String(order++)); return node; };

  box.append(reveal(el("h2", {}, el("span", { class: "step-no", text: "02" }), document.createTextNode(" What we found"))));

  const verdict = el("div", { class: "verdict" });
  verdict.append(el("div", { class: "orb " + result.plan_status, "aria-hidden": "true" }));
  const verdictText = el("div");
  verdictText.append(el("span", { class: "verdict-badge " + result.plan_status, text: PLAN_STATUS_TEXT[result.plan_status] || result.plan_status }));
  verdictText.append(el("p", { class: "verdict-text", text: result.decision_summary }));
  if (result.clause_cited) verdictText.append(el("p", { class: "muted", text: "The letter relies on: " + result.clause_cited }));
  verdict.append(verdictText);
  box.append(reveal(verdict));

  if (result.blocked_reason) box.append(reveal(el("p", { class: "alert", text: result.blocked_reason })));
  if (answer.scan) {
    box.append(reveal(el("p", { class: "note", text: `Picture quality: ${answer.scan.quality} (reading confidence ${answer.scan.mean_confidence}).` })));
    for (const warning of answer.scan.warnings) box.append(reveal(el("p", { class: "note", text: warning })));
  }
  for (const note of result.notes) box.append(reveal(el("p", { class: "note", text: note })));
  if (answer.scan && answer.text_read) {
    box.append(reveal(el("details", {}, el("summary", { text: "The text we read from your picture" }), el("pre", { class: "muted", text: answer.text_read }))));
  }

  renderFacts(box, result, reveal);
  if (result.plan) renderPlan(box, result.plan, reveal);
  renderDraftForm(result);
  scrollToResult(box);
}

function renderFacts(box, result, reveal) {
  box.append(reveal(el("h3", { text: "The facts we read" })));
  if (result.needs_review.length) {
    box.append(reveal(el("p", { class: "hint", text: "Glowing tiles need your check. Type the correct value from your letter, then press the button below." })));
  }
  const grid = el("div", { class: "facts" });
  const inputs = {};
  for (const [name, info] of Object.entries(result.fields)) {
    const tile = el("div", { class: "fact" + (info.needs_review ? " flag" : "") });
    tile.append(el("div", { class: "fact-label", text: LABELS[name] || name }));
    if (info.needs_review) {
      const input = el("input", { type: "text", id: "fix-" + name, "aria-label": LABELS[name] || name });
      const suggestion = info.value ?? info.ai ?? info.rules;  // a suggestion only: the person has to confirm it
      if (suggestion !== null && suggestion !== undefined) input.value = String(suggestion);
      inputs[name] = input;
      tile.append(input);
      tile.append(el("div", { class: "hint", text: `Rules read: ${info.rules ?? "nothing"}. AI read: ${info.ai ?? "nothing"}.` }));
    } else {
      tile.append(el("div", { class: "fact-value", text: info.value === null ? "not stated" : String(info.value) }));
    }
    tile.append(el("span", { class: "chip " + info.status, text: STATUS_TEXT[info.status] || info.status }));
    grid.append(reveal(tile));
  }
  box.append(grid);
  if (Object.keys(inputs).length) {
    const button = el("button", { type: "button", class: "confirm", text: "Confirm these facts and update the plan" });
    button.addEventListener("click", () => {
      const confirmed = {};
      for (const [name, input] of Object.entries(inputs)) {
        const value = input.value.trim();
        if (value === "") continue;
        confirmed[name] = /^\d+$/.test(value) ? Number(value) : value;
      }
      analyse(confirmed);
    });
    box.append(button);
  }
}

// A ring that shows how much of the time window is left, and counts the days.
function countdown(step) {
  if (!step.by || step.status === "done") return null;
  const left = dayNumber(step.by) - todayNumber();
  const total = step.opens ? Math.max(1, dayNumber(step.by) - dayNumber(step.opens)) : null;
  const fraction = left < 0 ? 1 : total ? Math.min(1, Math.max(0, left / total)) : 1;
  const radius = 30, circumference = 2 * Math.PI * radius;
  const ring = svg("svg", {
    viewBox: "0 0 80 80", class: "ring" + (left < 0 ? " overdue" : ""), role: "img",
    "aria-label": left < 0 ? `Overdue by ${-left} days` : `${left} days left`,
  });
  ring.append(svg("circle", { class: "track", cx: 40, cy: 40, r: radius }));
  const arc = svg("circle", { class: "arc", cx: 40, cy: 40, r: radius, "stroke-dasharray": circumference, "stroke-dashoffset": circumference });
  ring.append(arc);
  const number = svg("text", { class: "num", x: 40, y: 43, "text-anchor": "middle" });
  number.textContent = "0";
  const unit = svg("text", { class: "unit", x: 40, y: 57, "text-anchor": "middle" });
  unit.textContent = left < 0 ? "DAYS OVER" : "DAYS LEFT";
  ring.append(number, unit);
  requestAnimationFrame(() => requestAnimationFrame(() => arc.setAttribute("stroke-dashoffset", String(circumference * (1 - fraction)))));
  animateNumber(number, Math.abs(left));
  return ring;
}

function renderPlan(box, plan, reveal) {
  box.append(reveal(el("h3", { text: "What you can do, and by when" })));
  box.append(reveal(el("p", { text: plan.summary })));
  const line = el("div", { class: "timeline" });
  for (const step of plan.steps) {
    const item = el("div", { class: "tl-item " + step.status });
    const body = el("div", { class: "tl-body" });
    body.append(el("span", { class: "chip " + step.status, text: STEP_STATUS_TEXT[step.status] || step.status }));
    body.append(el("div", { class: "tl-title", text: step.title }));
    const dates = [];
    if (step.opens) dates.push("from " + step.opens);
    if (step.by) dates.push("by " + step.by);
    if (dates.length) body.append(el("div", { class: "dates", text: dates.join("  ·  ") }));
    if (step.notes.length) body.append(el("ul", {}, ...step.notes.map((note) => el("li", { text: note }))));
    item.append(body);
    const ring = countdown(step);
    if (ring) item.append(ring);
    line.append(reveal(item));
  }
  box.append(line);
  for (const warning of plan.warnings) box.append(reveal(el("p", { class: "alert", text: warning })));
  box.append(reveal(el("p", { class: "disclaimer", text: plan.disclaimer })));
}

// ---------- the complaint letter draft ----------

function renderDraftForm(result) {
  const section = $("draft-section");
  section.replaceChildren();
  if (!result.plan || !result.plan.applies || result.plan_status === "blocked") return;
  section.hidden = false;
  section.append(el("h2", {}, el("span", { class: "step-no", text: "03" }), document.createTextNode(" A complaint letter to the insurer (draft)")));
  section.append(el("p", { class: "hint", text: "The draft comes from a fixed template, not from AI. Your reasons are copied in exactly as you write them." }));
  const fields = [
    ["insurer_name", "Name of the insurer"], ["name", "Your name"], ["address", "Your address"],
    ["phone", "Your phone number"], ["email", "Your email"],
  ];
  for (const [id, label] of fields) {
    section.append(el("label", { for: "d-" + id, text: label }), el("input", { type: "text", id: "d-" + id }));
  }
  section.append(
    el("label", { for: "d-grounds", text: "Why do you disagree with the decision? Write it in your own words." }),
    el("textarea", { id: "d-grounds", rows: "6" }),
  );
  const button = el("button", { type: "button", class: "primary", text: "Create the draft" });
  button.addEventListener("click", makeDraft);
  section.append(button, el("div", { id: "draft-output" }));
}

async function makeDraft() {
  const output = $("draft-output");
  output.replaceChildren();
  const answer = await post("/api/draft", {
    analysis: lastResult,
    insurer_name: $("d-insurer_name").value,
    sender: { name: $("d-name").value, address: $("d-address").value, phone: $("d-phone").value, email: $("d-email").value },
    grounds: $("d-grounds").value,
  });
  if (!answer.ok) {
    output.append(el("p", { class: "alert", text: answer.error }));
    return;
  }
  const draft = answer.draft;
  const paper = el("div", { class: "paper" });
  paper.append(el("h3", { text: "Your draft" }));
  for (const warning of draft.warnings) paper.append(el("p", { class: "note", text: warning }));
  const area = el("textarea", { rows: "26", "aria-label": "The draft letter" });
  area.value = draft.text;
  paper.append(area);
  const copy = el("button", { type: "button", class: "secondary", text: "Copy the letter" });
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(area.value); copy.textContent = "Copied"; }
    catch (problem) { copy.textContent = "Select the text and copy it by hand"; }
  });
  paper.append(copy);
  if (draft.placeholders.length) {
    paper.append(el("h3", { text: "Still to fill in, in [square brackets]" }));
    paper.append(el("ul", { class: "placeholder-list" }, ...draft.placeholders.map((item) => el("li", { text: item }))));
  }
  paper.append(el("p", { class: "disclaimer", text: draft.notice }));
  output.append(paper);
}

// ---------- the picture box and the samples ----------

function checkFile(file) {
  if (!file) return null;
  if (!["image/jpeg", "image/png"].includes(file.type)) return "Please choose a JPEG or PNG photo.";
  if (file.size > 4000000) return "That photo is over 4 MB. Please use a smaller one.";
  return null;
}

function showPreview(file) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  const problem = checkFile(file);
  if (!file || problem) {
    $("preview").hidden = true;
    $("drop-name").textContent = problem || "or click to choose a JPEG or PNG (under 4 MB)";
    if (problem) $("file").value = "";
    return;
  }
  previewUrl = URL.createObjectURL(file);
  $("preview-img").src = previewUrl;
  $("preview").hidden = false;
  $("drop-name").textContent = file.name;
}

function wireInputs() {
  $("analyse").addEventListener("click", () => analyse(null));
  $("file").addEventListener("change", () => showPreview($("file").files[0]));

  const zone = $("dropzone");
  for (const name of ["dragenter", "dragover"]) {
    zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.add("over"); });
  }
  for (const name of ["dragleave", "drop"]) {
    zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.remove("over"); });
  }
  zone.addEventListener("drop", (event) => {
    const files = event.dataTransfer && event.dataTransfer.files;
    if (files && files.length) { $("file").files = files; showPreview(files[0]); }
  });

  document.querySelectorAll("[data-sample]").forEach((button) => {
    button.addEventListener("click", async () => {
      const response = await fetch("/api/sample/" + button.getAttribute("data-sample"));
      const sample = await response.json();
      if (!sample.ok) { render({ ok: false, error: sample.error }); return; }
      $("file").value = "";
      showPreview(null);
      $("text").value = sample.text;
      $("text").focus();
    });
  });
}

wireInputs();