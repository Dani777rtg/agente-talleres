const slug = location.pathname.split("/").pop();
const base = `/api/chat/${slug}`;
const $ = id => document.getElementById(id);
let last = 0, busy = false;

function add(sender, text) {
  if (!text) return;
  const div = document.createElement("div");
  div.className = "msg " + sender;
  div.textContent = text;   // nunca HTML: el texto puede venir de cualquiera
  $("log").append(div);
  $("log").scrollTop = $("log").scrollHeight;
}

async function api(path, body) {
  const response = await fetch(base + path, body && {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Revisa los datos.");
  return data;
}

function showReply(data) {
  add("bot", data.text);
  if (data.last) last = Math.max(last, data.last);
  $("options").replaceChildren(...(data.buttons || []).filter(b => b.action !== "human").map(b => {
    const button = document.createElement("button");
    button.textContent = b.label;
    button.onclick = () => exchange(b.label, "/action", {action: b.action});
    return button;
  }));
}

async function exchange(shown, path, body) {
  if (busy) return;
  busy = true;
  if (path === "/message") add("customer", shown);
  $("options").replaceChildren();
  try { showReply(await api(path, body)); }
  catch (error) { add("bot", error.message); }
  busy = false;
}

$("form").onsubmit = event => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || busy) return;
  $("text").value = "";
  exchange(text, "/message", {text});
};
$("human").onclick = () => exchange("", "/action", {action: "human"});
$("verify-open").onclick = () => { $("verify").hidden = !$("verify").hidden; };
$("phone-form").onsubmit = async event => {
  event.preventDefault();
  try { add("bot", (await api("/code", {phone: $("phone").value})).detail); }
  catch (error) { add("bot", error.message); }
};
$("code-form").onsubmit = async event => {
  event.preventDefault();
  try { add("bot", (await api("/verify", {code: $("code").value})).detail); $("verify").hidden = true; }
  catch (error) { add("bot", error.message); }
};

api("").then(data => {
  document.title = data.name;
  $("name").textContent = data.name;
  $("logo").src = `/static/logos/${slug}.svg`;
  add("bot", data.greeting);
  for (const m of data.messages) { add(m.sender, m.content); last = Math.max(last, m.id); }
});

setInterval(async () => {
  if (busy || document.hidden) return;
  try {
    for (const m of await api(`/messages?after=${last}`)) {
      if (m.id > last) { add("staff", m.content); last = m.id; }
    }
  } catch { /* se reintenta en la siguiente vuelta */ }
}, 4000);
