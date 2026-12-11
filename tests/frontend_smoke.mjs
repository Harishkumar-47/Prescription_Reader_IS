// Minimal DOM smoke test for the actual frontend's uncertainty and information rendering.
// This does not stand in for a visual browser test.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

class Element {
  constructor(tag = "div") {
    this.tagName = tag;
    this.children = [];
    this.ownText = "";
    this.value = "";
    this.hidden = false;
    this.checked = false;
    this.disabled = false;
    this.classList = { toggle() {} };
    this.events = {};
  }
  set textContent(value) { this.ownText = String(value); this.children = []; }
  get textContent() { return this.ownText + this.children.map((child) => child.textContent).join(""); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; this.ownText = ""; }
  addEventListener(name, callback) { this.events[name] = callback; }
  getContext() { return { clearRect() {}, fillRect() {}, drawImage() {}, strokeRect() {} }; }
  toDataURL() { return "data:image/png;base64,fixture"; }
}

const html = fs.readFileSync("web/index.html", "utf8");
const elements = new Map([...html.matchAll(/id="([^"]+)"/g)].map((match) => [match[1], new Element()]));
let recognitionCalls = 0;
const context = vm.createContext({
  console,
  document: {
    getElementById(id) { assert(elements.has(id), `Missing DOM element ${id}`); return elements.get(id); },
    querySelectorAll() { return []; },
    createElement(tag) { return new Element(tag); },
  },
  window: { scrollTo() {} },
  fetch: async (path) => ({ ok: true, json: async () => path === "/api/detect" ? {
    mode: "automatic", regions: [{ x: 0, y: 0, w: 40, h: 20 }, { x: 0, y: 30, w: 40, h: 20 }], message: "Check detected regions.",
  } : path === "/api/recognize" ? {
    id: String(++recognitionCalls), status: recognitionCalls === 1 ? "matched" : "unreadable",
    medicine_name: recognitionCalls === 1 ? "Ketotab" : null, raw_text: recognitionCalls === 1 ? "Ketotabf" : "zzzz",
    information: null, review_required: true,
  } : {
    missing_dependencies: [], detection: { mode: "manual", message: "Select one name manually." },
    records: [], medicines: [{ name: "Ketotab", generic_name: "", source: "fixture" }],
  } }),
});
vm.runInContext(fs.readFileSync("web/app.js", "utf8"), context);
await new Promise((resolve) => setImmediate(resolve));
assert.equal(elements.get("global-message").textContent, "");
assert.equal(elements.get("detect-button").disabled, true);
elements.get("file-input").events.change({ target: { files: [] } });
assert.equal(elements.get("global-message").textContent, "");

vm.runInContext(`
readings = [
  { id: 'uncertain', status: 'unreadable', raw_text: 'zzzzqqqq', medicine_name: null, information: null, source: 'uploaded_image' },
  { id: 'possible', status: 'matched', raw_text: 'Ketotabf', medicine_name: 'Ketotab', information: null, source: 'uploaded_image' }
];
renderReadings();
selectReading(readings[0]);
`, context);
const cards = elements.get("medicine-results").children;
assert.equal(cards.length, 2);
assert.equal(cards[0].children[0].textContent, "Unreadable — not sure");
assert.equal(elements.get("review-text").value, "");
assert(cards[1].textContent.includes("requires visual confirmation"));
assert(cards[1].textContent.includes("No information available."));
assert(!cards[0].children[0].textContent.includes("zzzz"));

vm.runInContext(`
readings = [{ id: 'stored', status: 'matched', raw_text: 'Ketotab', medicine_name: 'Ketotab',
  information: { uses: 'literal value supplied by local DB', information_source: 'fixture source' }, source: 'uploaded_image' }];
renderReadings();
`, context);
assert(elements.get("medicine-results").textContent.includes("literal value supplied by local DB"));
assert(!elements.get("medicine-results").textContent.includes("Reference dosage information"));
vm.runInContext(`
readings = [];
sourceImage = { width: 100, height: 80 };
canvas.width = 100; canvas.height = 80;
selection = { x: 0, y: 0, w: 100, h: 80 };
state.detection.mode = 'automatic_available';
setBusy(false);
`, context);
await elements.get("detect-button").events.click();
assert.equal(elements.get("region-list").children.length, 2);
assert.equal(elements.get("read-all-button").disabled, false);
await elements.get("read-all-button").events.click();
assert.equal(recognitionCalls, 2);
assert.equal(elements.get("medicine-results").children.length, 2);
assert.equal(elements.get("medicine-results").children[1].children[0].textContent, "Unreadable — not sure");
vm.runInContext(`state.model_available = false; renderState();`,context);
assert.equal(elements.get("recognize-button").disabled,true);
assert.equal(elements.get("read-all-button").disabled,true);
assert.equal(elements.get("detection-status").textContent,"Reading setup needed");
vm.runInContext(`state.model_available = true; state.missing_dependencies = ['torch']; renderState();`,context);
assert.equal(elements.get("recognize-button").disabled,true);
console.log("Frontend smoke checks passed: manual mode, cancellation, uncertainty, database information, detected crops, and multi-region reading.");

recognitionCalls = 0;
vm.runInContext("readings=[]; imageSource='handwriting_demo'; sampleLabel='Ace';",context);
await vm.runInContext("readSelection()",context);
assert(elements.get("medicine-results").textContent.includes("Unreadable"));
assert(elements.get("medicine-results").textContent.includes("Dataset label · Ace"));
assert.equal(elements.get("review-text").value, "");
assert.equal(elements.get("save-review").disabled, true);
