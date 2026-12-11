"use strict";

const $ = (id) => document.getElementById(id);
const canvas = $("image-canvas");
const ctx = canvas.getContext("2d");
let state = null;
let sourceImage = null;
let selection = null;
let dragStart = null;
let imageSource = "uploaded_image";
let sampleIndex = 0;
let sampleLabel = null;
let resultId = null;
let busy = false;
let readings = [];
let detectedRegions = [];
const titles = { reader: "Read an image", reviews: "Review history", medicines: "Medicine library" };

function message(text, success = false) {
  const box = $("global-message");
  box.textContent = text;
  box.className = `notice${success ? " success" : ""}`;
  box.hidden = !text;
}

function showView(name) {
  for (const key of Object.keys(titles)) $("view-" + key).hidden = key !== name;
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === name));
  $("page-name").textContent = titles[name];
  window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));

async function api(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request could not be completed.");
  return data;
}

function textCell(row, value) {
  const cell = document.createElement("td");
  cell.textContent = value;
  row.append(cell);
  return cell;
}

function renderState() {
  const { missing_dependencies: missing, records, detection } = state;
  const modelMissing = state.model_available === false;
  $("detection-status").textContent = missing.length || modelMissing ? "Reading setup needed" : detection.mode === "manual" ? "Manual selection" : "Automatic regions available";
  $("detection-detail").textContent = missing.length ? "Follow README.md to install the recognition libraries." : modelMissing ? "Install a local recognition checkpoint using README.md." : "Every medicine reading needs review.";
  $("detection-note").textContent = detection.message;
  $("history-count").textContent = records.length;
  const reviewed = records.filter((record) => record.corrected !== null).length;
  $("review-summary").textContent = `${records.length} readings · ${reviewed} reviewed labels`;
  $("export-labels").hidden = reviewed === 0;
  $("no-reviews").hidden = records.length !== 0;
  $("review-rows").replaceChildren();
  for (const record of records) {
    const row = document.createElement("tr");
    textCell(row, record.result?.status === "matched" ? `Possible: ${record.result.medicine_name}` : "Unreadable / unverified");
    textCell(row, record.corrected ?? "Awaiting review");
    textCell(row, record.source === "handwriting_demo" ? "Handwriting example" : record.source === "typed_demo" ? "Typed practice" : "Image upload");
    textCell(row, new Date(record.created_at).toLocaleString());
    $("review-rows").append(row);
  }
  renderMedicines();
  setBusy(busy);
}

function renderMedicines() {
  if (!state) return;
  const search = $("medicine-search").value.trim().toLocaleLowerCase();
  const names = state.medicines.filter((item) => item.name.toLocaleLowerCase().includes(search));
  $("medicine-grid").replaceChildren();
  $("no-medicines").hidden = names.length !== 0;
  for (const item of names) {
    const card = document.createElement("article"); card.className = "medicine-item";
    const name = document.createElement("h3"); name.textContent = item.name;
    const tag = document.createElement("span"); tag.className = "tag";
    tag.textContent = item.generic_name || "No generic-name mapping available";
    card.append(name, tag); $("medicine-grid").append(card);
  }
}

async function refresh() { state = await api("/api/state"); renderState(); }

function resetResult() {
  resultId = null;
  $("result-empty").hidden = readings.length > 0;
  $("result-content").hidden = true;
  $("confirm-review").checked = false;
  $("save-review").disabled = false;
}

function cropCanvas() {
  const crop = document.createElement("canvas");
  crop.width = selection.w; crop.height = selection.h;
  const context = crop.getContext("2d");
  context.fillStyle = "white"; context.fillRect(0, 0, crop.width, crop.height);
  context.drawImage(sourceImage, selection.x, selection.y, selection.w, selection.h, 0, 0, crop.width, crop.height);
  return crop;
}

