const $ = (id) => document.getElementById(id);
const LEVELS = { intern: "Internship", entry: "Entry level", senior: "Senior" };
const SCORED = 10; // the server only scores the top 10 (rerank_top)
const MAX_FILE = 4_000_000;
const FILE_HINT = "PDF or TXT, up to 4 MB." + (matchMedia("(pointer: fine)").matches ? " You can also drop it here." : "");

let mode = "match";
let latest = 0; // number of the newest request, so a slow old answer can't replace a newer one

// ---------- small helpers ----------

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  // text only: job data comes from third-party sites, never put it in innerHTML
  node.append(...children.filter(Boolean));
  return node;
}

// a random number to count visitors with, see usage.py
const visitor = (() => {
  try {
    localStorage.visitor ||= crypto.randomUUID();
    return localStorage.visitor;
  } catch {
    return ""; // storage is blocked, that's fine
  }
})();

async function api(path, body) {
  const headers = { "X-Visitor": visitor };
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  let resp;
  try {
    // keepalive: a click is still counted when the page closes. browsers only allow it for small requests
    resp = await fetch(path, body ? { method: "POST", headers, body, keepalive: path === "api/usage" } : { headers });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await resp.json().catch(() => ({}));
  if (resp.ok) return data;
  // our own errors are plain text, everything else gets a general message
  throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong on the server. Try again.");
}

const report = (kind) => api("api/usage", { kind }).catch(() => {});

function filters() {
  return {
    level: document.querySelector("[name=level]:checked").value || null,
    location: $("location").value.trim() || null,
    remote: $("remote").checked,
    mode: $("method").value,
  };
}

// ---------- form ----------

function setMode(next) {
  mode = next;
  document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
  $("matchFields").hidden = $("reasonsRow").hidden = $("privacy").hidden = mode !== "match";
  $("searchFields").hidden = mode !== "search";
  $("go").textContent = mode === "match" ? "Find my matches" : "Search jobs";
  $("error").textContent = "";
}

async function readFile(file) {
  if (!file || $("pick").disabled) return;
  if (file.size > MAX_FILE) {
    $("error").textContent = "That file is over 4 MB. Please use a smaller one.";
    return;
  }
  $("pick").disabled = $("go").disabled = true;
  $("error").textContent = "";
  $("found").replaceChildren();
  $("fileInfo").textContent = `Reading ${file.name}…`;
  try {
    const form = new FormData();
    form.append("file", file);
    $("resume").value = (await api("api/resume", form)).text;
    $("pick").textContent = "Choose another file";
    $("textLabel").textContent = "Check or edit the text";
    const { skills } = await api("api/skills", { text: $("resume").value });
    $("fileInfo").textContent = `${file.name} is ready. ${skills.length} skills found:`;
    $("found").replaceChildren(...skillChips(skills, "have", 12));
  } catch (e) {
    $("fileInfo").textContent = FILE_HINT;
    $("error").textContent = e.message;
  } finally {
    $("pick").disabled = $("go").disabled = false;
  }
}

document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

$("pick").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", (e) => {
  readFile(e.target.files[0]);
  e.target.value = ""; // so picking the same file again still fires
});

$("drop").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
});
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  readFile(e.dataTransfer.files[0]);
});

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const resume = $("resume").value.trim();
  const q = $("q").value.trim();
  $("error").textContent = "";
  if (mode === "match" && resume.length < 50) {
    $("error").textContent = resume ? "That's too short. Add your skills and projects." : "Add your resume first.";
    return;
  }
  if (mode === "search" && q.length < 2) {
    $("error").textContent = "Type a job, skill or company first.";
    return;
  }

  const me = ++latest;
  $("go").disabled = true;
  try {
    await (mode === "match" ? matchResume(me, resume) : searchJobs(me, q));
  } catch (err) {
    if (me === latest) {
      $("results").hidden = true;
      $("error").textContent = err.message;
      $("error").scrollIntoView({ block: "center" });
    }
  } finally {
    if (me === latest) $("go").disabled = false;
  }
});

