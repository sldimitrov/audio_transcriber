"use strict";

const main = document.getElementById("main");
let state = { lectures: [], jobs: [], rules: [], has_key: false };
let page = { kind: "home" };
let unsaved = false;
let loadNumber = 0;
const seenJobs = new Map();

// --- helpers ---

/** el("button", {class: "primary", onclick: f}, "Text", child) builds a node; text is never parsed as HTML. */
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else if (value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c != null && c !== false));
  return node;
}

async function api(path, method = "GET", data) {
  let response;
  try {
    response = await fetch("/api" + path, {
      method,
      headers: data ? { "Content-Type": "application/json" } : {},
      body: data ? JSON.stringify(data) : undefined,
    });
  } catch {
    throw new Error("The app is not running. Start it again.");
  }
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(answer.error || `Something went wrong (${response.status}).`);
  return answer;
}

let toastTimer;
function toast(text) {
  const box = document.getElementById("toast");
  box.textContent = text;
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), 5000);
}

/** Wraps a click handler: shows errors and blocks double clicks. */
const act = (work) => async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try { await work(event); } catch (error) { toast(error.message); } finally { button.disabled = false; }
};

const lecturePath = (name) => "/lectures/" + encodeURIComponent(name);
const activeJob = (kind, name) =>
  state.jobs.find((j) => j.kind === kind && j.lecture === name && ["waiting", "running"].includes(j.state));
const lastJob = (kind, name) => state.jobs.filter((j) => j.kind === kind && j.lecture === name).at(-1);
const percent = (job) => (job.progress == null ? "" : ` ${Math.round(job.progress * 100)}%`);

function inline(text) {
  return text.split(/(\*\*.+?\*\*|\*[^*\s](?:[^*]*[^*\s])?\*)/).map((part) => {
    if (/^\*\*.+\*\*$/.test(part)) return el("strong", {}, part.slice(2, -2));
    if (/^\*[^*]+\*$/.test(part)) return el("em", {}, part.slice(1, -1));
    return part;
  });
}

function renderMarkdown(text) {
  const box = el("article", { class: "document", lang: "bg" });
  let paragraph = [], list = null;
  const flush = () => { if (paragraph.length) box.append(el("p", {}, inline(paragraph.join(" ")))); paragraph = []; };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const heading = line.match(/^(#{1,6})\s+(.*)/);
    const bullet = line.match(/^[-*]\s+(.*)/);
    if (!bullet) list = null;
    if (!line || /^[-*_]{3,}$/.test(line)) flush();
    else if (heading) { flush(); box.append(el("h" + Math.min(heading[1].length, 3), {}, inline(heading[2]))); }
    else if (bullet) {
      flush();
      if (!list) box.append((list = el("ul")));
      list.append(el("li", {}, inline(bullet[1])));
    } else if (/^\d+[.)]\s+/.test(line)) { flush(); box.append(el("p", {}, inline(line))); }
    else paragraph.push(line);
  }
  flush();
  return box;
}

// --- sidebar ---

function lectureState(lecture) {
  const job = activeJob("transcribe", lecture.name) || activeJob("format", lecture.name);
  if (job) {
    if (job.state === "waiting") return ["Waiting for its turn", true];
    return [(job.kind === "transcribe" ? "Transcribing" : "Writing the lecture") + percent(job), true];
  }
  if (lecture.results || lecture.old_docs) return ["Finished", false];
  if (lecture.has_transcript) return ["Transcribed", false];
  return ["Not transcribed", false];
}

