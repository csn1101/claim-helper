"use strict";

// Everything shown on the page is put in with textContent (never innerHTML), so text from a letter
// can never run as code.

const $ = (id) => document.getElementById(id);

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

const LABELS = {
  claim_number: "Claim number", policy_number: "Policy number", letter_date: "Date of the letter",
  claim_amount_inr: "Amount claimed (Rs.)", admission_date: "Admitted", discharge_date: "Discharged",
  decision: "Decision", clause_cited: "Clause cited",
};
const STATUS_TEXT = {
  agree: "checked twice", ai_only: "read by AI only", rules_only: "unconfirmed", conflict: "disagreement",
  confirmed: "confirmed by you",
};
const PLAN_STATUS_TEXT = { ready: "Ready", provisional: "Provisional: please check", blocked: "Blocked: we need you" };

let basePayload = null;   // what was last sent, without the picture
let lastResult = null;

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

async function analyse(confirmed) {
  const button = $("analyse");
  button.disabled = true;
  $("status").textContent = " Working...";
  try {
    let payload;
    if (confirmed && basePayload) {
      payload = { ...basePayload, ...followUpFields(), confirmed };  // re-use the text that was read
    } else {
      payload = followUpFields();
      const file = $("file").files[0];
      if (file) payload.image_base64 = await readPicture(file);
      else payload.text = $("text").value;
    }
    const answer = await post("/api/analyse", payload);
    if (answer.ok) {
      const text = answer.text_read !== undefined ? answer.text_read : payload.text;
      basePayload = { text };
    }
    render(answer);
  } catch (problem) {
    render({ ok: false, error: "Something went wrong talking to the page's server. Is it still running?" });
  } finally {
    button.disabled = false;
    $("status").textContent = "";
  }
}

function render(answer) {
  const box = $("result");
  box.replaceChildren();
  box.hidden = false;
  $("draft-section").hidden = true;
  if (!answer.ok) {
    box.append(el("p", { class: "error", text: answer.error }));
    return;
  }
  const result = answer.result;
  lastResult = result;

  box.append(el("h2", { text: "2. What we found" }));
  box.append(el("p", {}, el("span", { class: "badge " + result.plan_status, text: PLAN_STATUS_TEXT[result.plan_status] })));
  box.append(el("p", { text: result.decision_summary }));
  if (result.clause_cited) box.append(el("p", { text: "The letter relies on: " + result.clause_cited }));
  if (result.blocked_reason) box.append(el("p", { class: "error", text: result.blocked_reason }));
  if (answer.scan) {
    box.append(el("p", { text: `Picture quality: ${answer.scan.quality} (reading confidence ${answer.scan.mean_confidence}).` }));
    for (const warning of answer.scan.warnings) box.append(el("p", { class: "hint", text: warning }));
    box.append(el("details", {}, el("summary", { text: "The text we read from your picture" }), el("pre", { text: answer.text_read })));
  }
  if (result.notes.length) box.append(el("ul", {}, ...result.notes.map((note) => el("li", { text: note }))));

  renderFields(box, result);
  if (result.plan) renderPlan(box, result.plan);
  renderDraftForm(result);
}

function renderFields(box, result) {
  box.append(el("h3", { text: "The facts we read" }));
  const flagged = result.needs_review.length > 0;
  if (flagged) {
    box.append(el("p", { class: "hint", text: "Rows in yellow need your check. Type the correct value from your letter, then press the button below the table." }));
  }
  const table = el("table");
  table.append(el("tr", {}, el("th", { text: "Fact" }), el("th", { text: "Value" }), el("th", { text: "Status" })));
  const inputs = {};
  for (const [name, info] of Object.entries(result.fields)) {
    const row = el("tr", { class: info.needs_review ? "flag" : "" });
    row.append(el("td", { text: LABELS[name] || name }));
    const valueCell = el("td");
    if (info.needs_review) {
      const input = el("input", { type: "text", id: "fix-" + name, "aria-label": LABELS[name] });
      if (info.value !== null && info.value !== undefined) input.value = String(info.value);
      inputs[name] = input;
      valueCell.append(input);
      valueCell.append(el("div", { class: "hint", text: `Rules read: ${info.rules ?? "nothing"}. AI read: ${info.ai ?? "nothing"}.` }));
    } else {
      valueCell.textContent = info.value === null ? "not stated" : String(info.value);
    }
    row.append(valueCell);
    row.append(el("td", {}, el("span", { class: "chip " + info.status, text: STATUS_TEXT[info.status] || info.status })));
    table.append(row);
  }
  box.append(table);
  if (flagged) {
    const button = el("button", { type: "button", text: "Confirm these facts and update" });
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

function renderPlan(box, plan) {
  box.append(el("h3", { text: "What you can do, and by when" }));
  box.append(el("p", { text: plan.summary }));
  for (const step of plan.steps) {
    const dates = [];
    if (step.opens) dates.push("from " + step.opens);
    if (step.by) dates.push("by " + step.by);
    const block = el("div", { class: "step" });
    block.append(el("div", {}, el("span", { class: "chip " + step.status, text: step.status.replace("_", " ") }), document.createTextNode(" "), el("strong", { text: step.title })));
    if (dates.length) block.append(el("div", { class: "dates", text: dates.join(", ") }));
    if (step.notes.length) block.append(el("ul", {}, ...step.notes.map((note) => el("li", { text: note }))));
    box.append(block);
  }
  for (const warning of plan.warnings) box.append(el("p", { class: "error", text: warning }));
  box.append(el("p", { class: "disclaimer", text: plan.disclaimer }));
}

function renderDraftForm(result) {
  const section = $("draft-section");
  section.replaceChildren();
  if (!result.plan || !result.plan.applies || result.plan_status === "blocked") return;
  section.hidden = false;
  section.append(el("h2", { text: "3. A complaint letter to the insurer (draft)" }));
  section.append(el("p", { class: "hint", text: "The draft is made from a fixed template, not by AI. Your reasons are copied in exactly as you write them." }));
  const fields = [
    ["insurer_name", "Name of the insurer", "text"], ["name", "Your name", "text"], ["address", "Your address", "text"],
    ["phone", "Your phone number", "text"], ["email", "Your email", "text"],
  ];
  for (const [id, label, type] of fields) {
    section.append(el("label", { for: "d-" + id, text: label }), el("input", { type, id: "d-" + id }));
  }
  section.append(el("label", { for: "d-grounds", text: "Why do you disagree with the decision? Write it in your own words." }), el("textarea", { id: "d-grounds", rows: "6" }));
  const button = el("button", { type: "button", text: "Create the draft" });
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
    output.append(el("p", { class: "error", text: answer.error }));
    return;
  }
  const draft = answer.draft;
  output.append(el("h3", { text: "Your draft" }));
  for (const warning of draft.warnings) output.append(el("p", { class: "error", text: warning }));
  const area = el("textarea", { rows: "26", "aria-label": "The draft letter" });
  area.value = draft.text;
  output.append(area);
  const copy = el("button", { type: "button", class: "secondary", text: "Copy the letter" });
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(area.value);
    copy.textContent = "Copied";
  });
  output.append(copy);
  if (draft.placeholders.length) {
    output.append(el("h3", { text: "Still to fill in, in [square brackets]" }));
    output.append(el("ul", {}, ...draft.placeholders.map((item) => el("li", { text: item }))));
  }
  output.append(el("p", { class: "disclaimer", text: draft.notice }));
}

$("analyse").addEventListener("click", () => analyse(null));