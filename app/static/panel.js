const $ = id => document.getElementById(id);
let open = null, names = {}, managing = false;

async function api(path, body) {
  const response = await fetch("/api/panel" + path, body !== undefined ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  if (response.status === 401 && path !== "/login") { managing = false; show(false); }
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
  // La edición se carga una sola vez: el refresco automático no pisa lo que estás escribiendo.
  if (!managing) {
    managing = true;
    const options = data.workshops.map(w => new Option(w.name, w.id));
    $("shop").replaceChildren(...options);
    $("accounts").hidden = data.user.role !== "platform";
    $("new-user").workshop_id.replaceChildren(
      ...data.workshops.map(w => new Option("Solo " + w.name, w.id)), new Option("Administrador", ""));
    await loadShop();
    if (data.user.role === "platform") await loadUsers();
  }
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

const DAY_NAMES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];

function input(value, label, type = "text") {
  const field = document.createElement("input");
  field.type = type; field.value = value; field.setAttribute("aria-label", label);
  return field;
}

async function save(path, body) {
  try {
    await api(path, body);
    $("saved").textContent = "Guardado.";
    await loadShop();
    if (!$("accounts").hidden) await loadUsers();
    return true;
  } catch (error) {
    $("saved").textContent = typeof error.message === "string" && !error.message.startsWith("[object")
      ? error.message : "Revisa los datos.";
    return false;
  } finally { $("saved").scrollIntoView({block: "nearest"}); }
}

async function loadShop() {
  const id = $("shop").value;
  const data = await api(`/manage/${id}`);
  $("customers").replaceChildren(...data.customers.map(c => {
    const name = input(c.name, "Nombre"), phone = input(c.phone, "Celular");
    return row([name, phone, c.visits, button("Guardar", () =>
      save(`/manage/${id}/customers/${c.id}`, {name: name.value, phone: phone.value}))]);
  }));
  $("services").replaceChildren(...data.services.map(s => {
    const name = input(s.name, "Servicio"), price = input(s.price_cop, "Precio", "number"),
          minutes = input(s.duration_min, "Minutos", "number");
    return row([name, price, minutes, button("Guardar", () => save(`/manage/${id}/services/${s.id}`,
      {name: name.value, price_cop: price.value, duration_min: minutes.value}))]);
  }));
  $("hours").replaceChildren(...DAY_NAMES.map((day, weekday) => {
    const found = data.hours.find(h => h.weekday === weekday);
    return row([day, input(found ? found.opens.slice(0, 5) : "", `Abre ${day}`, "time"),
                input(found ? found.closes.slice(0, 5) : "", `Cierra ${day}`, "time")]);
  }));
  for (const [key, value] of Object.entries(data.settings)) $("settings").elements[key].value = value;
}

async function loadUsers() {
  $("users").replaceChildren(...(await api("/users")).map(u => row([
    u.username, u.role === "platform" ? "Administrador" : "Solo " + names[u.workshop_id],
    button("Borrar", () => {
      if (confirm(`¿Borrar el usuario ${u.username}?`)) save(`/users/${encodeURIComponent(u.username)}/delete`, {});
    }, "danger")])));
}

const fields = form => Object.fromEntries(new FormData(form));
for (const [form, path] of [["new-customer", "customers"], ["new-service", "services"], ["settings", "settings"]]) {
  $(form).onsubmit = async event => {
    event.preventDefault();
    if (await save(`/manage/${$("shop").value}/${path}`, fields($(form))) && form !== "settings") $(form).reset();
  };
}
$("new-user").onsubmit = async event => {
  event.preventDefault();
  const body = fields($("new-user"));
  body.workshop_id = body.workshop_id ? Number(body.workshop_id) : null;
  if (await save("/users", body)) $("new-user").reset();
};
$("save-hours").onclick = () => {
  const days = [...$("hours").rows].map((tr, weekday) => {
    const [opens, closes] = tr.querySelectorAll("input");
    return {weekday, opens: opens.value, closes: closes.value};
  }).filter(d => d.opens || d.closes);
  if (days.some(d => !d.opens || !d.closes)) { $("saved").textContent = "Cada día necesita apertura y cierre, o ambos vacíos."; return; }
  save(`/manage/${$("shop").value}/hours`, days);
};
$("shop").onchange = () => loadShop();

$("login").onsubmit = async event => {
  event.preventDefault();
  try { await api("/login", {username: $("user").value, password: $("pass").value}); $("pass").value = ""; $("error").textContent = ""; load(); }
  catch (error) { $("error").textContent = error.message; }
};
$("logout").onclick = async () => { await api("/logout", {}); open = null; managing = false; $("detail").hidden = true; show(false); };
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
