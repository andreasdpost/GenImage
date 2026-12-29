"use strict";

const TOKEN = document.querySelector('meta[name="genimage-token"]').content;
const ALIAS = "[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*";
const ALIAS_FULL = new RegExp(`^${ALIAS}$`);
const SETTING_LINE = /^\s*(?:[-*]\s*)?(aspect[_ ]?ratio|resolution|output[_ ]?format|variants|media[_ ]?type|model|duration|first[_ ]?frame|last[_ ]?frame)\s*:\s*(.*?)\s*$/i;
const SETTING_KEYS = ["media_type", "model", "aspect_ratio", "resolution", "output_format", "duration", "variants", "first_frame", "last_frame"];
const OVERRIDE_KEYS = ["model", "aspect_ratio", "resolution", "variants", "duration", "first_frame", "last_frame"];
const FRAME_KEYS = ["first_frame", "last_frame"];
const IMAGE_SUFFIX = /\.(png|jpe?g|webp)$/i;
const RECENT_KEY = "genimage.recent";

const $ = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
));
const escapeRegex = value => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const clone = value => JSON.parse(JSON.stringify(value));
const normalizeNewlines = text => text.replace(/\r\n?/g, "\n");
const tagOf = reference => reference.tag.trim().replace(/^#/, "");
const tagRegex = () => new RegExp(`(?<![\\w#])#(${ALIAS})`, "g");

let fields = [];
let labels = { first_frame: "Start frame", last_frame: "End frame" };
let doc = null;      // last saved state from the server
let state = null;    // edited state in the browser
let apiKey = false;
let search = "";
let outputNext = 0;
let polling = false;
let runActive = false;
let editorIndex = null;
let editorSnapshot = null;
let dialog = null;

// --- Server ---------------------------------------------------------------

async function api(path, body) {
  const init = { headers: { "X-GenImage-Token": TOKEN } };
  if (body !== undefined) {
    init.method = "POST";
    if (body instanceof Blob) {
      init.body = body;
      init.headers["Content-Type"] = "application/octet-stream";
    } else {
      init.body = JSON.stringify(body);
      init.headers["Content-Type"] = "application/json";
    }
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error("Server not reachable. Is GenImage still running?");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Error ${response.status}`);
  return data;
}

const imageUrl = path => `/api/image?token=${encodeURIComponent(TOKEN)}&path=${encodeURIComponent(path)}`;

// --- Text analysis (mirrors the parser in genimage.scene.parser) ------------

function maskComments(text) {
  return text.replace(/<!--[\s\S]*?-->/g, match => match.replace(/[^\n]/g, " "));
}

function canonicalKey(raw) {
  const normalized = raw.toLowerCase().replace(/[_ ]/g, "");
  return SETTING_KEYS.find(key => key.replace(/_/g, "") === normalized);
}

function settingEntries(text) {
  const lines = text.split("\n");
  const entries = {};
  maskComments(text).split("\n").forEach((line, index) => {
    const match = line.match(SETTING_LINE);
    if (!match) return;
    const key = canonicalKey(match[1]);
    (entries[key] ||= []).push({
      index, value: match[2],
      safe: !lines[index].includes("<!--") && !lines[index].includes("-->"),
    });
  });
  return entries;
}

function getOverride(text, key) {
  const entries = settingEntries(text)[key] || [];
  return {
    value: entries.length ? entries[entries.length - 1].value : "",
    editable: entries.length === 0 || (entries.length === 1 && entries[0].safe),
  };
}

function setOverride(text, key, value) {
  const entries = settingEntries(text)[key] || [];
  const lines = text.split("\n");
  value = value.trim();
  if (entries.length === 1) {
    if (value) lines[entries[0].index] = `${key}: ${value}`;
    else lines.splice(entries[0].index, 1);
  } else if (value) {
    lines.unshift(`${key}: ${value}`);
  }
  return lines.join("\n");
}

function usedTags(text) {
  const tags = [];
  for (const match of maskComments(text).matchAll(tagRegex())) {
    const tag = match[1].toLowerCase();
    if (!tags.includes(tag)) tags.push(tag);
  }
  return tags;
}

function referenceByTag(tag) {
  return state.references.find(reference => tagOf(reference).toLowerCase() === tag);
}

function promptPreview(text) {
  return maskComments(text).split("\n")
    .filter(line => !SETTING_LINE.test(line))
    .map(line => line.trim()).filter(Boolean).join(" ");
}

function highlightTags(text) {
  return esc(text).replace(tagRegex(), '<span class="tag">#$1</span>');
}

function settingLabel(key, value) {
  if (key === "variants") return `×${value}`;
  if (key === "duration") return `${value} s`;
  if (key === "first_frame") return `Start #${value.replace(/^#/, "")}`;
  if (key === "last_frame") return `End #${value.replace(/^#/, "")}`;
  if (key === "media_type") return value === "video" ? "🎬 video" : value === "image" ? "🖼 image" : value;
  return value;
}

// --- Rendering --------------------------------------------------------------

function thumb(path, cls) {
  if (!path || !path.trim()) return `<div class="${cls} ph"><big>⚠</big>no image</div>`;
  return `<img class="${cls}" data-thumb src="${esc(imageUrl(path))}" alt="" loading="lazy" draggable="false">`;
}

document.addEventListener("error", event => {
  const image = event.target;
  if (image.tagName !== "IMG" || !("thumb" in image.dataset)) return;
  const placeholder = document.createElement("div");
  placeholder.className = `${image.className} ph`;
  placeholder.title = "File not found";
  placeholder.innerHTML = image.classList.contains("avatar") ? "⚠" : "<big>⚠</big>File missing";
  image.replaceWith(placeholder);
}, true);

function isDirty() {
  return !!doc && JSON.stringify(state) !== JSON.stringify(doc);
}

function activeCount() {
  return state ? state.prompts.filter(prompt => prompt.active).length : 0;
}

function setDocument(document_) {
  doc = document_;
  state = document_ ? clone(document_) : null;
  if (document_) remember(document_.path, document_.name);
  renderAll();
}

function renderAll() {
  const has = !!state;
  $("main").hidden = !has;
  $("empty").hidden = has;
  document.querySelectorAll("[data-doc]").forEach(button => { button.disabled = !has; });
  $("scene-name").disabled = !has;
  if (!has) {
    $("scene-name").value = "";
    $("scene-path").textContent = "No scene open";
    renderRecent($("empty-recent"));
  } else {
    if (document.activeElement !== $("scene-name")) $("scene-name").value = state.name;
    $("scene-path").textContent = state.path;
    $("scene-path").title = state.path;
    renderSidebar();
    renderList();
  }
  renderHeader();
}

function renderHeader() {
  const dirty = isDirty();
  $("dirty").hidden = !dirty;
  document.title = state ? `${dirty ? "● " : ""}${state.name} – GenImage` : "GenImage";
  $("generate-button").textContent = state ? `▶ Generate (${activeCount()})` : "▶ Generate";
  const chip = $("api-key");
  chip.className = `chip ${apiKey ? "ok" : "missing"}`;
  chip.textContent = apiKey ? "API key ✓" : "No API key";
  chip.title = apiKey
    ? "KIE_API_KEY is set."
    : "KIE_API_KEY is not set. Check works, Generate does not.\nSet the key in the CMD window before starting.";
}

function renderSidebar() {
  $("style-card").innerHTML = state.style.trim()
    ? esc(state.style)
    : '<span class="muted">No style – click to edit</span>';
  const chips = SETTING_KEYS
    .filter(key => state.settings[key])
    .map(key => `<span class="chip" title="${esc(labels[key] || key)}">${esc(settingLabel(key, state.settings[key]))}</span>`);
  $("settings-chips").innerHTML = chips.join("") || '<span class="muted">Defaults – click to change</span>';

  $("reference-count").textContent = state.references.length || "";
  $("refs").innerHTML = state.references.map((reference, index) => {
    const tag = tagOf(reference);
    const uses = state.prompts.filter(prompt => usedTags(prompt.text).includes(tag.toLowerCase())).length;
    return `<div class="ref" data-ref="${index}" title="${esc(reference.path)}">
      ${thumb(reference.path, "thumb")}
      <span class="uses" title="Used in ${uses} prompt(s)">${uses}×</span>
      <div class="actions">
        <button data-ref-edit="${index}" title="Edit">✎</button>
        <button data-ref-delete="${index}" title="Delete">✕</button>
      </div>
      <div class="label"><b>#${esc(tag)}</b><span>${esc(reference.description || "")}</span></div>
    </div>`;
  }).join("") + '<div class="drop" id="ref-drop" title="Select an image or drag it here"><big>＋</big>Drag image here<br>or click</div>';
}

function renderList() {
  const query = search.trim().toLowerCase();
  const rows = state.prompts.map((prompt, index) => {
    if (query && !`${prompt.title}\n${prompt.text}`.toLowerCase().includes(query)) return "";
    const entries = settingEntries(prompt.text);
    const chips = SETTING_KEYS.filter(key => entries[key]).map(key => {
      const value = entries[key][entries[key].length - 1].value;
      return `<span class="chip override" title="${esc(labels[key] || key)}">${esc(settingLabel(key, value))}</span>`;
    });
    const avatars = [];
    for (const tag of usedTags(prompt.text)) {
      const reference = referenceByTag(tag);
      if (reference) avatars.push(thumb(reference.path, "avatar").replace("<img", `<img title="#${esc(tag)}"`));
      else chips.push(`<span class="chip missing" title="Unknown reference">#${esc(tag)}?</span>`);
    }
    const preview = promptPreview(prompt.text);
    return `<div class="prompt ${prompt.active ? "" : "off"} ${prompt.original === null ? "new" : ""}" data-prompt="${index}">
      <span class="num">${index + 1}</span>
      <button class="switch ${prompt.active ? "on" : ""}" data-toggle="${index}" title="${prompt.active ? "Active" : "Disabled"}"></button>
      <div class="body">
        <div class="title">${esc(prompt.title || "(untitled)")}</div>
        <div class="preview">${preview ? highlightTags(preview) : "<i>no text</i>"}</div>
      </div>
      <div class="meta">${chips.join("")}<div class="avatars">${avatars.join("")}</div></div>
      <div class="row-actions">
        <button class="ghost" data-duplicate="${index}" title="Duplicate">⧉</button>
        <button class="ghost" data-delete="${index}" title="Delete">🗑</button>
      </div>
    </div>`;
  }).join("");
  $("prompt-list").innerHTML = rows || '<div class="no-results">No matches</div>';
  $("prompt-count").textContent = `${state.prompts.length} prompts · ${activeCount()} active`;
}

function renderRecent(container) {
  const recent = loadRecent();
  container.innerHTML = recent.length ? '<h3 class="muted small-text">RECENTLY OPENED</h3>' + recent.map(item =>
    `<button class="recent-item" data-recent="${esc(item.path)}" title="${esc(item.path)}"><b>${esc(item.name)}</b><small>${esc(item.path)}</small></button>`
  ).join("") : "";
}

function loadRecent() {
  try {
    const recent = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(recent) ? recent : [];
  } catch {
    return [];
  }
}

function remember(path, name) {
  const recent = loadRecent().filter(item => item.path !== path);
  recent.unshift({ path, name });
  localStorage.setItem(RECENT_KEY, JSON.stringify(recent.slice(0, 8)));
}

// --- Messages and dialogs ----------------------------------------------------

function toast(message, error = false) {
  const element = document.createElement("div");
  element.className = `toast ${error ? "error" : ""}`;
  element.textContent = message;
  $("toasts").append(element);
  setTimeout(() => element.remove(), error ? 9000 : 3500);
}
const toastError = message => toast(message, true);

function element(html) {
  const template = document.createElement("template");
  template.innerHTML = html.trim();
  return template.content.firstElementChild;
}

function showDialog({ title, body, buttons, wide = false, form = false, validate = null }) {
  if (dialog) closeDialog(null);
  return new Promise(resolve => {
    dialog = { resolve, validate };
    $("dialog-title").textContent = title;
    const container = $("dialog-body");
    container.className = form ? "form" : "";
    container.innerHTML = "";
    if (typeof body === "string") container.textContent = body;
    else container.append(body);
    document.querySelector(".dialog").classList.toggle("wide", wide);
    $("dialog-buttons").innerHTML = "";
    buttons.forEach(button => {
      const node = document.createElement("button");
      node.textContent = button.label;
      if (button.primary) node.className = "primary";
      if (button.danger) node.className = "danger";
      if (button.left) node.style.marginRight = "auto";
      node.addEventListener("click", () => {
        if (button.value && dialog.validate && !dialog.validate(button.value)) return;
        closeDialog(button.value);
      });
      $("dialog-buttons").append(node);
    });
    $("dialog-overlay").classList.add("show");
    const focus = container.querySelector("input, textarea, select") || $("dialog-buttons").querySelector(".primary");
    if (focus) setTimeout(() => focus.focus(), 0);
  });
}

function closeDialog(value) {
  if (!dialog) return;
  const { resolve } = dialog;
  dialog = null;
  $("dialog-overlay").classList.remove("show");
  resolve(value);
}

async function ask(title, message, okLabel = "OK", danger = false) {
  const value = await showDialog({
    title, body: message,
    buttons: [{ label: "Cancel", value: null }, { label: okLabel, value: "ok", primary: !danger, danger }],
  });
  return value === "ok";
}

async function confirmDiscard() {
  if (!isDirty()) return true;
  const value = await showDialog({
    title: "Unsaved changes", body: "Save changes first?",
    buttons: [
      { label: "Cancel", value: null },
      { label: "Discard", value: "discard", danger: true },
      { label: "Save", value: "save", primary: true },
    ],
  });
  if (value === "save") return save();
  return value === "discard";
}

// --- File actions -------------------------------------------------------------

async function openPath(path) {
  try {
    const result = await api("/api/open", { path });
    if (!result.cancelled) {
      setDocument(result.document);
      toast(`Opened: ${result.document.name}`);
    }
  } catch (error) {
    toastError(error.message);
  }
}

async function openScene() {
  if (!(await confirmDiscard())) return;
  const body = element(`<div>
    <label>Path to scene file
      <div class="path-row">
        <input id="open-path" placeholder="e.g. F:\\scenes\\my-scene.md" spellcheck="false">
        <button type="button" id="open-browse">Browse …</button>
      </div>
    </label>
    <div class="recent" id="open-recent"></div>
  </div>`);
  renderRecent(body.querySelector("#open-recent"));
  body.querySelector("#open-browse").addEventListener("click", () => closeDialog("browse"));
  const value = await showDialog({
    title: "Open scene", body, form: true,
    buttons: [{ label: "Cancel", value: null }, { label: "Open", value: "open", primary: true }],
    validate: () => !!body.querySelector("#open-path").value.trim() || (toastError("Please enter a path."), false),
  });
  if (value === "browse") await openPath("");
  else if (value === "open") await openPath(body.querySelector("#open-path").value.trim().replace(/^"|"$/g, ""));
}

async function save(saveAs = false) {
  if (!state) return false;
  try {
    const result = await api("/api/save", {
      name: state.name, style: state.style, settings: state.settings,
      references: state.references, prompts: state.prompts, save_as: saveAs,
    });
    if (result.cancelled) return false;
    setDocument(result.document);
    toast("Saved");
    return true;
  } catch (error) {
    toastError(error.message);
    return false;
  }
}

async function reload() {
  if (isDirty() && !(await ask("Reload", "Unsaved changes will be lost.\nReload file from disk?", "Reload", true))) return;
  try {
    setDocument((await api("/api/reload", {})).document);
    toast("Reloaded");
  } catch (error) {
    toastError(error.message);
  }
}

// --- CLI runs -------------------------------------------------------------------

async function run(mode) {
  if (!state) return;
  if (runActive) return toastError("Please wait until the running command has finished.");
  if (mode === "generate" && !(await ask(
    "Confirm costs",
    `Generating ${activeCount()} active prompt(s) may consume credits.\n`
    + "Use “Check” or “Prices” first to review the costs.\n\nStart now?",
    "▶ Generate now",
  ))) return;
  if (isDirty()) {
    if (!(await ask("Save", "Save changes before the run?", "Save"))) return;
    if (!(await save())) return;
  }
  try {
    let result = await api("/api/run", { mode });
    if (result.confirm) {
      if (!(await ask("Overwrite TXT file", result.confirm, "Overwrite", true))) return;
      result = await api("/api/run", { mode, overwrite: true });
    }
    $("console").classList.add("open");
    pollOutput(true);
  } catch (error) {
    toastError(error.message);
  }
}

async function pollOutput(started = false) {
  if (polling) return;
  polling = true;
  try {
    for (;;) {
      const status = await api(`/api/output?since=${outputNext}`);
      appendOutput(status.lines);
      outputNext = status.next;
      updateRunStatus(status);
      if (!status.running) {
        if (started) {
          if (status.exit_code === 0) toast(`${status.title} completed`);
          else toastError(`${status.title} failed (exit code ${status.exit_code})`);
        }
        break;
      }
      await sleep(400);
    }
  } catch (error) {
    toastError(error.message);
  } finally {
    polling = false;
  }
}

function appendOutput(lines) {
  if (!lines.length) return;
  const output = $("output");
  const atBottom = output.scrollHeight - output.scrollTop - output.clientHeight < 30;
  output.textContent = (output.textContent + lines.join("")).slice(-300000);
  if (atBottom) output.scrollTop = output.scrollHeight;
}

function updateRunStatus(status) {
  runActive = status.running;
  const dot = $("run-dot");
  if (status.running) {
    dot.className = "dot running";
    $("run-status").textContent = `${status.title} running …`;
  } else if (status.title) {
    dot.className = `dot ${status.exit_code === 0 ? "ok" : "error"}`;
    $("run-status").textContent = `Last run: ${status.title} – ${status.exit_code === 0 ? "OK" : `Error (exit code ${status.exit_code})`}`;
  } else {
    dot.className = "dot";
    $("run-status").textContent = "Ready";
  }
}

// --- Style and settings ----------------------------------------------------------

async function editStyle() {
  const body = element('<textarea class="big" spellcheck="false" placeholder="Style description for all prompts"></textarea>');
  body.value = state.style;
  const initial = body.value;
  if (await showDialog({
    title: "Style", body, wide: true,
    buttons: [{ label: "Cancel", value: null }, { label: "Apply", value: "ok", primary: true }],
  }) !== "ok") return;
  if (body.value !== initial) state.style = body.value;
  renderAll();
}

function selectHtml(id, options, value, emptyLabel) {
  const values = value && !options.includes(value) ? [...options, value] : options;
  return `<select id="${id}"><option value="">${esc(emptyLabel)}</option>${
    values.map(option => `<option ${option === value ? "selected" : ""}>${esc(option)}</option>`).join("")
  }</select>`;
}

async function editSettings() {
  const body = element(`<div class="grid2">${fields.map(field => `<label>${esc(field.label)}${
    field.values.length
      ? selectHtml(`set-${field.key}`, field.values, state.settings[field.key] || "", "– Default –")
      : `<input id="set-${field.key}" value="${esc(state.settings[field.key] || "")}" placeholder="Default">`
  }</label>`).join("")}</div>`);
  if (await showDialog({
    title: "Scene settings", body, form: true,
    buttons: [{ label: "Cancel", value: null }, { label: "Apply", value: "ok", primary: true }],
  }) !== "ok") return;
  for (const field of fields) state.settings[field.key] = body.querySelector(`#set-${field.key}`).value.trim();
  renderAll();
}

// --- References -------------------------------------------------------------------

function uniqueTag(base) {
  let tag = base.replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^[^A-Za-z]+/, "")
    .replace(/-+(?=-|$)/g, "").replace(/-(?=_)/g, "").slice(0, 30) || "image";
  if (!ALIAS_FULL.test(tag)) tag = "image";
  const taken = new Set(state.references.map(reference => tagOf(reference).toLowerCase()));
  let candidate = tag;
  for (let number = 2; taken.has(candidate.toLowerCase()); number++) candidate = `${tag}${number}`;
  return candidate;
}

async function uploadFile(file) {
  if (!IMAGE_SUFFIX.test(file.name)) throw new Error(`${file.name}: only PNG, JPG and WebP are supported.`);
  return (await api(`/api/upload?name=${encodeURIComponent(file.name)}`, file)).path;
}

async function addReferences(files) {
  let added = 0;
  for (const file of files) {
    try {
      const path = await uploadFile(file);
      state.references.push({ tag: uniqueTag(file.name), path, description: "", original: null });
      added++;
    } catch (error) {
      toastError(error.message);
    }
  }
  renderAll();
  if (added === 1) await editReference(state.references.length - 1, true);
  else if (added) toast(`${added} references added`);
}

async function browseReference() {
  try {
    const result = await api("/api/browse-image", {});
    if (result.cancelled) return;
    const name = result.path.split(/[\\/]/).pop();
    state.references.push({ tag: uniqueTag(name), path: result.path, description: "", original: null });
    renderAll();
    await editReference(state.references.length - 1, true);
  } catch (error) {
    toastError(error.message);
  }
}

function promptsUsing(tag) {
  return state.prompts.filter(prompt => usedTags(prompt.text).includes(tag.toLowerCase()));
}

async function editReference(index, isNew = false) {
  const reference = state.references[index];
  const body = element(`<div class="ref-dialog">
    <div class="preview" id="ref-preview" title="Drag a new image here">${thumb(reference.path, "thumb")}</div>
    <div class="form" style="display:flex;flex-direction:column;gap:10px">
      <label>Tag (used as #tag in prompts)<input id="ref-tag" value="${esc(tagOf(reference))}" spellcheck="false"></label>
      <label>Description / alias (replaces the tag in the sent prompt)<input id="ref-description" value="${esc(reference.description)}"></label>
      <label>File<div class="path-row"><input id="ref-path" value="${esc(reference.path)}" spellcheck="false"><button type="button" id="ref-browse">Browse …</button></div></label>
      <p class="hint">Tip: dragging an image onto the preview replaces the file.</p>
    </div>
  </div>`);
  const preview = body.querySelector("#ref-preview");
  const pathInput = body.querySelector("#ref-path");
  const updatePreview = () => { preview.innerHTML = thumb(pathInput.value, "thumb"); };
  pathInput.addEventListener("change", updatePreview);
  body.querySelector("#ref-browse").addEventListener("click", async () => {
    try {
      const result = await api("/api/browse-image", {});
      if (!result.cancelled) { pathInput.value = result.path; updatePreview(); }
    } catch (error) {
      toastError(error.message);
    }
  });
  preview.addEventListener("dragover", event => { event.preventDefault(); preview.classList.add("drag"); });
  preview.addEventListener("dragleave", () => preview.classList.remove("drag"));
  preview.addEventListener("drop", async event => {
    event.preventDefault();
    event.stopPropagation();
    preview.classList.remove("drag");
    const file = event.dataTransfer.files[0];
    if (!file) return;
    try {
      pathInput.value = await uploadFile(file);
      updatePreview();
    } catch (error) {
      toastError(error.message);
    }
  });
  const oldTag = tagOf(reference);
  const value = await showDialog({
    title: isNew ? "New reference" : `Reference #${oldTag}`, body, form: true,
    buttons: [
      ...(isNew ? [] : [{ label: "Delete", value: "delete", danger: true, left: true }]),
      { label: "Cancel", value: null },
      { label: "Apply", value: "ok", primary: true },
    ],
    validate: action => {
      if (action !== "ok") return true;
      const tag = body.querySelector("#ref-tag").value.trim().replace(/^#/, "");
      if (!ALIAS_FULL.test(tag)) return toastError("Tag: must start with a letter, followed by letters, digits, _ or -."), false;
      if (state.references.some((other, i) => i !== index && tagOf(other).toLowerCase() === tag.toLowerCase())) {
        return toastError(`Tag #${tag} is already in use.`), false;
      }
      if (!pathInput.value.trim() || /[|"'\r\n]/.test(pathInput.value)) return toastError("Please specify a valid image file."), false;
      if (/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(pathInput.value.trim())) return toastError("Please specify a local file path instead of a URL."), false;
      return true;
    },
  });
  if (value === "delete") return deleteReference(index);
  if (value !== "ok") {
    if (isNew) { state.references.splice(index, 1); renderAll(); }
    return;
  }
  const newTag = body.querySelector("#ref-tag").value.trim().replace(/^#/, "");
  const update = {
    tag: newTag, path: pathInput.value.trim(), description: body.querySelector("#ref-description").value.trim(),
  };
  for (const key of Object.keys(update)) {
    const before = key === "tag" ? oldTag : reference[key];
    if (update[key] !== before) reference[key] = update[key];
  }
  if (!isNew && oldTag && newTag !== oldTag) {
    const users = promptsUsing(oldTag);
    if (users.length && await ask("Rename tag", `#${oldTag} is used in ${users.length} prompt(s).\nRename it to #${newTag} there as well?`, "Rename")) {
      const pattern = new RegExp(`(?<![\\w#])#${escapeRegex(oldTag)}(?![A-Za-z0-9_]|-[A-Za-z0-9_])`, "gi");
      users.forEach(prompt => { prompt.text = prompt.text.replace(pattern, `#${newTag}`); });
      for (const key of FRAME_KEYS) {
        const frame = state.settings[key] || "";
        if (frame.replace(/^#/, "").toLowerCase() === oldTag.toLowerCase()) state.settings[key] = `#${newTag}`;
      }
    }
  }
  renderAll();
}

async function deleteReference(index) {
  const tag = tagOf(state.references[index]);
  const users = promptsUsing(tag).length;
  const message = users
    ? `#${tag} is still used in ${users} prompt(s). Those usages remain in the text.\n\nRemove the reference anyway?`
    : `Remove reference #${tag}? The image file itself is not deleted.`;
  if (!(await ask("Delete reference", message, "Delete", true))) return;
  state.references.splice(index, 1);
  renderAll();
}

async function replaceReferenceImage(index, file) {
  try {
    state.references[index].path = await uploadFile(file);
    renderAll();
    toast(`Image for #${tagOf(state.references[index])} replaced`);
  } catch (error) {
    toastError(error.message);
  }
}

// --- Prompts -----------------------------------------------------------------------

function addPrompt() {
  state.prompts.push({ title: `Prompt ${state.prompts.length + 1}`, text: "", active: true, original: null });
  renderAll();
  openEditor(state.prompts.length - 1);
  $("editor-title").select();
}

function duplicatePrompt(index) {
  const source = state.prompts[index];
  state.prompts.push({ title: `${source.title} (copy)`, text: source.text, active: source.active, original: null });
  renderAll();
  toast("Copy added at the end of the list");
  return state.prompts.length - 1;
}

async function deletePrompt(index) {
  if (state.prompts.length === 1) return toastError("At least one prompt must remain."), false;
  const title = state.prompts[index].title || "(untitled)";
  if (!(await ask("Delete prompt", `Delete “${title}”?\nSaving will change the numbers of the following prompts.`, "Delete", true))) return false;
  state.prompts.splice(index, 1);
  renderAll();
  return true;
}

function toggleAll() {
  const enable = !state.prompts.every(prompt => prompt.active);
  state.prompts.forEach(prompt => { prompt.active = enable; });
  renderAll();
}

// --- Prompt editor -------------------------------------------------------------------

function editorValues() {
  return {
    title: $("editor-title").value,
    text: $("editor-text").value,
    active: $("editor-active").classList.contains("on"),
  };
}

function editorChanged() {
  return JSON.stringify(editorValues()) !== JSON.stringify(editorSnapshot);
}

function openEditor(index) {
  editorIndex = index;
  const prompt = state.prompts[index];
  $("editor-number").textContent = `#${index + 1} / ${state.prompts.length}`;
  $("editor-title").value = prompt.title;
  $("editor-text").value = normalizeNewlines(prompt.text);
  $("editor-active").classList.toggle("on", prompt.active);
  editorSnapshot = editorValues();
  renderOverrides();
  updateEditorSide();
  $("editor-overlay").classList.add("show");
  const text = $("editor-text");
  text.focus();
  text.setSelectionRange(text.value.length, text.value.length);
  text.scrollTop = 0;
}

function applyEditor() {
  if (editorIndex === null) return true;
  const values = editorValues();
  if (!values.title.trim()) return toastError("Please enter a title."), false;
  const prompt = state.prompts[editorIndex];
  if (values.title !== editorSnapshot.title) prompt.title = values.title;
  if (values.text !== editorSnapshot.text) prompt.text = values.text;
  prompt.active = values.active;
  editorSnapshot = values;
  renderAll();
  return true;
}

async function closeEditor(force = false) {
  if (editorIndex === null) return;
  if (!force && editorChanged() && !(await ask("Discard changes?", "The changes to this prompt have not been applied yet.", "Discard", true))) return;
  const prompt = state.prompts[editorIndex];
  if (prompt && prompt.original === null && !prompt.text.trim()) state.prompts.splice(editorIndex, 1);
  editorIndex = null;
  $("editor-overlay").classList.remove("show");
  renderAll();
}

function stepEditor(delta) {
  if (!applyEditor()) return;
  const count = state.prompts.length;
  openEditor((editorIndex + delta + count) % count);
}

function renderOverrides() {
  const fieldMap = Object.fromEntries(fields.map(field => [field.key, field]));
  $("editor-overrides").innerHTML = OVERRIDE_KEYS.map(key => {
    const field = fieldMap[key];
    const label = labels[key] || key;
    const wide = key === "model" ? "wide" : "";
    if (FRAME_KEYS.includes(key)) return `<label class="${wide}">${esc(label)}<select data-override="${key}"></select></label>`;
    if (field && field.values.length) return `<label class="${wide}">${esc(label)}<select data-override="${key}"></select></label>`;
    return `<label class="${wide}">${esc(label)}<input data-override="${key}" placeholder="Default"></label>`;
  }).join("");
}

function updateEditorSide() {
  const text = $("editor-text").value;
  const tags = usedTags(text);
  $("editor-picks").innerHTML = state.references.length ? state.references.map((reference, index) => {
    const tag = tagOf(reference);
    return `<div class="pick ${tags.includes(tag.toLowerCase()) ? "used" : ""}" data-pick="${index}" title="Insert #${esc(tag)}">
      ${thumb(reference.path, "thumb")}
      <div><span class="tag">#${esc(tag)}</span><small>${esc(reference.description || "")}</small></div>
    </div>`;
  }).join("") : '<p class="hint">No references yet. Drag images into the gallery on the left.</p>';

  const fieldMap = Object.fromEntries(fields.map(field => [field.key, field]));
  const sceneValue = key => state.settings[key] || "";
  document.querySelectorAll("[data-override]").forEach(input => {
    const key = input.dataset.override;
    const { value, editable } = getOverride(text, key);
    input.disabled = !editable;
    input.title = editable ? "" : "Present multiple times or with a comment – please edit directly in the text.";
    if (document.activeElement === input) return;
    if (input.tagName === "SELECT") {
      const isFrame = FRAME_KEYS.includes(key);
      const options = isFrame ? state.references.map(tagOf) : fieldMap[key].values;
      const current = isFrame ? value.replace(/^#/, "") : value;
      const fallback = sceneValue(key) ? `Scene (${isFrame ? sceneValue(key) : sceneValue(key)})` : (isFrame ? "– none –" : "Default");
      input.innerHTML = selectHtml("", options, current, fallback).replace(/^<select id="">|<\/select>$/g, "");
      input.value = current;
    } else {
      input.value = value;
      input.placeholder = sceneValue(key) ? `Scene (${sceneValue(key)})` : "Default";
    }
  });

  const unknown = tags.filter(tag => !referenceByTag(tag));
  $("editor-warning").textContent = unknown.length ? `⚠ Unknown reference: ${unknown.map(tag => `#${tag}`).join(", ")}` : "";
  $("editor-chars").textContent = `${promptPreview(text).length} characters`;
}

function insertTag(index) {
  const textarea = $("editor-text");
  const tag = `#${tagOf(state.references[index])}`;
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const before = textarea.value.slice(0, start);
  const after = textarea.value.slice(end);
  const insert = (/[\w#]$/.test(before) ? " " : "") + tag + (/^[\w]/.test(after) ? " " : "");
  textarea.setRangeText(insert, start, end, "end");
  textarea.focus();
  updateEditorSide();
}

async function saveFromEditor() {
  if (!applyEditor()) return;
  const index = editorIndex;
  const textarea = $("editor-text");
  const cursor = [textarea.selectionStart, textarea.selectionEnd, textarea.scrollTop];
  if (!(await save())) return;
  if (index < state.prompts.length) {
    openEditor(index);
    textarea.setSelectionRange(cursor[0], cursor[1]);
    textarea.scrollTop = cursor[2];
  }
}

// --- Events ------------------------------------------------------------------------

const actions = {
  "open": openScene,
  "reload": reload,
  "save": () => save(false),
  "save-as": () => save(true),
  "check": () => run("check"),
  "prices": () => run("prices"),
  "txt": () => run("txt"),
  "generate": () => run("generate"),
  "edit-style": editStyle,
  "edit-settings": editSettings,
  "toggle-all": toggleAll,
  "add-prompt": addPrompt,
  "toggle-console": () => $("console").classList.toggle("open"),
  "clear-console": () => { $("output").textContent = ""; },
  "editor-prev": () => stepEditor(-1),
  "editor-next": () => stepEditor(1),
  "editor-close": () => closeEditor(),
  "editor-apply": () => { if (applyEditor()) closeEditor(true); },
  "editor-duplicate": () => { if (applyEditor()) openEditor(duplicatePrompt(editorIndex)); },
  "editor-delete": async () => {
    const index = editorIndex;
    if (await deletePrompt(index)) { editorIndex = null; $("editor-overlay").classList.remove("show"); }
  },
};

document.addEventListener("click", event => {
  const target = event.target.closest(
    "[data-action],[data-toggle],[data-duplicate],[data-delete],[data-ref-edit],[data-ref-delete],[data-ref],#ref-drop,[data-pick],[data-recent],[data-prompt]"
  );
  if (!target || target.disabled) return;
  const data = target.dataset;
  if (data.action) {
    if (target.closest(".bar") && data.action === "clear-console") event.stopPropagation();
    actions[data.action]?.();
  } else if (data.toggle !== undefined) {
    const prompt = state.prompts[+data.toggle];
    prompt.active = !prompt.active;
    renderAll();
  } else if (data.duplicate !== undefined) {
    duplicatePrompt(+data.duplicate);
  } else if (data.delete !== undefined) {
    deletePrompt(+data.delete);
  } else if (data.refEdit !== undefined || data.ref !== undefined) {
    editReference(+(data.refEdit ?? data.ref));
  } else if (data.refDelete !== undefined) {
    deleteReference(+data.refDelete);
  } else if (target.id === "ref-drop") {
    browseReference();
  } else if (data.pick !== undefined) {
    insertTag(+data.pick);
  } else if (data.recent !== undefined) {
    const path = data.recent;
    if (dialog) closeDialog(null);
    openPath(path);
  } else if (data.prompt !== undefined) {
    openEditor(+data.prompt);
  }
});

$("editor-active").addEventListener("click", () => $("editor-active").classList.toggle("on"));
$("editor-text").addEventListener("input", updateEditorSide);
$("editor-overrides").addEventListener("change", event => {
  const input = event.target.closest("[data-override]");
  if (!input) return;
  const key = input.dataset.override;
  let value = input.value.trim();
  if (FRAME_KEYS.includes(key) && value) value = `#${value}`;
  $("editor-text").value = setOverride($("editor-text").value, key, value);
  input.blur();
  updateEditorSide();
});
$("editor-overlay").addEventListener("mousedown", event => {
  if (event.target === $("editor-overlay")) closeEditor();
});
$("scene-name").addEventListener("input", event => {
  state.name = event.target.value;
  renderHeader();
});
$("search").addEventListener("input", event => {
  search = event.target.value;
  renderList();
});

document.addEventListener("keydown", event => {
  if (dialog) {
    if (event.key === "Escape") { event.preventDefault(); closeDialog(null); }
    if (event.key === "Enter" && event.target.tagName === "INPUT") {
      event.preventDefault();
      $("dialog-buttons").querySelector(".primary")?.click();
    }
    return;
  }
  const editorOpen = editorIndex !== null;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    if (!state) return;
    if (editorOpen) saveFromEditor();
    else save();
  } else if (editorOpen && event.key === "Escape") {
    event.preventDefault();
    closeEditor();
  } else if (editorOpen && event.altKey && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
    event.preventDefault();
    stepEditor(event.key === "ArrowLeft" ? -1 : 1);
  }
});

// Never open dropped files in the browser; accept them only in the reference gallery.
const hasFiles = event => [...(event.dataTransfer?.types || [])].includes("Files");
window.addEventListener("dragover", event => { if (hasFiles(event)) event.preventDefault(); });
window.addEventListener("drop", event => { if (hasFiles(event)) event.preventDefault(); });

const aside = document.querySelector("aside");
let dragTarget = null;
function setDragTarget(target) {
  if (dragTarget === target) return;
  dragTarget?.classList.remove("drag");
  dragTarget = target;
  dragTarget?.classList.add("drag");
}
aside.addEventListener("dragover", event => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  setDragTarget(event.target.closest(".ref[data-ref]") || aside);
});
aside.addEventListener("dragleave", event => {
  if (!aside.contains(event.relatedTarget)) setDragTarget(null);
});
aside.addEventListener("drop", event => {
  if (!hasFiles(event) || !state) return;
  event.preventDefault();
  setDragTarget(null);
  const files = [...event.dataTransfer.files];
  const card = event.target.closest(".ref[data-ref]");
  if (card && files.length === 1) replaceReferenceImage(+card.dataset.ref, files[0]);
  else addReferences(files);
});

window.addEventListener("beforeunload", event => {
  if (isDirty() || (editorIndex !== null && editorChanged())) {
    event.preventDefault();
    event.returnValue = "";
  }
});

(async function start() {
  try {
    const initial = await api("/api/state");
    fields = initial.fields;
    fields.forEach(field => { labels[field.key] = field.label; });
    apiKey = initial.api_key;
    setDocument(initial.document);
    appendOutput(initial.run.lines);
    outputNext = initial.run.next;
    updateRunStatus(initial.run);
    if (initial.run.running) pollOutput();
  } catch (error) {
    toastError(error.message);
  }
})();