function drawSidebar() {
  const nav = document.getElementById("lectures");
  const focused = nav.contains(document.activeElement) ? document.activeElement.dataset.name : null;
  nav.replaceChildren(...state.lectures.map((lecture) => {
    const [text, active] = lectureState(lecture);
    const current = page.kind === "lecture" && page.name === lecture.name;
    return el("button", {
      "data-name": lecture.name, "aria-current": current ? "page" : null,
      onclick: () => go({ kind: "lecture", name: lecture.name }),
    }, el("span", { class: "name" }, lecture.name), el("span", { class: "state" + (active ? " active" : "") }, text));
  }));
  if (focused) [...nav.children].find((b) => b.dataset.name === focused)?.focus();
  for (const button of document.querySelectorAll("[data-page]")) {
    if (button.dataset.page === page.kind) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
}

// --- pages ---

function go(next) {
  if (unsaved && !confirm("You have changes that are not saved. Leave without saving?")) return;
  unsaved = false;
  page = next;
  drawSidebar();
  show();
}

async function show() {
  const number = ++loadNumber;
  try {
    const nodes = await { home: homePage, lecture: lecturePage, rules: rulesPage, settings: settingsPage }[page.kind]();
    if (number !== loadNumber) return; // another page was opened meanwhile
    main.replaceChildren(...nodes);
    drawJobs();
  } catch (error) {
    if (number === loadNumber) main.replaceChildren(el("p", { class: "error" }, error.message));
  }
}

async function homePage() {
  return [
    el("h2", {}, state.lectures.length ? "Choose a lecture" : "Add your first recording"),
    el("p", {}, "Add a recording, transcribe it on this laptop, then let Gemini write it up using your saved rules."),
    el("p", { class: "hint" }, "Recordings stay on this laptop. Only the transcript text is sent to Gemini."),
  ];
}

async function lecturePage() {
  const { name } = page;
  const lecture = await api(lecturePath(name));
  const resultId = lecture.results.some((r) => r.id === page.result) ? page.result : lecture.results[0]?.id;
  const text = resultId ? (await api(`${lecturePath(name)}/results/${resultId}`)).text : null;
  const nodes = [el("h2", {}, name)];

  // Recording and transcript
  const start = async () => { await api(`${lecturePath(name)}/transcribe`, "POST"); await refresh(); };
  nodes.push(el("section", {},
    el("h3", {}, "Recording and transcript"),
    lecture.has_audio && el("div", { class: "row" },
      el("audio", { controls: true, preload: "none", src: `/api${lecturePath(name)}/audio` })),
    el("div", { id: "job-transcribe" }),
    lecture.has_audio && el("div", { class: "row", "data-idle": "transcribe" },
      el("button", { class: lecture.transcript ? "" : "primary", onclick: act(start) },
        lecture.transcript ? "Transcribe again" : "Transcribe"),
      lecture.transcript && el("span", { class: "hint" }, "The current transcript is kept.")),
    !lecture.has_audio && el("p", { class: "hint" }, "The recording is no longer in the audio folder."),
    lecture.transcript && el("details", {},
      el("summary", {}, `Raw transcript (${lecture.transcript.length.toLocaleString("en")} characters)`),
      el("div", { class: "transcript", lang: "bg", tabindex: "0" }, lecture.transcript)),
  ));

  // Writing it up
  if (lecture.transcript) {
    const last = localStorage.getItem("rules");
    const choice = el("select", { "aria-label": "Formatting rules" },
      state.rules.map((r) => el("option", { value: r, selected: r === last }, r)));
    const write = async () => {
      localStorage.setItem("rules", choice.value);
      await api(`${lecturePath(name)}/format`, "POST", { rules: choice.value });
      await refresh();
    };
    nodes.push(el("section", {},
      el("h3", {}, "Write the lecture"),
      el("div", { id: "job-format" }),
      state.has_key
        ? el("div", { class: "row", "data-idle": "format" }, choice,
            el("button", { class: text ? "" : "primary", onclick: act(write) }, text ? "Write a new version" : "Write the lecture"))
        : el("p", {}, "Gemini needs an API key first. ",
            el("button", { onclick: () => go({ kind: "settings" }) }, "Open Settings")),
    ));
  }

  // Finished versions
  if (text != null || lecture.old_docs.length) {
    const section = el("section", {}, el("h3", {}, "Finished lecture"));
    if (text != null) {
      const versions = el("select", {
        "aria-label": "Version",
        onchange: (e) => {
          const chosen = e.target.value;
          go({ kind: "lecture", name, result: chosen });
          if (page.result !== chosen) e.target.value = resultId;
        },
      }, lecture.results.map((r) => el("option", { value: r.id, selected: r.id === resultId },
        `${r.created ? new Date(r.created).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : r.id}${r.rules ? ", " + r.rules : ""}`)));
      const holder = el("div");
      const tools = el("div", { class: "row" });
      const view = (current) => {
        unsaved = false;
        tools.replaceChildren(versions,
          el("a", { class: "button", href: `/api${lecturePath(name)}/results/${resultId}/word` }, "Download Word"),
          el("button", { onclick: act(async () => {
            const { file } = await api(`${lecturePath(name)}/results/${resultId}/drive`, "POST");
            toast(`${file} is in your Drive folder. Google Drive uploads it now.`);
          }) }, "Save to Drive"),
          el("button", { onclick: act(async () => { await navigator.clipboard.writeText(current); toast("Copied"); }) }, "Copy text"),
          el("button", { onclick: () => edit(current) }, "Edit"));
        holder.replaceChildren(renderMarkdown(current));
      };
      const edit = (current) => {
        const area = el("textarea", { lang: "bg", "aria-label": "Lecture text", oninput: () => { unsaved = true; } });
        area.value = current;
        tools.replaceChildren(
          el("button", { class: "primary", onclick: act(async () => {
            await api(`${lecturePath(name)}/results/${resultId}`, "PUT", { text: area.value });
            view(area.value);
            toast("Saved");
          }) }, "Save"),
          el("button", { onclick: () => { if (!unsaved || confirm("Discard your changes?")) view(current); } }, "Cancel"));
        holder.replaceChildren(area);
        area.focus();
      };
      view(text);
      section.append(tools, holder);
    }
    if (lecture.old_docs.length) {
      section.append(el("p", { class: "hint" }, "Earlier Word files:"), el("div", { class: "row" },
        lecture.old_docs.map((d) => el("a", { class: "button", href: `/api${lecturePath(name)}/docs/${encodeURIComponent(d)}` }, d))));
    }
    nodes.push(section);
  }
  return nodes;
}

async function rulesPage() {
  const name = page.isNew ? "" : state.rules.includes(page.rule) ? page.rule : state.rules[0];
  const text = page.isNew ? "" : (await api("/rules/" + encodeURIComponent(name))).text;
  const area = el("textarea", { lang: "bg", "aria-label": "Rules", oninput: () => { unsaved = true; } });
  area.value = text;
  const title = el("input", { type: "text", placeholder: "Name", "aria-label": "Name of the rules", maxlength: "100" });

  const save = act(async () => {
    const target = page.isNew ? title.value.trim() : name;
    if (!target) throw new Error("Give the rules a name.");
    if (page.isNew && state.rules.includes(target)) throw new Error("There are already rules with that name.");
    await api("/rules/" + encodeURIComponent(target), "PUT", { text: area.value });
    unsaved = false;
    await refresh();
    toast("Rules saved");
    go({ kind: "rules", rule: target });
  });
  const remove = act(async () => {
    if (!confirm(`Delete the rules "${name}"?`)) return;
    await api("/rules/" + encodeURIComponent(name), "DELETE");
    unsaved = false;
    await refresh();
    go({ kind: "rules" });
  });

  return [
    el("h2", {}, "Formatting rules"),
    el("p", {}, "These are the instructions Gemini follows. Write them the way you would in a chat; they stay saved here."),
    el("div", { class: "row" },
      page.isNew ? title : el("select", {
        "aria-label": "Set of rules",
        onchange: (e) => {
          const chosen = e.target.value;
          go({ kind: "rules", rule: chosen });
          if (page.rule !== chosen) e.target.value = name;
        },
      }, state.rules.map((r) => el("option", { value: r, selected: r === name }, r))),
      page.isNew
        ? el("button", { onclick: () => go({ kind: "rules" }) }, "Cancel")
        : el("button", { onclick: () => go({ kind: "rules", isNew: true }) }, "New rules")),
    area,
    el("div", { class: "row", style: "margin-top:12px" },
      el("button", { class: "primary", onclick: save }, "Save"),
      !page.isNew && state.rules.length > 1 && el("button", { class: "danger", onclick: remove }, "Delete")),
  ];
}

async function settingsPage() {
  const { settings, models, has_key } = await api("/settings");
  const field = (label, control, hint) =>
    el("label", { class: "field" }, el("span", {}, label), control, hint && el("small", { class: "hint" }, hint));
  const changed = () => { unsaved = true; };
  const select = (options, value) => el("select", { onchange: changed },
    Object.entries(options).map(([key, text]) => el("option", { value: key, selected: key === value }, text)));

  const key = el("input", { type: "password", autocomplete: "off", placeholder: has_key ? "A key is saved" : "Paste your key" });
  const whisper = select(models, settings.whisper_model);
  const filter = select({
    none: "None: best in our test",
    level: "Even out the volume: for very quiet or uneven recordings",
    denoise: "Remove background noise: made our test lecture worse",
  }, settings.audio_filter);
  const words = el("textarea", { class: "short", lang: "bg", oninput: changed });
  words.value = settings.vocabulary;
  const drive = el("input", { type: "text", placeholder: "G:\\My Drive\\Lectures", oninput: changed });
  drive.value = settings.drive_folder;
  const course = el("input", { type: "text", maxlength: "60", oninput: changed });
  course.value = settings.course_name;
  const suggestions = el("datalist", { id: "gemini-models" });
  const gemini = el("input", { type: "text", list: "gemini-models", oninput: changed });
  gemini.value = settings.gemini_model;

  const check = async () => {
    const { models: names } = await api("/gemini-models");
    suggestions.replaceChildren(...names.map((n) => el("option", { value: n })));
    toast(`The key works. ${names.length} models are available.`);
  };

  return [
    el("h2", {}, "Settings"),
    el("section", {},
      el("h3", {}, "Gemini"),
      field("API key", key, "Create one at aistudio.google.com. To keep it free, do not link a billing account there. The key is saved in the data folder on this laptop and is not added to git."),
      el("div", { class: "row" },
        el("button", { class: "primary", onclick: act(async () => {
          if (!key.value.trim()) throw new Error("Paste a key first.");
          await api("/key", "PUT", { key: key.value });
          key.value = "";
          await refresh();
          try { await check(); } finally { if (!unsaved) show(); }
        }) }, "Save key"),
        has_key && el("button", { onclick: act(check) }, "Test key"),
        has_key && el("button", { class: "danger", onclick: act(async () => {
          if (!confirm("Remove the saved key?")) return;
          await api("/key", "PUT", { key: "" });
          await refresh();
          show();
        }) }, "Remove key")),
      field("Model", gemini, "gemini-3.8-flash works on the free tier. Some other models do not. Test the key to see the list."), suggestions),
    el("section", {},
      el("h3", {}, "Word files and Google Drive"),
      field("Course name in file names", course, "Lecture 9 is saved as 09Sledosvobojdenska.docx. Change this for another course."),
      field("Folder on this laptop", drive,
        "Needs Google Drive for desktop. Open the folder in File Explorer, click the address bar, copy the path and paste it here.")),
    el("section", {},
      el("h3", {}, "Transcription"),
      field("Speech model", whisper, "A model you have not used yet is downloaded the first time (0.5 to 1.6 GB)."),
      field("Audio cleanup", filter),
      field("Names and terms in this course", words,
        "Separate them with commas, for example: Захари Стоянов, Левски, „Епопея на забравените“. Used for transcribing and for writing the lecture.")),
    el("button", { class: "primary", onclick: act(async () => {
      await api("/settings", "PUT", {
        whisper_model: whisper.value, audio_filter: filter.value, vocabulary: words.value, gemini_model: gemini.value,
        drive_folder: drive.value, course_name: course.value,
      });
      unsaved = false;
      toast("Settings saved");
    }) }, "Save settings"),
  ];
}

// --- jobs and refreshing ---

function drawJobs() {
  if (page.kind !== "lecture") return;
  for (const kind of ["transcribe", "format"]) {
    const box = document.getElementById("job-" + kind);
    const idle = main.querySelector(`[data-idle="${kind}"]`);
    if (!box) continue;
    const job = activeJob(kind, page.name);
    if (idle) idle.hidden = Boolean(job);
    if (idle) idle.style.display = job ? "none" : "";
    if (job) {
      let bar = box.querySelector("progress"), label = box.querySelector("p");
      if (!bar) {
        bar = el("progress", { max: "1", "aria-label": "Progress" });
        label = el("p");
        box.replaceChildren(label, bar, el("div", { class: "row" },
          el("button", { onclick: act(async () => { await api(`/jobs/${job.id}/cancel`, "POST"); await refresh(); }) }, "Cancel")));
      }
      label.textContent = job.message + (job.state === "running" ? percent(job) : "");
      if (job.progress == null) bar.removeAttribute("value"); else bar.value = job.progress;
    } else {
      const last = lastJob(kind, page.name);
      box.replaceChildren(...(last?.state === "failed" ? [el("p", { class: "error" }, last.message)] : []));
    }
  }
}

async function refresh() {
  state = await api("/state");
  drawSidebar();
  drawJobs();
  for (const job of state.jobs) {
    const before = seenJobs.get(job.id);
    seenJobs.set(job.id, job.state);
    if (job.state !== "done" || !before || before === "done") continue;
    toast(`${job.lecture}: ${job.message}`);
    // Do not redraw over text that is being edited; the new version shows up after saving
    if (page.kind === "lecture" && page.name === job.lecture && !unsaved && !main.querySelector("textarea")) {
      page = { kind: "lecture", name: job.lecture };
      show();
    }
  }
}

async function poll() {
  try { await refresh(); } catch { /* the app was closed; keep trying quietly */ }
  setTimeout(poll, state.jobs.some((j) => ["waiting", "running"].includes(j.state)) ? 1000 : 4000);
}

// --- adding recordings ---

function upload(file, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/upload?filename=" + encodeURIComponent(file.name));
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    request.onerror = () => reject(new Error("The upload failed."));
    request.onload = () => {
      let answer = {};
      try { answer = JSON.parse(request.responseText); } catch { /* handled below */ }
      if (request.status === 200) resolve(answer.name); else reject(new Error(answer.error || "The upload failed."));
    };
    request.send(file);
  });
}