// ---------- the two requests ----------

async function searchJobs(me, q) {
  const params = new URLSearchParams({ q });
  for (const [name, value] of Object.entries(filters())) if (value) params.set(name, value);
  setStatus("Searching…", "", true);
  const data = await api("api/search?" + params);
  if (me !== latest) return;
  setStatus(countText(data.results.length));
  showJobs(data.results);
}

async function matchResume(me, resume) {
  const body = { resume, ...filters() };
  setStatus("Comparing your resume with the jobs…", "", true);

  // the search takes a second and the AI most of a minute, so show the jobs first and add scores after
  const quick = await api("api/match", { ...body, rerank: false });
  if (me !== latest) return;
  const wantScores = $("reasons").checked && quick.results.length > 0;
  showJobs(quick.results, { mine: quick.resume_skills, waiting: wantScores });
  if (!wantScores) {
    setStatus(countText(quick.results.length));
    return;
  }

  setStatus(countText(quick.results.length),
    `AI is now reading the top ${Math.min(SCORED, quick.results.length)}. It can take a minute, and the order may change.`, true);
  let scored = null;
  try {
    scored = await api("api/match", { ...body, rerank: true });
  } catch { /* the jobs are already on the page, so only the scores are missing */ }
  if (me !== latest) return;
  if (scored?.reranked) {
    setStatus(countText(scored.results.length), "Best matches first. Only the top 10 are scored.");
    showJobs(scored.results, { mine: scored.resume_skills });
  } else {
    setStatus(countText(quick.results.length), scored?.limit_reached
      ? "Today's AI scores are used up, so these are in search order. Scores are back tomorrow."
      : "The AI scores aren't available right now. These are in search order.");
    showJobs(quick.results, { mine: quick.resume_skills });
  }
}

// ---------- results ----------

const countText = (n) => (n ? `${n} job${n === 1 ? "" : "s"} ${mode === "match" ? "for you" : "found"}` : "No jobs found");

function setStatus(title, note = "", busy = false) {
  const starting = busy && !note;
  $("results").hidden = false;
  $("sweep").hidden = !busy;
  $("statusText").textContent = title;
  $("statusNote").textContent = note;
  if (starting) {
    $("list").replaceChildren();
    $("results").scrollIntoView(); // not smooth: a quick answer would change the page mid-scroll
  }
}

function showJobs(jobs, options = {}) {
  if (!jobs.length) {
    $("list").replaceChildren(noJobs());
    return;
  }
  // the same role in five cities is one card with five links
  const groups = new Map();
  jobs.forEach((job, i) => {
    const key = `${job.company}|${job.title}`;
    if (groups.has(key)) groups.get(key).others.push(job);
    else groups.set(key, { job, others: [], waiting: options.waiting && i < SCORED });
  });
  $("list").replaceChildren(...[...groups.values()].map((g) => jobCard(g, options.mine)));
}

function noJobs() {
  const reset = el("button", { type: "button" }, "Clear the filters and try again");
  reset.addEventListener("click", () => {
    document.querySelector("[name=level][value='']").checked = true;
    $("location").value = "";
    $("remote").checked = false;
    $("form").requestSubmit();
  });
  return el("li", { class: "empty" }, el("p", {}, "Nothing matches these filters. Try any level, or a wider location."), reset);
}

function jobCard({ job, others, waiting }, mine) {
  const url = /^https?:\/\//.test(job.url) ? job.url : "#"; // never a javascript: link
  const link = { href: url, target: "_blank", rel: "noopener noreferrer" };
  const details = [place(job), LEVELS[job.level], age(job.posted_at)].filter(Boolean).join(" · ");

  const body = el("div", {},
    el("h3", {}, el("a", link, job.title)),
    el("p", { class: "meta", title: job.location }, el("b", {}, job.company), " · " + details),
    job.match && el("p", { class: "why" }, job.match.reason),
    job.match ? matchSkills(job.match) : listSkills(job.skills, mine),
    others.length > 0 && alsoIn(others));

  const hasScore = job.match || waiting;
  return el("li", { class: hasScore ? "job" : "job plain" },
    hasScore && score(job.match),
    body,
    el("a", { ...link, class: "view", "aria-label": `View job: ${job.title} at ${job.company}` }, "View job"));
}