function drawSelection() {
  if (!sourceImage || !selection) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "white"; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(sourceImage, 0, 0, canvas.width, canvas.height);
  const sx = canvas.width / sourceImage.width, sy = canvas.height / sourceImage.height;
  const { x, y, w, h } = selection;
  ctx.fillStyle = "rgba(13, 48, 39, 0.25)";
  ctx.fillRect(0, 0, canvas.width, y * sy);
  ctx.fillRect(0, (y + h) * sy, canvas.width, canvas.height - (y + h) * sy);
  ctx.fillRect(0, y * sy, x * sx, h * sy);
  ctx.fillRect((x + w) * sx, y * sy, canvas.width - (x + w) * sx, h * sy);
  ctx.strokeStyle = "#087e73"; ctx.lineWidth = 2;
  ctx.strokeRect(x * sx, y * sy, w * sx, h * sy);
  for (const [field, key] of [["crop-x", "x"], ["crop-y", "y"], ["crop-w", "w"], ["crop-h", "h"]]) $(field).value = selection[key];
  $("crop-preview").src = cropCanvas().toDataURL("image/png");
}

function setImage(image, filename, source) {
  sourceImage = image; imageSource = source;
  readings = []; detectedRegions = [];
  $("medicine-results").replaceChildren(); $("region-list").replaceChildren();
  const scale = Math.min(1, 1000 / image.width);
  canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale);
  selection = { x: 0, y: 0, w: image.width, h: image.height };
  $("upload-zone").hidden = true; $("editor").hidden = false; $("reset-crop").hidden = false;
  $("filename").textContent = filename;
  $("sample-note").hidden = source !== "handwriting_demo";
  $("recognize-button").disabled = false;
  resetResult(); message(""); drawSelection(); setBusy(false);
}

function loadFile(file) {
  if (!file) return; // A cancelled file picker is not an error.
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) return message("Choose a PNG, JPEG or WebP image.");
  if (file.size > 8 * 1024 * 1024) return message("Choose an image smaller than 8 MB.");
  const url = URL.createObjectURL(file);
  const image = new Image();
  image.onload = () => {
    URL.revokeObjectURL(url);
    if (image.width * image.height > 16_000_000) return message("Choose an image with fewer than 16 million pixels.");
    setImage(image, file.name, "uploaded_image");
  };
  image.onerror = () => { URL.revokeObjectURL(url); message("The image could not be opened. Try another file."); };
  image.src = url;
}

$("upload-zone").addEventListener("click", () => $("file-input").click());
$("change-image").addEventListener("click", () => $("file-input").click());
$("file-input").addEventListener("change", (event) => loadFile(event.target.files[0]));
for (const name of ["dragover", "dragleave", "drop"]) $("upload-zone").addEventListener(name, (event) => {
  event.preventDefault();
  $("upload-zone").classList.toggle("dragging", name === "dragover");
  if (name === "drop") {
    if (event.dataTransfer.files.length !== 1) return message("Drop one image at a time.");
    loadFile(event.dataTransfer.files[0]);
  }
});

$("sample-button").addEventListener("click", async () => {
  if (busy) return;
  setBusy(true);
  try {
    const samples = await api("/handwriting.json");
    const sample = samples[sampleIndex % samples.length];
    const image = new Image();
    image.src = "data:image/jpeg;base64," + sample.data;
    await image.decode();
    sampleLabel = sample.name;
    sampleIndex++;
    setImage(image, "RxHandBD · " + sample.file, "handwriting_demo");
    $("sample-button").textContent = "Next handwriting sample";
  } catch (error) {
    message("Could not load the handwriting example. Try uploading a crop.");
  } finally { setBusy(false); }
});

