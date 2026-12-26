const grid = document.getElementById("grid");
const count = document.getElementById("count");
const status = document.getElementById("status");
const query = document.getElementById("q");
const filters = document.getElementById("filters");
const tokenForm = document.getElementById("token-form");
const githubToken = document.getElementById("github-token");
const hfToken = document.getElementById("hf-token");
const tokenStatus = document.getElementById("token-status");
const clearTokens = document.getElementById("clear-tokens");
const cloneForm = document.getElementById("clone-form");
const cloneDir = document.getElementById("clone-dir");
const recoveryStatus = document.getElementById("recovery-status");
const recoveryList = document.getElementById("recovery-list");
const recoverAll = document.getElementById("recover-all");
const restoreSkipped = document.getElementById("restore-skipped");
const queueStatus = document.getElementById("queue-status");
const queueList = document.getElementById("queue-list");
const startQueue = document.getElementById("start-queue");
const pauseQueue = document.getElementById("pause-queue");
const listenStatus = document.getElementById("listen-status");
const listenPlay = document.getElementById("listen-play");
const listenPause = document.getElementById("listen-pause");
const listenSkip = document.getElementById("listen-skip");
const listenStop = document.getElementById("listen-stop");

let items = [];
let filter = "all";
let listenQueue = [];
let listenIndex = 0;
let listenState = "idle";
let listenKeepAlive = 0;
let listenUtterance = null;
let listenAudio = null;
let listenAudioUrl = null;
let listenAudioDone = null;
let listenToken = 0;

function label(category) {
  if (category === "open") return "Open source";
  if (category === "closed") return "Closed source";
  return "Research";
}

function matches(item) {
  const text = `${item.name} ${item.description} ${item.repo || ""}`.toLowerCase();
  const q = query.value.trim().toLowerCase();
  if (q && !text.includes(q)) return false;
  if (filter === "downloadable") return Boolean(item.download_url);
  if (filter === "new") return Boolean(item.new);
  if (filter === "all") return true;
  return item.category === filter;
}

function link(href, text) {
  const a = document.createElement("a");
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.textContent = text;
  return a;
}

function setTokenStatus(payload) {
  const github = payload.github ? "GitHub token saved" : "GitHub token not set";
  const hf = payload.huggingface ? "Hugging Face token saved" : "Hugging Face token not set";
  const downloads = payload.clone_dir || payload.downloads;
  const directory = downloads ? ` · pulls go to ${downloads}` : "";
  tokenStatus.textContent = `${github} · ${hf}${directory}`;
  if (downloads && !cloneDir.value) cloneDir.value = downloads;
}

async function refreshTokenStatus() {
  try {
    const res = await fetch("/api/tokens");
    if (!res.ok) throw new Error("token API unavailable");
    setTokenStatus(await res.json());
  } catch (error) {
    tokenStatus.textContent = "Start the site with make start to save tokens and pull repos.";
  }
}

function formatBytes(value) {
  const size = Number(value) || 0;
  if (size < 1024) return `${size} B`;
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 ** 3) return `${(size / 1024 ** 2).toFixed(1)} MB`;
  return `${(size / 1024 ** 3).toFixed(1)} GB`;
}

async function refreshRecovery() {
  try {
    const res = await fetch("/api/recovery");
    if (!res.ok) throw new Error("recovery API unavailable");
    const payload = await res.json();
    const incomplete = payload.incomplete || [];
    const skipped = payload.skipped || [];
    recoveryList.replaceChildren();
    restoreSkipped.hidden = !skipped.length;
    restoreSkipped.disabled = !skipped.length;
    if (!incomplete.length && !skipped.length) {
      recoveryStatus.textContent = "No interrupted downloads.";
      recoverAll.disabled = true;
      return;
    }
    const incompleteText = incomplete.length
      ? `${incomplete.length} incomplete download${incomplete.length === 1 ? "" : "s"}`
      : "No interrupted downloads";
    recoveryStatus.textContent = skipped.length
      ? `${incompleteText} · ${skipped.length} skipped`
      : incompleteText;
    recoverAll.disabled = !incomplete.some((row) => row.recoverable);
    restoreSkipped.hidden = !skipped.length;
    restoreSkipped.disabled = !skipped.length;
    for (const row of incomplete) {
      recoveryList.append(recoveryRow(row, false));
    }
    for (const row of skipped) {
      recoveryList.append(recoveryRow(row, true));
    }
  } catch (error) {
    recoveryStatus.textContent = "Start the site with make start to recover downloads.";
    recoverAll.disabled = true;
    restoreSkipped.hidden = true;
  }
}

