const $ = id => document.getElementById(id);
const form = $("account");
let token = localStorage.getItem("token");
let mode = "login"; // "login", "signup" or "profile"

// Create an element. textContent (never innerHTML) stops injected HTML from running.
function el(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

for (const name of ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]) {
  const label = el("label"), box = el("input");
  Object.assign(box, { type: "checkbox", name: "allergens", value: name });
  label.append(box, " " + name.replace("_", " "));
  $("allergens").append(label);
}

async function api(path, method = "GET", body) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  if (response.ok) return response;
  if (response.status === 401 && path !== "/api/login") logout();
  const { detail } = await response.json().catch(() => ({}));
  throw new Error(typeof detail === "string" ? detail : "Check the fields and try again.");
}

function showForm(newMode) {
  mode = newMode;
  form.hidden = false;
  $("app").hidden = true;
  $("formError").textContent = "";
  $("formTitle").textContent = { login: "Log in", signup: "Create your account", profile: "Your profile" }[mode];
  $("save").textContent = { login: "Log in", signup: "Sign up", profile: "Save profile" }[mode];
  $("switch").textContent = { login: "New here? Sign up", signup: "I have an account", profile: "Back to chat" }[mode];
  $("details").hidden = mode === "login";
  for (const field of form.querySelectorAll("#details input, #details select")) field.disabled = mode === "login";
  for (const label of form.querySelectorAll(".auth")) {
    label.hidden = mode === "profile";
    label.firstElementChild.disabled = mode === "profile";
    label.firstElementChild.required = mode !== "profile";
  }
  form.address.required = mode !== "login";
}

function showChat() {
  form.hidden = true;
  $("app").hidden = $("nav").hidden = false;
  refreshCart();
}

function logout() {
  token = null;
  localStorage.removeItem("token");
  $("log").replaceChildren();
  $("nav").hidden = true;
  showForm("login");
}

form.onsubmit = async event => {
  event.preventDefault();
  const data = new FormData(form);
  const body = Object.fromEntries(data);
  if (mode !== "login") {
    body.allergens = data.getAll("allergens");
    body.budget = Number(body.budget);
  }
  try {
    const path = mode === "profile" ? "/api/me" : "/api/" + mode;
    const response = await api(path, mode === "profile" ? "PUT" : "POST", body);
    if (mode !== "profile") {
      token = (await response.json()).token;
      localStorage.setItem("token", token);
      form.reset();
    }
    showChat();
  } catch (error) { $("formError").textContent = error.message; }
};

$("switch").onclick = () => mode === "profile" ? showChat() : showForm(mode === "login" ? "signup" : "login");
$("logout").onclick = logout;
$("editProfile").onclick = async () => {
  const me = await (await api("/api/me")).json();
  showForm("profile");
  for (const key of ["address", "city", "diet", "budget"]) form[key].value = me[key] ?? "";
  for (const box of form.querySelectorAll("[name=allergens]")) box.checked = me.allergens.includes(box.value);
};

async function refreshCart() {
  const cart = await (await api("/api/cart")).json();
  const box = $("cart");
  box.replaceChildren();
  if (!cart.items.length) return box.append(el("p", "Nothing here yet. Ask Genie for a dish."));
  box.append(el("p", `${cart.restaurant}, about ${cart.eta_minutes} min`));
  for (const item of cart.items) {
    const line = el("div", "", "line"), remove = el("button", "Remove");
    remove.onclick = async () => {
      await api("/api/cart", "PUT", { dish_id: item.dish_id, quantity: 0 });
      refreshCart();
    };
    line.append(el("span", `${item.quantity} × ${item.name}, Rs ${item.price * item.quantity}`), remove);
    box.append(line);
  }
  box.append(el("p", `Total Rs ${cart.total}`, "total"));
}

function add(node) {
  $("log").append(node);
  $("log").scrollTop = $("log").scrollHeight;
  return node;
}

// The confirmation card is built from tool data, not from the model's words
function confirmCard(order) {
  const card = el("div", "", "confirm");
  card.append(el("h2", "Check your order"));
  for (const item of order.items) card.append(el("div", `${item.quantity} × ${item.name}, Rs ${item.price * item.quantity}`));
  card.append(el("p", `Total Rs ${order.total}, to ${order.address}`, "total"));
  if (order.over_budget) card.append(el("p", "This is over your budget.", "error"));
  const yes = el("button", "Yes, place order", "primary");
  yes.onclick = () => { if (!$("composer").lastElementChild.disabled) { yes.disabled = true; send("yes"); } };
  card.append(yes);
  add(card);
}

// Plain-English names for the tools: [while running, when done]
const LABELS = {
  search_restaurants: ["Searching restaurants", "Searched restaurants"],
  get_menu: ["Reading the menu", "Read the menu"],
  add_to_cart: ["Updating your cart", "Updated your cart"],
  view_cart: ["Checking your cart", "Checked your cart"],
  preview_order: ["Preparing your order", "Prepared your order"],
  place_order: ["Placing your order", "Order placed"],
  track_order: ["Tracking your order", "Tracked your order"],
  cancel_order: ["Cancelling your order", "Order cancelled"],
};

for (const chip of $("chips").children) {
  chip.onclick = () => { if (!$("composer").lastElementChild.disabled) send(chip.textContent); };
}

async function send(text) {
  const button = $("composer").lastElementChild;
  button.disabled = true;
  add(el("div", text, "bubble me"));
  let bubble = null;
  const rows = {};
  const wait = add(el("div", "Genie is thinking", "thinking"));

  function handle(event) {
    wait.remove();
    if (event.type === "text") {
      bubble ??= add(el("div", "", "bubble"));
      bubble.textContent += event.text;
      $("log").scrollTop = $("log").scrollHeight;
    } else if (event.type === "tool") {
      bubble = null;
      const row = add(el("details"));
      row.append(el("summary", (LABELS[event.name]?.[0] ?? event.name) + "…"), el("pre", event.args));
      rows[event.id] = row;
    } else if (event.type === "result") {
      const row = rows[event.id];
      row.className = event.ok ? "ok" : "failed";
      row.firstChild.textContent = event.ok ? (LABELS[event.name]?.[1] ?? event.name) : `${event.name} did not run`;
      row.append(el("pre", JSON.stringify(event.data, null, 2)));
      if (event.ok && event.name === "preview_order") confirmCard(event.data);
      refreshCart();
    } else if (event.type === "error") {
      add(el("div", event.message, "bubble error"));
    }
    // While a tool is working, or its result is being read, keep showing the indicator
    if (event.type === "tool" || event.type === "result") add(wait);
  }

  try {
    const response = await api("/api/chat", "POST", { message: text });
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop(); // the last piece may be incomplete
      for (const line of lines) handle(JSON.parse(line));
    }
  } catch (error) {
    add(el("div", error.message, "bubble error"));
  }
  wait.remove();
  button.disabled = false;
}

$("composer").onsubmit = event => {
  event.preventDefault();
  if ($("composer").lastElementChild.disabled) return;
  send($("input").value);
  $("input").value = "";
};

token ? showChat() : showForm("login");

// Show India time, since restaurant hours are in IST
function tick() {
  $("clock").textContent = new Date().toLocaleString("en-IN",
    { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short",
      hour: "numeric", minute: "2-digit" }) + " IST";
}
tick();
setInterval(tick, 10000); // refresh every 10 seconds