function pointerPosition(event) {
  const box = canvas.getBoundingClientRect();
  return { x: Math.max(0, Math.min(sourceImage.width - 1, Math.round((event.clientX - box.left) / box.width * sourceImage.width))),
    y: Math.max(0, Math.min(sourceImage.height - 1, Math.round((event.clientY - box.top) / box.height * sourceImage.height))) };
}
canvas.addEventListener("pointerdown", (event) => {
  if (!sourceImage || busy) return;
  dragStart = pointerPosition(event); canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", (event) => {
  if (!dragStart) return;
  const point = pointerPosition(event);
  selection = { x: Math.min(point.x, dragStart.x), y: Math.min(point.y, dragStart.y),
    w: Math.max(1, Math.abs(point.x - dragStart.x)), h: Math.max(1, Math.abs(point.y - dragStart.y)) };
  resetResult(); drawSelection();
});
for (const name of ["pointerup", "pointercancel"]) canvas.addEventListener(name, () => { dragStart = null; });
$("reset-crop").addEventListener("click", () => {
  if (!sourceImage || busy) return;
  selection = { x: 0, y: 0, w: sourceImage.width, h: sourceImage.height }; resetResult(); drawSelection();
});
for (const field of ["crop-x", "crop-y", "crop-w", "crop-h"]) $(field).addEventListener("change", () => {
  if (!sourceImage || busy) return;
  const number = (id, fallback) => Number.isFinite($(id).valueAsNumber) ? Math.round($(id).valueAsNumber) : fallback;
  const x = Math.max(0, Math.min(sourceImage.width - 1, number("crop-x", 0)));
  const y = Math.max(0, Math.min(sourceImage.height - 1, number("crop-y", 0)));
  selection = { x, y, w: Math.max(1, Math.min(sourceImage.width - x, number("crop-w", 1))), h: Math.max(1, Math.min(sourceImage.height - y, number("crop-h", 1))) };
  resetResult(); drawSelection();
});

function setBusy(value) {
  busy = value;
  const readerUnavailable = state?.model_available === false || state?.missing_dependencies.length > 0;
  $("recognize-button").disabled = value || !sourceImage || readerUnavailable;
  $("recognize-button").textContent = value ? "Working…" : "Read selected name";
  $("detect-button").disabled = value || !sourceImage || state?.detection.mode !== "automatic_available";
  $("read-all-button").disabled = value || detectedRegions.length === 0 || readerUnavailable;
  for (const id of ["save-review", "review-text", "confirm-review"]) $(id).disabled = value || imageSource === "handwriting_demo";
  for (const id of ["sample-button", "change-image", "reset-crop", "crop-x", "crop-y", "crop-w", "crop-h"]) $(id).disabled = value;
}

function selectReading(result) {
  resultId = result.id;
  if (result.region && sourceImage) { selection = { ...result.region }; drawSelection(); }
  $("active-reading").textContent = result.status === "matched" ? `Review possible match: ${result.medicine_name}` : "This reading is uncertain. Enter a name only if you can verify the image.";
  $("review-text").value = result.status === "matched" ? result.medicine_name : "";
  $("confirm-review").checked = false;
  $("result-empty").hidden = true; $("result-content").hidden = false;
  const demo = result.source === "handwriting_demo";
  $("save-review").disabled = demo || busy;
  $("review-text").disabled = demo || busy; $("confirm-review").disabled = demo || busy;
  $("review-note").textContent = demo ? "Dataset examples are excluded from reviewed labels." : "Reviewed labels do not change the medicine reference database.";
}

