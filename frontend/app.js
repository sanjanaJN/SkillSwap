let token = localStorage.getItem("token");
let registering = false;
let pendingReq = null;

const $ = id => document.getElementById(id);
const colors = ["#6c5ce7", "#ff5c7a", "#19c3a6", "#f39c12", "#0984e3", "#e84393"];

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function avatarHtml(name, small) {
  let h = 0;
  for (const ch of name) h += ch.charCodeAt(0);
  const initials = name.split(" ").map(w => w[0]).slice(0, 2).join("").toUpperCase();
  return `<span class="avatar ${small ? "sm" : ""}" style="background:${colors[h % colors.length]}">${esc(initials)}</span>`;
}

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 2200);
}

async function api(path, method = "GET", body) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = "Bearer " + token;
  const res = await fetch("/api" + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token) logout();
    throw new Error(data.detail || "Something went wrong");
  }
  return data;
}

// ---------- login / register ----------

$("auth-switch").onclick = () => {
  registering = !registering;
  $("name").classList.toggle("hidden", !registering);
  $("auth-title").textContent = registering ? "Join SkillSwap" : "Welcome back";
  $("auth-sub").textContent = registering ? "Create your account in 10 seconds" : "Log in to see your matches";
  $("auth-btn").textContent = registering ? "Sign up" : "Log in";
  $("auth-switch-text").textContent = registering ? "Already have an account?" : "New here?";
  $("auth-switch").textContent = registering ? "Log in" : "Create an account";
  $("auth-error").textContent = "";
};

$("auth-btn").onclick = async () => {
  try {
    const body = { email: $("email").value, password: $("password").value };
    if (registering) body.name = $("name").value;
    const data = await api(registering ? "/register" : "/login", "POST", body);
    token = data.token;
    localStorage.setItem("token", token);
    start();
  } catch (e) {
    $("auth-error").textContent = e.message;
  }
};

function logout() {
  token = null;
  localStorage.removeItem("token");
  $("app").classList.add("hidden");
  $("userbox").classList.add("hidden");
  $("auth").classList.remove("hidden");
}
$("logout").onclick = logout;

async function start() {
  try {
    const me = await api("/me");
    $("username").textContent = me.name;
    $("avatar").outerHTML = avatarHtml(me.name, true).replace("<span", '<span id="avatar"');
    $("hello").textContent = "Hey " + me.name.split(" ")[0] + "!";
    $("bio").value = me.bio || "";
    $("auth").classList.add("hidden");
    $("app").classList.remove("hidden");
    $("userbox").classList.remove("hidden");
    loadSkills();
    refreshBadges();
  } catch (e) { /* api() handles 401 */ }
}

// ---------- tabs ----------

document.querySelectorAll("nav button").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll("nav button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".tab").forEach(t => t.classList.add("hidden"));
    $("tab-" + btn.dataset.tab).classList.remove("hidden");
    if (btn.dataset.tab === "skills") loadSkills();
    if (btn.dataset.tab === "matches") loadMatches();
    if (btn.dataset.tab === "requests") loadRequests();
  };
});

async function refreshBadges() {
  const [m, r] = await Promise.all([api("/matches"), api("/requests")]);
  $("st-match").textContent = m.length;
  const pending = r.filter(x => x.direction === "incoming" && x.status === "pending").length;
  setBadge("b-matches", m.length);
  setBadge("b-requests", pending);
}

function setBadge(id, n) {
  $(id).textContent = n;
  $(id).classList.toggle("hidden", !n);
}

// ---------- skills ----------

async function loadSkills() {
  const skills = await api("/skills");
  const render = kind => skills.filter(s => s.kind === kind)
    .map(s => `<li>${esc(s.name)}<button onclick="removeSkill(${s.id})" title="Remove">&times;</button></li>`).join("")
    || '<span class="muted">Nothing added yet</span>';
  $("teach-list").innerHTML = render("teach");
  $("learn-list").innerHTML = render("learn");
  $("st-teach").textContent = skills.filter(s => s.kind === "teach").length;
  $("st-learn").textContent = skills.filter(s => s.kind === "learn").length;
  refreshBadges();
}