function recoveryRow(row, skipped) {
  const item = document.createElement("div");
  item.className = skipped ? "recovery-item skipped" : "recovery-item";
  const text = document.createElement("div");
  const title = document.createElement("strong");
  title.textContent = row.name || row.repo;
  const detail = document.createElement("p");
  const issues = (row.issues || []).join(" · ");
  const state = skipped ? "skipped · files kept" : "";
  detail.textContent = `${row.kind} · ${row.repo} · ${formatBytes(row.bytes_saved)} saved${state ? ` · ${state}` : ""}${issues ? ` · ${issues}` : ""}`;
  text.append(title, detail);
  const actions = document.createElement("div");
  actions.className = "token-actions";
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = row.recoverable ? "Recover" : "Unavailable";
  button.disabled = !row.recoverable;
  button.addEventListener("click", () => recoverDownload(row, button));
  actions.append(button);
  if (skipped) {
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete";
    remove.addEventListener("click", () => deleteSkippedDownload(row, remove));
    actions.append(remove);
  } else {
    const skip = document.createElement("button");
    skip.type = "button";
    skip.textContent = "Skip";
    skip.addEventListener("click", () => skipBrokenDownload(row, skip));
    actions.append(skip);
  }
  item.append(text, actions);
  return item;
}

function jobLabel(job) {
  if (job.status === "running") return job.message || "Running";
  if (job.status === "queued") {
    const wait = job.deferred ? "set aside · will resume the same file" : "waiting to start";
    return `Queued · ${job.position} in line · ${wait}`;
  }
  if (job.status === "done") return job.message || "Done";
  if (job.status === "cancelled") return "Cancelled";
  if (job.status === "skipped") return "Skipped";
  return job.error || job.message || "Failed";
}

function renderQueue(payload) {
  const jobs = payload.jobs || [];
  const active = jobs.filter((job) => job.status === "queued" || job.status === "running");
  queueList.replaceChildren();
  startQueue.disabled = !active.length || !payload.paused;
  pauseQueue.disabled = Boolean(payload.paused);
  if (!active.length) {
    queueStatus.textContent = "Queue is idle.";
    startQueue.disabled = true;
    pauseQueue.disabled = true;
    return payload;
  }
  const running = payload.running;
  if (running) {
    queueStatus.textContent = `Running ${running.name || running.repo} · ${active.length - 1} waiting · smaller downloads first`;
  } else if (payload.paused) {
    queueStatus.textContent = `${active.length} queued · smaller downloads first · press Start queue to begin`;
  } else {
    queueStatus.textContent = `${active.length} waiting · smaller downloads first`;
  }
  for (const job of active) {
    const item = document.createElement("div");
    item.className = "queue-item";
    const text = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = job.name || job.repo;
    const detail = document.createElement("p");
    const done = job.bytes_done || job.bytes_saved || 0;
    const total = job.bytes_total || job.bytes_estimate;
    const remaining = job.bytes_remaining;
    const bytes = done || total
      ? ` · ${formatBytes(done)}${total ? ` / ${formatBytes(total)}` : ""}${remaining != null ? ` · ${formatBytes(remaining)} left` : ""}`
      : "";
    detail.textContent = `${job.action} · ${job.kind} · ${job.repo} · ${jobLabel(job)}${bytes}`;
    text.append(title, detail);
    item.append(text);
    if (job.status === "queued" || job.status === "running") {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = job.status === "running" ? "Skip" : "Cancel";
      button.addEventListener("click", () => (job.status === "running" ? skipJob(job.id) : cancelJob(job.id)));
      item.append(button);
    }
    queueList.append(item);
  }
  return payload;
}

