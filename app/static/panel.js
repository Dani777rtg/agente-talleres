const $ = id => document.getElementById(id);
let open = null, names = {};

async function api(path, body) {
  const response = await fetch("/api/panel" + path, body !== undefined ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  if (response.status === 401 && path !== "/login") show(false);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Error");
  return data;
}

function show(inside) { $("app").hidden = !inside; $("login").hidden = inside; }
function button(label, action, className = "") {
  const b = document.createElement("button");
  b.textContent = label; b.className = className; b.onclick = action;
  return b;
}
function row(cells) {
  const tr = document.createElement("tr");
  for (const value of cells) {
    const td = document.createElement("td");
    td.append(value instanceof Node ? value : document.createTextNode(value ?? ""));
    tr.append(td);
  }
  return tr;
}
const when = iso => new Date(iso).toLocaleString("es-CO", {timeZone: "America/Bogota", dateStyle: "medium", timeStyle: "short"});

async function load() {
  const data = await api("/data");
  show(true);
  names = Object.fromEntries(data.workshops.map(w => [w.id, w.name]));
  $("title").textContent = data.user.role === "platform" ? "Todos los talleres" : names[data.user.workshop_id];
  $("link").textContent = data.user.role === "staff"
    ? (data.workshops[0].linked ? "Avisos por Telegram: activos."
       : `Para recibir avisos en Telegram, escribe al bot: /vincular ${data.workshops[0].staff_link_code}`)
    : "";
  $("talks").replaceChildren(...data.conversations.map(c => {
    const tag = document.createElement("span");
    tag.className = "tag " + c.status;
    tag.textContent = c.status === "human" ? "Necesita persona" : "Agente";
    return row([names[c.workshop_id], c.name ? `${c.name} (+${c.phone})` : "Visitante", c.channel, tag,
                button("Ver", () => view(c))]);
  }));
  $("appointments").replaceChildren(...data.appointments.map(a => row([
    names[a.workshop_id], when(a.starts), a.service, `${a.contact_name} (+${a.phone})`,
    `$${a.final_price.toLocaleString("es-CO")}${a.discount_percent ? ` (-${a.discount_percent}%)` : ""}`,
    a.status === "cancelled" ? "Cancelada" : a.future ? "Pendiente" : "Realizada",
    a.status === "confirmed" && a.future ? button("Cancelar", async () => {
      if (!confirm(`¿Cancelar la cita de ${a.contact_name}?`)) return;
      await api(`/appointments/${a.workshop_id}/${a.id}/cancel`, {});
      load();
    }, "danger") : ""])));
  if (open) refresh();
}

async function view(c) {
  open = c;
  $("detail").hidden = false;
  $("detail-title").textContent = `Conversación #${c.id} · ${names[c.workshop_id]}`;
  await refresh();
  $("detail").scrollIntoView({behavior: "smooth"});
}

async function refresh() {
  const messages = await api(`/conversations/${open.workshop_id}/${open.id}`);
  $("log").replaceChildren(...messages.map(m => {
    const div = document.createElement("div");
    div.className = "msg " + m.sender;
    div.textContent = m.content;
    return div;
  }));
}

$("login").onsubmit = async event => {
  event.preventDefault();
  try { await api("/login", {username: $("user").value, password: $("pass").value}); $("pass").value = ""; load(); }
  catch (error) { $("error").textContent = error.message; }
};
$("logout").onclick = async () => { await api("/logout", {}); open = null; show(false); };
$("reply").onsubmit = async event => {
  event.preventDefault();
  const text = $("answer").value.trim();
  if (!text) return;
  $("answer").value = "";
  await api(`/conversations/${open.workshop_id}/${open.id}/reply`, {text});
  load();
};
$("back").onclick = async () => { await api(`/conversations/${open.workshop_id}/${open.id}/return`, {}); load(); };

load().catch(() => show(false));
setInterval(() => { if (!$("app").hidden && !document.hidden) load().catch(() => {}); }, 8000);