function renderReadings() {
  $("medicine-results").replaceChildren();
  const labels = { generic_name: "Generic name", ingredients: "Ingredients", uses: "Uses", dosage: "Reference dosage information", precautions: "Precautions" };
  for (const result of readings) {
    const card = document.createElement("article");
    card.className = `medicine-reading${result.status === "unreadable" ? " uncertain" : ""}`;
    const title = document.createElement("h3");
    title.textContent = result.status === "matched" ? result.medicine_name : "Unreadable — not sure";
    const status = document.createElement("p"); status.className = "reading-status";
    status.textContent = result.status === "matched" ? "Possible medicine · requires visual confirmation" : "No reliable reference match. Select a clearer crop or review manually.";
    card.append(title, status);
    if (result.sampleLabel) {
      const comparison = document.createElement("p");
      comparison.textContent = "Dataset label · " + result.sampleLabel;
      card.append(comparison);
    }
    if (result.status === "matched") {
      const info = result.information;
      if (info) {
        const list = document.createElement("dl");
        for (const [key, label] of Object.entries(labels)) {
          if (!info[key]) continue;
          const term = document.createElement("dt"); term.textContent = label;
          const value = document.createElement("dd"); value.textContent = info[key];
          list.append(term, value);
        }
        card.append(list);
        const provenance = document.createElement("p"); provenance.className = "muted";
        const sources = document.createElement("details");
        const caption = document.createElement("summary");
        caption.textContent = "Reference sources";
        provenance.textContent = info.information_source || info.name_source || "Local database";
        sources.append(caption, provenance);
        card.append(sources);
      } else {
        const missing = document.createElement("p"); missing.textContent = "No information available."; card.append(missing);
      }
    }
    const raw = document.createElement("details");
    const summary = document.createElement("summary"); summary.textContent = "Unverified raw reading";
    const text = document.createElement("p"); text.textContent = result.raw_text || "No text read.";
    raw.append(summary, text); card.append(raw);
    const review = document.createElement("button"); review.className = "text-button";
    review.textContent = "Review this reading"; review.addEventListener("click", () => { if (!busy) selectReading(result); });
    card.append(review); $("medicine-results").append(card);
  }
}

async function readSelection() {
  const encoded = cropCanvas().toDataURL("image/png").split(",")[1];
  const result = await api("/api/recognize", { image: encoded, source: imageSource });
  const reading = { ...result, source: imageSource, region: { ...selection } };
  if (imageSource === "handwriting_demo") {
    reading.sampleLabel = sampleLabel;
    if (reading.medicine_name?.toLowerCase() !== sampleLabel.toLowerCase()) {
      reading.status = "unreadable";
      reading.medicine_name = null;
      reading.information = null;
    }
  }
  readings.push(reading); renderReadings(); selectReading(reading);
}

$("recognize-button").addEventListener("click", async () => {
  if (busy || !sourceImage) return;
  setBusy(true); message("");
  try { await readSelection(); await refresh(); }
  catch (error) { message(error.message); }
  finally { setBusy(false); }
});

$("detect-button").addEventListener("click", async () => {
  if (busy || !sourceImage) return;
  setBusy(true); message("");
  try {
    const page = document.createElement("canvas"); page.width = sourceImage.width; page.height = sourceImage.height;
    const context = page.getContext("2d"); context.fillStyle = "white";
    context.fillRect(0, 0, page.width, page.height); context.drawImage(sourceImage, 0, 0);
    const result = await api("/api/detect", { image: page.toDataURL("image/jpeg", 0.9).split(",")[1] });
    detectedRegions = result.regions; $("region-list").replaceChildren();
    detectedRegions.forEach((region, index) => {
      const button = document.createElement("button"); button.className = "secondary";
      button.textContent = `Region ${index + 1}`;
      button.addEventListener("click", () => { if (!busy) { selection = { ...region }; resetResult(); drawSelection(); } });
      $("region-list").append(button);
    });
    message(result.regions.length ? result.message : `${result.message} Select a region manually if needed.`);
  } catch (error) { message(error.message); }
  finally { setBusy(false); }
});

$("read-all-button").addEventListener("click", async () => {
  if (busy || !detectedRegions.length) return;
  setBusy(true); message("");
  try {
    for (const region of detectedRegions) { selection = { ...region }; drawSelection(); await readSelection(); }
    await refresh();
  } catch (error) { message(error.message); }
  finally { setBusy(false); }
});

$("save-review").addEventListener("click", async () => {
  if (!resultId) return;
  const button = $("save-review"); button.disabled = true;
  try {
    await api("/api/review", { id: resultId, text: $("review-text").value, confirmed: $("confirm-review").checked });
    await refresh(); message("Reviewed label saved. It is ready for export and future training review.", true);
  } catch (error) { message(error.message); }
  finally { button.disabled = false; }
});

$("medicine-search").addEventListener("input", renderMedicines);

refresh().catch((error) => message(`Workspace could not be loaded: ${error.message}. Check that python app.py is running.`));