async function refreshQueue() {
  try {
    const res = await fetch("/api/queue");
    if (!res.ok) throw new Error("queue API unavailable");
    return renderQueue(await res.json());
  } catch (error) {
    queueStatus.textContent = "Start the site with make start to queue downloads.";
    return { jobs: [] };
  }
}

async function waitForJob(jobId, onUpdate) {
  while (true) {
    const res = await fetch(`/api/queue/${jobId}`);
    const job = await res.json();
    if (!res.ok) throw new Error(job.error || "queue job missing");
    if (onUpdate) onUpdate(job);
    await refreshQueue();
    if (job.status === "done") return job;
    if (job.status === "error" || job.status === "cancelled" || job.status === "skipped") {
      throw new Error(job.error || job.message || "download failed");
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
}

async function cancelJob(jobId) {
  const res = await fetch("/api/queue/cancel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: jobId }),
  });
  const payload = await res.json();
  if (!res.ok || payload.ok === false) {
    queueStatus.textContent = payload.error || "Could not cancel job";
    return;
  }
  await refreshQueue();
}

async function skipJob(jobId) {
  const res = await fetch("/api/queue/skip", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: jobId }),
  });
  const payload = await res.json();
  if (!res.ok || payload.ok === false) {
    queueStatus.textContent = payload.error || "Could not skip job";
    return;
  }
  await refreshQueue();
  await refreshRecovery();
}

async function skipBrokenDownload(row, button) {
  button.disabled = true;
  recoveryStatus.textContent = `Skipping ${row.name || row.repo}`;
  try {
    const res = await fetch("/api/recovery/skip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: row.kind, repo: row.repo, name: row.name }),
    });
    const payload = await res.json();
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.error || "could not skip download");
    }
    recoveryStatus.textContent = `Skipped ${row.name || row.repo} · files kept in recovery`;
  } catch (error) {
    button.disabled = false;
    recoveryStatus.textContent = error.message;
    return;
  }
  await refreshRecovery();
  await refreshQueue();
}

async function deleteSkippedDownload(row, button) {
  const label = row.name || row.repo;
  if (!window.confirm(`Delete the skipped download for ${label}? This removes its saved files.`)) {
    return;
  }
  button.disabled = true;
  recoveryStatus.textContent = `Deleting ${label}`;
  try {
    const res = await fetch("/api/recovery/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: row.kind, repo: row.repo }),
    });
    const payload = await res.json();
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.error || "could not delete download");
    }
    recoveryStatus.textContent = `Deleted ${label}`;
  } catch (error) {
    button.disabled = false;
    recoveryStatus.textContent = error.message;
    return;
  }
  await refreshRecovery();
}

async function recoverDownload(row, button) {
  button.disabled = true;
  const original = button.textContent;
  button.textContent = "Queued…";
  recoveryStatus.textContent = `Queued ${row.name || row.repo}`;
  try {
    const res = await fetch("/api/recover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: row.kind, repo: row.repo }),
    });
    const payload = await res.json();
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.error || "recovery failed");
    }
    const job = await waitForJob(payload.job.id, (current) => {
      button.textContent = current.status === "queued" ? "Queued…" : "Recovering…";
      recoveryStatus.textContent = `${jobLabel(current)} · ${row.name || row.repo}`;
    });
    recoveryStatus.textContent = `Recovered ${row.name || row.repo} to ${job.result.path}`;
  } catch (error) {
    button.textContent = original;
    button.disabled = false;
    recoveryStatus.textContent = error.message;
    return;
  }
  await refreshRecovery();
}

