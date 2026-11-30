const DEFAULT_USERS = ["asha", "ben", "chen", "dev", "ela", "farah", "gopi", "hina", "isha", "jay"];

const PRODUCTS = [
  { id: 1, name: "Wireless Earbuds", price: 1499, tag: "Audio" },
  { id: 2, name: "LED Study Lamp", price: 899, tag: "Desk" },
  { id: 3, name: "Canvas Daypack", price: 1299, tag: "Travel" },
  { id: 4, name: "Compact Keyboard", price: 2499, tag: "Desk" },
];

const cart = [{ id: 1, name: "Wireless Earbuds", price: 1499, qty: 1 }];
let activeClient = null;
let currentUser = new URLSearchParams(window.location.search).get("user") || "farah";

const els = {
  userSelect: document.getElementById("demoUserSelect"),
  statusBadge: document.getElementById("connectionBadge"),
  clearCacheBtn: document.getElementById("clearCacheBtn"),
  productGrid: document.getElementById("productGrid"),
  cartList: document.getElementById("cartList"),
  cartTotal: document.getElementById("cartTotal"),
  debugVersion: document.getElementById("debugVersion"),
  debugUser: document.getElementById("debugUser"),
  debugLatency: document.getElementById("debugLatency"),
  debugBody: document.getElementById("debugFlagsBody"),
  chatToggleBtn: document.getElementById("chatToggleBtn"),
  chatPopup: document.getElementById("chatPopup"),
  oldCheckoutForm: document.getElementById("oldCheckoutForm"),
  newCheckoutForm: document.getElementById("newCheckoutForm"),
};

function renderProducts() {
  els.productGrid.innerHTML = "";
  PRODUCTS.forEach((p) => {
    const col = document.createElement("div");
    col.className = "col-sm-6";

    const card = document.createElement("div");
    card.className = "card h-100";

    const body = document.createElement("div");
    body.className = "card-body d-flex flex-column";

    const thumb = document.createElement("div");
    thumb.className = "product-thumb mb-2";
    thumb.textContent = p.tag;

    const title = document.createElement("h6");
    title.className = "card-title mb-1";
    title.textContent = p.name;

    const price = document.createElement("div");
    price.className = "text-muted small mb-3";
    price.textContent = `Rs. ${p.price.toLocaleString("en-IN")}`;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm btn-outline-primary mt-auto";
    btn.textContent = "Add to Cart";
    btn.addEventListener("click", () => {
      const existing = cart.find((c) => c.id === p.id);
      if (existing) existing.qty += 1;
      else cart.push({ ...p, qty: 1 });
      renderCart();
      AppCommon.showToast(`Added ${p.name} to cart.`, "primary");
    });

    body.append(thumb, title, price, btn);
    card.appendChild(body);
    col.appendChild(card);
    els.productGrid.appendChild(col);
  });
}

function renderCart() {
  els.cartList.innerHTML = "";
  let total = 0;
  cart.forEach((item) => {
    total += item.price * item.qty;
    const li = document.createElement("li");
    li.className = "list-group-item d-flex justify-content-between align-items-center small";

    const nameSpan = document.createElement("span");
    nameSpan.textContent = `${item.name} x${item.qty}`;

    const priceSpan = document.createElement("span");
    priceSpan.textContent = `Rs. ${(item.price * item.qty).toLocaleString("en-IN")}`;

    li.append(nameSpan, priceSpan);
    els.cartList.appendChild(li);
  });
  els.cartTotal.textContent = `Rs. ${total.toLocaleString("en-IN")}`;
}

function updateDebugPanel(info) {
  els.debugVersion.textContent = `v${info.version}`;
  els.debugUser.textContent = info.user;

  if (info.lastLatencyMs !== null && info.lastLatencyMs !== undefined) {
    els.debugLatency.textContent = `Last update applied ${(info.lastLatencyMs / 1000).toFixed(2)} s after change`;
  } else {
    els.debugLatency.textContent = "Waiting for next flag change";
  }

  // Toggle dark_mode class cleanly
  document.body.classList.toggle("shop-dark", Boolean(info.flags.dark_mode));

  els.debugBody.innerHTML = "";
  const keys = Object.keys(info.flags || {}).sort();
  if (keys.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 3;
    td.className = "text-muted small";
    td.textContent = "No flags evaluated yet.";
    tr.appendChild(td);
    els.debugBody.appendChild(tr);
    return;
  }

  keys.forEach((k) => {
    const tr = document.createElement("tr");

    const tdKey = document.createElement("td");
    tdKey.className = "mono small";
    tdKey.textContent = k;

    const tdVal = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = info.flags[k] ? "badge bg-success" : "badge bg-secondary";
    badge.textContent = info.flags[k] ? "true" : "false";
    tdVal.appendChild(badge);

    const tdReason = document.createElement("td");
    tdReason.className = "mono small";
    tdReason.textContent = (info.reasons && info.reasons[k]) || "-";

    tr.append(tdKey, tdVal, tdReason);
    els.debugBody.appendChild(tr);
  });
}

function updateConnectionBadge({ online, savedAt }) {
  if (online) {
    els.statusBadge.className = "badge bg-success";
    els.statusBadge.textContent = "Online";
  } else {
    els.statusBadge.className = "badge bg-warning text-dark";
    if (savedAt) {
      const timeStr = new Date(savedAt).toISOString().slice(11, 19);
      els.statusBadge.textContent = `Offline, using flags from ${timeStr} UTC`;
    } else {
      els.statusBadge.textContent = "Offline (safe defaults)";
    }
  }
}

function startForUser(user) {
  if (activeClient) activeClient.stop();
  currentUser = user;
  els.userSelect.value = user;

  activeClient = FlagPole.createClient({
    user,
    clientKey: window.FLAGPOLE_CLIENT_KEY,
    onUpdate: updateDebugPanel,
    onStatus: updateConnectionBadge,
    onFallbackUser: (fallbackUser) => {
      currentUser = fallbackUser;
      els.userSelect.value = fallbackUser;
      AppCommon.showToast(`Unknown user requested; switched to "${fallbackUser}".`, "warning");
    },
  });
  activeClient.start();
}

async function initUsers() {
  let users = DEFAULT_USERS;
  try {
    users = await AppCommon.apiFetch("/api/users", {
      headers: { "X-Client-Key": window.FLAGPOLE_CLIENT_KEY },
    });
  } catch (_err) {
    // offline at page load -> keep seeded list
  }

  els.userSelect.innerHTML = "";
  users.forEach((u) => {
    const opt = document.createElement("option");
    opt.value = u;
    opt.textContent = u;
    els.userSelect.appendChild(opt);
  });

  // if query param had an unknown user, still pass it once so fallback logic runs
  if (users.includes(currentUser)) {
    els.userSelect.value = currentUser;
  }

  startForUser(currentUser);
}

els.userSelect.addEventListener("change", () => {
  startForUser(els.userSelect.value);
});

els.clearCacheBtn.addEventListener("click", () => {
  FlagPole.clearSnapshots();
  AppCommon.showToast("Cleared cached localStorage snapshots.", "secondary");
});

if (els.chatToggleBtn && els.chatPopup) {
  els.chatToggleBtn.addEventListener("click", () => {
    els.chatPopup.hidden = !els.chatPopup.hidden;
  });
}

[els.oldCheckoutForm, els.newCheckoutForm].forEach((form) => {
  if (!form) return;
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    AppCommon.showToast("Demo order placed (no real payment made).", "success");
  });
});

renderProducts();
renderCart();
initUsers();