function score(match) {
  const bars = el("div", { class: match ? "bars" : "bars wait", "aria-hidden": "true" });
  const on = match ? Math.max(1, Math.round(match.score / 20)) : 0;
  for (let i = 0; i < 5; i++) bars.append(el("i", i < on ? { class: "on" } : {}));
  if (!match) return el("div", { class: "score" }, bars, el("span", {}, "Scoring…"));
  // same bands as the prompt in rerank.py
  const label = match.score >= 80 ? "Strong match" : match.score >= 50 ? "Partial match" : "Weak match";
  return el("div", { class: "score" }, bars, el("strong", {}, String(match.score)), el("span", {}, label));
}

function skillChips(skills, kind, max) {
  const chips = skills.slice(0, max).map((s) => el("span", { class: `chip ${kind}` }, s));
  if (skills.length > max) chips.push(el("span", { class: "chip" }, `+${skills.length - max} more`));
  return chips;
}

function matchSkills({ matched_skills: have, missing_skills: missing }) {
  if (!have.length && !missing.length) return null;
  const box = el("div", { class: "skills" });
  if (have.length) box.append(el("span", {}, "You have"), el("div", { class: "chips" }, ...skillChips(have, "have", 10)));
  if (missing.length) box.append(el("span", {}, "Missing"), el("div", { class: "chips" }, ...skillChips(missing, "miss", 10)));
  return box;
}

function listSkills(skills, mine = []) {
  if (!skills.length) return null;
  const have = skills.filter((s) => mine.includes(s));
  const rest = skills.filter((s) => !mine.includes(s));
  return el("div", { class: "skills" }, el("span", {}, "Skills"),
    el("div", { class: "chips" }, ...skillChips(have, "have", 10), ...skillChips(rest, "", Math.max(2, 10 - have.length))));
}

function alsoIn(jobs) {
  const line = el("p", { class: "also" }, "Also open in ");
  jobs.forEach((job, i) => {
    if (!/^https?:\/\//.test(job.url)) return;
    line.append(i ? ", " : "", el("a", { href: job.url, target: "_blank", rel: "noopener noreferrer" }, place(job)));
  });
  return line;
}

function place(job) {
  // some jobs list 20 cities, so show the first and count the rest
  const all = (job.location || "").split(/\s+\/\s+|;\s*/).filter(Boolean);
  const text = all.length > 1 ? `${all[0]} +${all.length - 1} more` : all[0] || "Location not given";
  return job.remote && !/remote/i.test(text) ? `${text} (remote)` : text;
}

function age(date) {
  if (!date) return "";
  const days = Math.max(0, Math.round((Date.now() - new Date(date)) / 86400000));
  const [n, unit] = days < 14 ? [days, "day"] : days < 60 ? [Math.round(days / 7), "week"]
    : days < 365 ? [Math.round(days / 30.4), "month"] : [Math.floor(days / 365), "year"];
  return "Posted " + new Intl.RelativeTimeFormat("en", { numeric: "auto" }).format(-n, unit);
}

$("list").addEventListener("click", (e) => {
  if (e.target.closest("a")) report("click");
});

// ---------- start ----------

setMode("match");
$("fileInfo").textContent = FILE_HINT;

report("open");
api("api/stats").then((s) => {
  if (s.ai_name) $("aiName").textContent = `${s.ai_name}, an AI service,`;
  const when = s.last_refresh
    ? new Date(s.last_refresh).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "never";
  $("stats").textContent =
    `${s.open_jobs.toLocaleString("en-IN")} jobs, ${s.internships} internships, ${s.companies} companies. Updated ${when}.`;
}).catch(() => {});