async function pullRepo(item, button, note, action) {
  button.disabled = true;
  const original = button.textContent;
  button.textContent = "Queued…";
  note.textContent = "";
  try {
    const res = await fetch("/api/clone", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ i: item.i, action }),
    });
    const payload = await res.json();
    if (!res.ok || !payload.ok) {
      throw new Error(payload.error || "pull failed");
    }
    const job = await waitForJob(payload.job.id, (current) => {
      if (current.status === "queued") {
        button.textContent = "Queued…";
        note.textContent = `Queued · ${current.position} in line · start the queue to download`;
      } else {
        button.textContent = action === "zip" ? "Downloading…" : "Pulling…";
        note.textContent = current.message || "";
      }
    });
    const result = job.result || {};
    if (result.format === "zip") {
      button.textContent = "Downloaded";
    } else {
      button.textContent = result.action === "updated" ? "Updated" : "Pulled";
    }
    note.textContent = `Saved to ${result.path}`;
    refreshRecovery();
  } catch (error) {
    button.textContent = original;
    note.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function newSummaries() {
  return items.filter((item) => item.new && item.description);
}

function speechSupported() {
  return typeof window.speechSynthesis !== "undefined" && typeof window.SpeechSynthesisUtterance !== "undefined";
}

function browserVoicesReady() {
  return speechSupported() && (window.speechSynthesis.getVoices() || []).length > 0;
}

function preferredVoice() {
  const voices = window.speechSynthesis.getVoices() || [];
  return (
    voices.find((voice) => voice.lang && voice.lang.toLowerCase().startsWith("en") && voice.localService) ||
    voices.find((voice) => voice.lang && voice.lang.toLowerCase().startsWith("en")) ||
    voices[0] ||
    null
  );
}

function setListenButtons() {
  const ready = newSummaries().length > 0;
  listenPlay.disabled = !ready || listenState === "playing";
  listenPause.disabled = listenState !== "playing";
  listenSkip.disabled = listenState === "idle";
  listenStop.disabled = listenState === "idle";
  listenPlay.textContent = listenState === "paused" ? "Resume" : "Play";
}

function updateListenStatus(message) {
  if (message) {
    listenStatus.textContent = message;
    setListenButtons();
    return;
  }
  const total = newSummaries().length;
  if (!total) {
    listenStatus.textContent = "No new summaries to read.";
  } else if (listenState === "playing") {
    const current = listenQueue[listenIndex];
    listenStatus.textContent = `Reading ${listenIndex + 1} of ${listenQueue.length}: ${current ? current.name : "new summary"}`;
  } else if (listenState === "paused") {
    listenStatus.textContent = `Paused at ${Math.min(listenIndex + 1, listenQueue.length)} of ${listenQueue.length}`;
  } else {
    listenStatus.textContent = `${total} new ${total === 1 ? "summary" : "summaries"} ready to read.`;
  }
  setListenButtons();
}

function clearReadingHighlight() {
  for (const card of grid.querySelectorAll(".card.is-reading")) {
    card.classList.remove("is-reading");
  }
}

function highlightReadingCard(item) {
  clearReadingHighlight();
  if (!item) return;
  const card = grid.querySelector(`.card[data-i="${item.i}"]`);
  if (!card) return;
  card.classList.add("is-reading");
  card.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function stopListenKeepAlive() {
  if (listenKeepAlive) {
    clearInterval(listenKeepAlive);
    listenKeepAlive = 0;
  }
}

function startListenKeepAlive() {
  stopListenKeepAlive();
  listenKeepAlive = setInterval(() => {
    if (listenState === "playing" && window.speechSynthesis.speaking && !window.speechSynthesis.paused) {
      window.speechSynthesis.pause();
      window.speechSynthesis.resume();
    }
  }, 8000);
}

function interruptCurrentSpeech() {
  listenToken += 1;
  listenUtterance = null;
  if (speechSupported()) window.speechSynthesis.cancel();
  if (listenAudio) {
    listenAudio.onended = null;
    listenAudio.onerror = null;
    listenAudio.pause();
    listenAudio.removeAttribute("src");
    listenAudio.load();
    listenAudio.remove();
    listenAudio = null;
  }
  if (listenAudioUrl) {
    URL.revokeObjectURL(listenAudioUrl);
    listenAudioUrl = null;
  }
  if (listenAudioDone) {
    const done = listenAudioDone;
    listenAudioDone = null;
    done();
  }
}

function stopListening(message) {
  interruptCurrentSpeech();
  listenState = "idle";
  listenQueue = [];
  listenIndex = 0;
  stopListenKeepAlive();
  clearReadingHighlight();
  updateListenStatus(message);
}

function speakWithBrowser(text, token) {
  return new Promise((resolve, reject) => {
    const utterance = new SpeechSynthesisUtterance(text);
    const voice = preferredVoice();
    if (voice) utterance.voice = voice;
    utterance.rate = 1;
    utterance.onend = () => resolve();
    utterance.onerror = (event) => {
      if (event.error === "interrupted" || event.error === "canceled") {
        resolve();
        return;
      }
      reject(new Error(event.error || "speech failed"));
    };
    listenUtterance = utterance;
    window.speechSynthesis.speak(utterance);
    if (token !== listenToken) window.speechSynthesis.cancel();
  });
}

async function speakWithLocalEngine(text, token) {
  const res = await fetch("/api/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) {
    let detail = "local speech failed";
    try {
      const payload = await res.json();
      detail = payload.error || detail;
    } catch (error) {
      detail = "local speech failed";
    }
    throw new Error(detail);
  }
  const blob = await res.blob();
  if (token !== listenToken || listenState !== "playing") return;
  if (listenAudioUrl) URL.revokeObjectURL(listenAudioUrl);
  listenAudioUrl = URL.createObjectURL(blob);
  listenAudio = new Audio(listenAudioUrl);
  listenAudio.id = "listen-audio";
  listenAudio.hidden = true;
  document.body.append(listenAudio);
  if (token !== listenToken || listenState !== "playing") {
    listenAudio.remove();
    listenAudio = null;
    return;
  }
  await listenAudio.play();
  if (token !== listenToken || listenState !== "playing") return;
  await new Promise((resolve, reject) => {
    listenAudioDone = resolve;
    listenAudio.onended = () => {
      listenAudioDone = null;
      resolve();
    };
    listenAudio.onerror = () => {
      listenAudioDone = null;
      reject(new Error("could not play spoken audio"));
    };
  });
}

async function speakNextSummary() {
  if (listenState !== "playing") return;
  if (listenIndex >= listenQueue.length) {
    const total = listenQueue.length;
    stopListening(`Finished reading ${total} new ${total === 1 ? "summary" : "summaries"}.`);
    return;
  }
  const item = listenQueue[listenIndex];
  const token = listenToken;
  highlightReadingCard(item);
  updateListenStatus();
  const text = `${item.name}. ${item.description}`;
  try {
    await speakWithLocalEngine(text, token);
  } catch (error) {
    if (token !== listenToken) return;
    stopListening(`Could not read ${item.name}: ${error.message}`);
    return;
  }
  if (token !== listenToken || listenState !== "playing") return;
  listenIndex += 1;
  speakNextSummary();
}

function showNewFilter() {
  filter = "new";
  for (const el of filters.querySelectorAll("button")) {
    el.classList.toggle("active", el.dataset.filter === "new");
  }
  render();
}

function startListening() {
  if (listenState === "paused") {
    listenState = "playing";
    startListenKeepAlive();
    updateListenStatus();
    if (browserVoicesReady() && window.speechSynthesis.paused) {
      window.speechSynthesis.resume();
      return;
    }
    if (listenAudio && listenAudio.paused && listenAudio.src) {
      listenAudio.play();
      return;
    }
    speakNextSummary();
    return;
  }
  const queue = newSummaries();
  if (!queue.length) {
    updateListenStatus("No new summaries to read.");
    return;
  }
  stopListening();
  listenQueue = queue;
  listenIndex = 0;
  listenState = "playing";
  showNewFilter();
  startListenKeepAlive();
  speakNextSummary();
}

function pauseListening() {
  if (listenState !== "playing") return;
  listenState = "paused";
  stopListenKeepAlive();
  if (speechSupported()) window.speechSynthesis.pause();
  if (listenAudio) listenAudio.pause();
  updateListenStatus();
}

function skipListening() {
  if (listenState === "idle" || !listenQueue.length) return;
  interruptCurrentSpeech();
  listenIndex += 1;
  if (listenIndex >= listenQueue.length) {
    const total = listenQueue.length;
    stopListening(`Finished reading ${total} new ${total === 1 ? "summary" : "summaries"}.`);
    return;
  }
  listenState = "playing";
  startListenKeepAlive();
  speakNextSummary();
}

function render() {
  const visible = items.filter(matches);
  count.textContent = `${visible.length} project${visible.length === 1 ? "" : "s"}`;
  grid.replaceChildren();
  for (const item of visible) {
    const card = document.createElement("article");
    card.className = "card";
    if (item.i != null) card.dataset.i = String(item.i);

    const badges = document.createElement("div");
    badges.className = "badges";
    const badge = document.createElement("span");
    badge.className = `badge ${item.category}`;
    badge.textContent = label(item.category);
    badges.append(badge);
    if (item.new) {
      const fresh = document.createElement("span");
      fresh.className = "badge new";
      fresh.textContent = "New";
      badges.append(fresh);
      card.classList.add("is-new");
    }

    const title = document.createElement("h2");
    title.textContent = item.name;

    const paragraph = document.createElement("p");
    paragraph.textContent = item.description;

    const links = document.createElement("div");
    links.className = "links";
    if (item.github_url) links.append(link(item.github_url, "GitHub"));
    if (item.huggingface_url) links.append(link(item.huggingface_url, "Hugging Face"));
    if (item.url && /arxiv\.org/i.test(item.url)) {
      links.append(link(item.url, "arXiv"));
    } else if (!item.github_url && !item.huggingface_url && item.url && !/github\.com/i.test(item.url)) {
      links.append(link(item.url, "Project page"));
    }

    const note = document.createElement("p");
    note.className = "pull-note";

    if (item.download_url) {
      const download = document.createElement("button");
      download.type = "button";
      download.className = "download";
      download.textContent = "Download";
      download.addEventListener("click", () => pullRepo(item, download, note, "zip"));
      links.append(download);
    }
    if (item.pull) {
      const pull = document.createElement("button");
      pull.type = "button";
      pull.className = "pull";
      pull.textContent = "Pull repo";
      pull.addEventListener("click", () => pullRepo(item, pull, note, "clone"));
      links.append(pull);
    }

    card.append(badges, title, paragraph, links);
    if (item.download_url || item.pull) card.append(note);

    if (item.mentioned_in && item.mentioned_in.length) {
      const mentions = document.createElement("p");
      mentions.className = "mentions";
      const first = item.mentioned_in[0];
      mentions.append(item.source === "arxiv" ? "Listed on " : "Mentioned in ");
      mentions.append(link(first.url, `${first.channel}: ${first.title}`));
      card.append(mentions);
    }

    grid.append(card);
  }
  if (listenState !== "idle") highlightReadingCard(listenQueue[listenIndex]);
}

filters.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  filter = button.dataset.filter;
  for (const el of filters.querySelectorAll("button")) {
    el.classList.toggle("active", el === button);
  }
  render();
});