$("add-skill").onclick = async () => {
  try {
    await api("/skills", "POST", { name: $("skill-name").value, kind: $("skill-kind").value });
    $("skill-name").value = "";
    $("skill-error").textContent = "";
    loadSkills();
  } catch (e) {
    $("skill-error").textContent = e.message;
  }
};

async function removeSkill(id) {
  await api("/skills/" + id, "DELETE");
  loadSkills();
}

$("save-bio").onclick = async () => {
  await api("/me", "PUT", { bio: $("bio").value });
  toast("Bio saved");
};

// ---------- matches ----------

async function loadMatches() {
  const list = await api("/matches");
  if (!list.length) {
    $("match-list").innerHTML = '<div class="empty" style="grid-column:1/-1">No matches yet.<br>Add a few skills you can teach and want to learn, and check back as more students join.</div>';
    return;
  }
  $("match-list").innerHTML = list.map(m => `
    <div class="card match ${m.mutual ? "mutual" : ""}">
      ${m.mutual ? '<span class="ribbon">MUTUAL SWAP</span>' : ""}
      <div class="who">
        ${avatarHtml(m.name)}
        <div><h4>${esc(m.name)}</h4><p>${esc(m.bio || "SkillSwap student")}</p></div>
      </div>
      ${m.they_teach_me.length ? `<div class="line">Can teach you</div>
        <div class="mini">${m.they_teach_me.map(s => `<span class="t">${esc(s)}</span>`).join("")}</div>` : ""}
      ${m.i_teach_them.length ? `<div class="line">Wants to learn from you</div>
        <div class="mini">${m.i_teach_them.map(s => `<span class="l">${esc(s)}</span>`).join("")}</div>` : ""}
      ${m.they_teach_me.map(s => `<button class="ask" onclick="openRequest(${m.id}, '${esc(m.name)}', '${esc(s)}')">Ask to learn ${esc(s)}</button>`).join("")}
    </div>`).join("");
}

function openRequest(toId, name, skill) {
  pendingReq = { to_id: toId, skill };
  $("modal-title").textContent = `Ask ${name} to teach you ${skill}`;
  $("modal-msg").value = `Hi ${name.split(" ")[0]}! Could you help me learn ${skill}?`;
  $("modal").classList.remove("hidden");
}
$("modal-cancel").onclick = () => $("modal").classList.add("hidden");
$("modal-send").onclick = async () => {
  try {
    await api("/requests", "POST", { ...pendingReq, message: $("modal-msg").value });
    $("modal").classList.add("hidden");
    toast("Request sent!");
  } catch (e) {
    toast(e.message);
  }
};

// ---------- requests ----------

async function loadRequests() {
  const list = await api("/requests");
  if (!list.length) {
    $("request-list").innerHTML = '<div class="empty">No requests yet. Head to Matches and say hi to someone.</div>';
    return;
  }
  $("request-list").innerHTML = list.map(r => {
    const text = r.direction === "incoming"
      ? `<b>${esc(r.other_name)}</b> wants to learn <b>${esc(r.skill)}</b> from you`
      : `You asked <b>${esc(r.other_name)}</b> to teach you <b>${esc(r.skill)}</b>`;
    const actions = r.direction === "incoming" && r.status === "pending"
      ? `<button onclick="respond(${r.id}, 'accept')">Accept</button>
         <button class="ghost dark" onclick="respond(${r.id}, 'decline')">Decline</button>` : "";
    return `<div class="card req">
      ${avatarHtml(r.other_name)}
      <div class="info">
        <p>${text}</p>
        ${r.message ? `<p class="msg">"${esc(r.message)}"</p>` : ""}
        ${r.other_email ? `<p class="contact">Contact: ${esc(r.other_email)}</p>` : ""}
      </div>
      <span class="status ${r.status}">${r.status}</span>
      ${actions}
    </div>`;
  }).join("");
}

async function respond(id, action) {
  await api(`/requests/${id}/respond`, "POST", { action });
  toast(action === "accept" ? "Accepted. Contact details shared." : "Request declined");
  loadRequests();
  refreshBadges();
}

if (token) start();
