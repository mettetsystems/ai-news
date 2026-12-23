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
const queueStatus = document.getElementById("queue-status");
const queueList = document.getElementById("queue-list");
const startQueue = document.getElementById("start-queue");
const pauseQueue = document.getElementById("pause-queue");

let items = [];
let filter = "all";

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
    recoveryList.replaceChildren();
    if (!incomplete.length) {
      recoveryStatus.textContent = "No interrupted downloads.";
      recoverAll.disabled = true;
      return;
    }
    recoveryStatus.textContent = `${incomplete.length} incomplete download${incomplete.length === 1 ? "" : "s"}`;
    recoverAll.disabled = !incomplete.some((row) => row.recoverable);
    for (const row of incomplete) {
      const item = document.createElement("div");
      item.className = "recovery-item";
      const text = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = row.name || row.repo;
      const detail = document.createElement("p");
      const issues = (row.issues || []).join(" · ");
      detail.textContent = `${row.kind} · ${row.repo} · ${formatBytes(row.bytes_saved)} saved${issues ? ` · ${issues}` : ""}`;
      text.append(title, detail);
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = row.recoverable ? "Recover" : "Unavailable";
      button.disabled = !row.recoverable;
      button.addEventListener("click", () => recoverDownload(row, button));
      item.append(text, button);
      recoveryList.append(item);
    }
  } catch (error) {
    recoveryStatus.textContent = "Start the site with make start to recover downloads.";
    recoverAll.disabled = true;
  }
}

function jobLabel(job) {
  if (job.status === "running") return job.message || "Running";
  if (job.status === "queued") return `Queued · ${job.position} in line · waiting to start`;
  if (job.status === "done") return job.message || "Done";
  if (job.status === "cancelled") return "Cancelled";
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
    queueStatus.textContent = `Running ${running.name || running.repo} · ${active.length - 1} waiting`;
  } else if (payload.paused) {
    queueStatus.textContent = `${active.length} queued · press Start queue to begin`;
  } else {
    queueStatus.textContent = `${active.length} waiting`;
  }
  for (const job of active) {
    const item = document.createElement("div");
    item.className = "queue-item";
    const text = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = job.name || job.repo;
    const detail = document.createElement("p");
    const bytes = job.bytes_done ? ` · ${formatBytes(job.bytes_done)}${job.bytes_total ? ` / ${formatBytes(job.bytes_total)}` : ""}` : "";
    detail.textContent = `${job.action} · ${job.kind} · ${job.repo} · ${jobLabel(job)}${bytes}`;
    text.append(title, detail);
    item.append(text);
    if (job.status === "queued") {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Cancel";
      button.addEventListener("click", () => cancelJob(job.id));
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
    if (job.status === "error" || job.status === "cancelled") {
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

function render() {
  const visible = items.filter(matches);
  count.textContent = `${visible.length} project${visible.length === 1 ? "" : "s"}`;
  grid.replaceChildren();
  for (const item of visible) {
    const card = document.createElement("article");
    card.className = "card";

    const badge = document.createElement("span");
    badge.className = `badge ${item.category}`;
    badge.textContent = label(item.category);

    const title = document.createElement("h2");
    title.textContent = item.name;

    const paragraph = document.createElement("p");
    paragraph.textContent = item.description;

    const links = document.createElement("div");
    links.className = "links";
    if (item.github_url) links.append(link(item.github_url, "GitHub"));
    if (item.huggingface_url) links.append(link(item.huggingface_url, "Hugging Face"));
    if (!item.github_url && !item.huggingface_url && item.url && !/github\.com/i.test(item.url)) {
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

    card.append(badge, title, paragraph, links);
    if (item.download_url || item.pull) card.append(note);

    if (item.mentioned_in && item.mentioned_in.length) {
      const mentions = document.createElement("p");
      mentions.className = "mentions";
      const first = item.mentioned_in[0];
      mentions.append("Mentioned in ");
      mentions.append(link(first.url, `${first.channel}: ${first.title}`));
      card.append(mentions);
    }

    grid.append(card);
  }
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
    status.textContent = `${payload.counts.total} projects · ${payload.counts.open} open source · ${payload.counts.downloadable} downloadable models · ${updated}${windowText}`;
    render();
  })
  .catch((error) => {
    status.textContent = `Could not load catalog: ${error}`;
  });

refreshTokenStatus();
refreshRecovery();
refreshQueue();
setInterval(() => {
  refreshQueue();
}, 1500);