query.addEventListener("input", render);

tokenForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const res = await fetch("/api/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      github_token: githubToken.value,
      huggingface_token: hfToken.value,
    }),
  });
  const payload = await res.json();
  githubToken.value = "";
  hfToken.value = "";
  setTokenStatus(payload);
});

clearTokens.addEventListener("click", async () => {
  const res = await fetch("/api/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clear_github: true, clear_huggingface: true }),
  });
  setTokenStatus(await res.json());
});

cloneForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clone_dir: cloneDir.value }),
  });
  const payload = await res.json();
  if (!res.ok || payload.ok === false) {
    tokenStatus.textContent = payload.error || "Could not save clone directory";
    return;
  }
  cloneDir.value = payload.clone_dir;
  await refreshTokenStatus();
  await refreshRecovery();
});

async function setQueueRunning(start) {
  const res = await fetch(start ? "/api/queue/start" : "/api/queue/pause", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  const payload = await res.json();
  if (!res.ok || payload.ok === false) {
    queueStatus.textContent = payload.error || "Could not update the queue";
    return;
  }
  renderQueue(payload);
}

startQueue.addEventListener("click", () => setQueueRunning(true));
pauseQueue.addEventListener("click", () => setQueueRunning(false));

restoreSkipped.addEventListener("click", async () => {
  restoreSkipped.disabled = true;
  recoveryStatus.textContent = "Restoring skipped downloads…";
  try {
    const res = await fetch("/api/recovery/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    const payload = await res.json();
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.error || "could not restore skipped downloads");
    }
  } catch (error) {
    recoveryStatus.textContent = error.message;
    restoreSkipped.disabled = false;
    return;
  }
  await refreshRecovery();
});