async function addFiles(files) {
  const label = document.getElementById("add-text"), input = document.getElementById("file");
  input.disabled = true;
  let last = null;
  const problems = [];
  for (const file of files) {
    try {
      last = await upload(file, (part) => { label.textContent = `Adding ${file.name} ${Math.round(part * 100)}%`; });
    } catch (error) {
      problems.push(`${file.name}: ${error.message}`);
    }
  }
  input.disabled = false;
  input.value = "";
  label.textContent = "Add recordings";
  await refresh().catch(() => {});
  if (last) go({ kind: "lecture", name: last });
  if (problems.length) toast(problems.join("\n"));
}

const drop = document.getElementById("drop");
document.getElementById("file").addEventListener("change", (e) => addFiles([...e.target.files]));
// A file dropped beside the target must not make the browser leave the page
for (const type of ["dragover", "drop"]) window.addEventListener(type, (e) => e.preventDefault());
drop.addEventListener("dragover", () => drop.classList.add("over"));
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  drop.classList.remove("over");
  if (!document.getElementById("file").disabled) addFiles([...e.dataTransfer.files]);
});
for (const button of document.querySelectorAll("[data-page]")) {
  button.addEventListener("click", () => go({ kind: button.dataset.page }));
}
window.addEventListener("beforeunload", (e) => { if (unsaved) e.preventDefault(); });

poll().then(show);
