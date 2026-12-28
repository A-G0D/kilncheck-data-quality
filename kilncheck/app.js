"use strict";
const demoData = "id,site,score,at\n101,north,0.84,2025-01-01T10:00:00Z\n102,south,0.73,2025-01-01T09:00:00Z\n102,north,1.4,2025-01-01T09:59:00Z\n104,east,,2025-01-01T11:00:00Z\n105,south,ok,2025-01-01T12:00:00Z\n";
const demoRules = "{\n  \"version\": 1,\n  \"fields\": {\n    \"id\": {\"type\": \"integer\", \"min\": 1},\n    \"site\": {\"type\": \"string\", \"enum\": [\"north\", \"south\"]},\n    \"score\": {\"type\": \"number\", \"min\": 0, \"max\": 1},\n    \"at\": {\"type\": \"timestamp\"}\n  },\n  \"unique\": [\"id\"],\n  \"order\": {\"field\": \"at\", \"by\": [\"site\"]}\n}\n";

const el = id => document.getElementById(id);
const data = el("data"), rules = el("contract"), format = el("format");
const delimiter = el("delimiter"), filter = el("filter");
let report, revision = 0, originalData;

function node(tag, text, cls) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

function statusLine(text, cls = "") {
  el("status").textContent = text;
  el("status").className = cls;
}

function invalidate(message) {
  revision++;
  report = null;
  el("results").hidden = true;
  el("save").disabled = true;
  delimiter.hidden = format.value !== "csv";
  statusLine(message || "Changed since last run. Run checks to refresh.");
}

function renderList() {
  const list = el("list");
  list.replaceChildren();
  for (const event of report.examples) {
    if (filter.value && filter.value !== event.code) continue;
    const entry = document.createElement("article");
    const row = node("div", "Row " + event.row);
    row.append(node("b", event.code));
    const field = Array.isArray(event.field) ? event.field.join(", ") : event.field;
    const detail = document.createElement("div");
    const value = event.json_number || event.code === "duplicate" ? event.observed : JSON.stringify(event.observed);
    detail.append(node("strong", field), "  ", node("code", value));
    let review = event.review;
    if (event.prior_row) review += " · row " + event.prior_row;
    if (event.prior_utc) review += " · " + event.prior_utc;
    detail.append(node("p", review));
    entry.append(row, detail);
    list.append(entry);
  }
}

function render() {
  el("results").hidden = false;
  const failed = report.status === "fail";
  statusLine(failed ? "Failed · Review the flagged records" : "Passed · All records meet the contract", report.status);
  const metrics = el("metrics");
  metrics.replaceChildren();
  for (const [label, value] of [["Records", report.rows], ["Flagged", report.rejected],
                               ["Violations", report.violations]]) {
    const stat = node("p", label);
    stat.prepend(node("strong", value.toLocaleString("en")));
    metrics.append(stat);
  }
  const track = el("track");
  track.replaceChildren();
  const bad = Math.round(report.rejected * 40 / report.rows);
  for (let i = 0; i < 40; i++) track.append(node("i", "", i >= 40-bad ? "flag" : ""));
  filter.replaceChildren(new Option("All shown", ""));
  for (const code of new Set(report.examples.map(e => e.code))) filter.add(new Option(code, code));
  filter.disabled = !failed;
  el("note").textContent = report.omitted
    ? "Showing the first 100 findings. Use CLI --issues for all " + report.violations + "."
    : failed ? "Rows count data records, excluding the header. Edit the input and rerun to verify changes."
             : "Save the report to keep the input and contract digests.";
  renderList();
  el("save").disabled = false;
}

async function request(action) {
  invalidate(action === "check" ? "Checking records…" : "Inferring draft…");
  const ticket = revision;
  const body = {data: originalData ?? data.value, contract: rules.value, format: format.value,
                delimiter: delimiter.value === "tab" ? "\t" : delimiter.value};
  try {
    const response = await fetch("/" + action, {method: "POST",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const result = await response.json();
    if (ticket !== revision) return;
    if (!response.ok) throw new Error(result.error || "Unable to process request.");
    if (action === "infer") {
      rules.value = JSON.stringify(result, null, 2);
      statusLine("Draft ready. Review types and add domain or key rules before running.");
    } else {
      report = result;
      render();
    }
  } catch (error) {
    if (ticket === revision) statusLine(error.message, "fail");
  }
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], {type}));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function loadFile(button, input, target) {
  el(button).onclick = () => el(input).click();
  el(input).onchange = async () => {
    const file = el(input).files[0];
    if (!file) return;
    el(input).value = "";
    invalidate("Reading file…");
    const ticket = revision;
    try {
      if (file.size > 1048576) throw new Error("File exceeds 1 MiB. Use the CLI.");
      const decoder = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});
      const text = decoder.decode(await file.arrayBuffer());
      if (ticket !== revision) return;
      target.value = text;
      if (target === data) {
        originalData = text;
        el("filename").textContent = file.name;
        format.value = file.name.toLowerCase().endsWith(".jsonl") ? "jsonl" : "csv";
        delimiter.value = ",";
      }
      invalidate("File loaded. Review the format and contract before running.");
    } catch (error) {
      if (ticket === revision) statusLine("Import failed. Previous contents retained. " + error.message, "fail");
    }
  };
}

function reset() {
  originalData = demoData;
  data.value = demoData;
  rules.value = demoRules;
  format.value = "csv";
  delimiter.value = ",";
  el("filename").textContent = "events.csv";
  request("check");
}

loadFile("choose", "file", data);
loadFile("load", "rules", rules);
for (const field of [rules, delimiter, format]) field.oninput = () => invalidate();
data.oninput = () => { originalData = undefined; invalidate(); };
filter.onchange = renderList;
el("demo").onclick = () => { if (confirm("Replace input and contract with demo data?")) reset(); };
el("run").onclick = () => request("check");
el("infer").onclick = () => {
  if (!rules.value || confirm("Replace the contract with inferred types and nullability?")) request("infer");
};
el("save").onclick = () => download("report.json", JSON.stringify(report, null, 2), "application/json");
el("saveRules").onclick = () => download("contract.json", rules.value, "application/json");
el("saveData").onclick = () => download("batch." + format.value, originalData ?? data.value, "text/plain");
reset();