recoverAll.addEventListener("click", async () => {
  recoverAll.disabled = true;
  recoveryStatus.textContent = "Adding incomplete downloads to the queue…";
  try {
    const res = await fetch("/api/recover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ all: true }),
    });
    const payload = await res.json();
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.error || "recovery failed");
    }
    const queued = payload.queued || [];
    const skipped = payload.skipped || [];
    recoveryStatus.textContent = skipped.length
      ? `Queued ${queued.length} ${queued.length === 1 ? "recovery" : "recoveries"}, ${skipped.length} skipped · start the queue to begin`
      : `Queued ${queued.length} ${queued.length === 1 ? "recovery" : "recoveries"} · start the queue to begin`;
  } catch (error) {
    recoveryStatus.textContent = error.message;
  }
  recoverAll.disabled = false;
  await refreshRecovery();
  await refreshQueue();
});

fetch("data.json")
  .then((res) => res.json())
  .then((payload) => {
    items = payload.items || [];
    const updated = payload.updated ? new Date(payload.updated).toLocaleString() : "catalog snapshot";
    const windowText = payload.window
      ? ` · news last ${payload.window.news_days || payload.window.days} days · downloadable models last ${payload.window.model_days || 730} days`
      : "";
    const papers = payload.counts.arxiv ? ` · ${payload.counts.arxiv} arXiv papers` : "";
    const arrivals = payload.counts.new
      ? ` · ${payload.counts.new} new since last update`
      : " · no new arrivals since last update";
    const videos = payload.counts.new_videos ? ` · ${payload.counts.new_videos} new videos` : "";
    status.textContent = `${payload.counts.total} projects · ${payload.counts.open} open source · ${payload.counts.research} research · ${payload.counts.downloadable} downloadable models${papers}${arrivals}${videos} · ${updated}${windowText}`;
    render();
    updateListenStatus();
  })
  .catch((error) => {
    status.textContent = `Could not load catalog: ${error}`;
    updateListenStatus("Could not load new summaries.");
  });

listenPlay.addEventListener("click", startListening);
listenPause.addEventListener("click", pauseListening);
listenSkip.addEventListener("click", skipListening);
listenStop.addEventListener("click", () => stopListening());
if (speechSupported()) {
  window.speechSynthesis.addEventListener("voiceschanged", () => updateListenStatus());
}
window.addEventListener("beforeunload", () => stopListening());

refreshTokenStatus();
refreshRecovery();
refreshQueue();
setInterval(() => {
  refreshQueue();
}, 1500);
