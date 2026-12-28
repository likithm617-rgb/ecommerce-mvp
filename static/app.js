let currentUser = null;
let cartState = { items: [], subtotal: "0.00" };
const authModalEl = document.getElementById("authModal");
const authModal = authModalEl ? new bootstrap.Modal(authModalEl) : null;

function showAlert(msg, type = "info") {
  const box = document.getElementById("alertBox");
  box.textContent = msg;
  box.className = `alert alert-${type}`;
}

async function api(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (["POST", "PATCH", "PUT", "DELETE"].includes(method)) {
    headers["X-Requested-With"] = "XMLHttpRequest";
    if (options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
  }
  const res = await fetch(url, { ...options, method, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function renderAuthUI() {
  const label = document.getElementById("currentUserLabel");
  const openBtn = document.getElementById("openAuthBtn");
  const logoutBtn = document.getElementById("logoutBtn");
  const adminCard = document.getElementById("adminProductCard");

  if (currentUser) {
    label.textContent = `${currentUser.email} (${currentUser.role})`;
    openBtn.classList.add("d-none");
    logoutBtn.classList.remove("d-none");
    adminCard.classList.toggle("d-none", currentUser.role !== "ADMIN");
  } else {
    label.textContent = "Guest";
    openBtn.classList.remove("d-none");
    logoutBtn.classList.add("d-none");
    adminCard.classList.add("d-none");
  }
  syncCheckoutButton();
}

function syncCheckoutButton() {
  const checkoutBtn = document.getElementById("checkoutBtn");
  checkoutBtn.disabled = !currentUser || cartState.items.length === 0;
}

async function loadMe() {
  try {
    const data = await api("/api/auth/me");
    currentUser = data.user;
  } catch {
    currentUser = null;
  }
  renderAuthUI();
}

async function loadProducts(q = "") {
  const qs = q ? `?q=${encodeURIComponent(q)}` : "";
  const data = await api(`/api/products${qs}`);
  const grid = document.getElementById("productsGrid");
  if (!data.products.length) {
    grid.innerHTML = `<div class="col"><div class="text-muted">No products yet.</div></div>`;
    return;
  }
  grid.innerHTML = data.products.map(p => `
    <div class="col">
      <div class="card h-100">
        ${p.image_url ? `<img src="${p.image_url}" class="card-img-top" style="height:160px;object-fit:cover;" alt="">` : ""}
        <div class="card-body d-flex flex-column">
          <h5 class="card-title h6">${p.name}</h5>
          <p class="card-text small text-muted flex-grow-1">${p.description || ""}</p>
          <div class="d-flex justify-content-between align-items-center mt-2">
            <span class="fw-semibold">$${p.price}</span>
            <span class="badge text-bg-secondary">Stock: ${p.stock}</span>
          </div>
          <button
            class="btn btn-sm btn-outline-primary mt-3"
            data-action="add-to-cart"
            data-product-id="${p.id}"
            ${p.stock < 1 ? "disabled" : ""}
          >
            ${p.stock < 1 ? "Out of Stock" : "Add to Cart"}
          </button>
        </div>
      </div>
    </div>
  `).join("");
}

async function loadCart() {
  const container = document.getElementById("cartItems");
  const subtotalEl = document.getElementById("cartSubtotal");
  if (!currentUser) {
    cartState = { items: [], subtotal: "0.00" };
    container.innerHTML = `<div class="text-muted small">Login to manage your cart.</div>`;
    subtotalEl.textContent = "0.00";
    syncCheckoutButton();
    return;
  }
  const data = await api("/api/cart");
  cartState = data;
  subtotalEl.textContent = data.subtotal;
  syncCheckoutButton();

  if (!data.items.length) {
    container.innerHTML = `<div class="text-muted small">Cart is empty.</div>`;
    return;
  }
  container.innerHTML = data.items.map(i => `
    <div class="border rounded p-2 d-flex justify-content-between align-items-center gap-2">
      <div>
        <div class="small fw-semibold">${i.name}</div>
        <div class="small text-muted">$${i.price} each · Line: $${i.line_total}</div>
      </div>
      <div class="btn-group btn-group-sm" role="group">
        <button class="btn btn-outline-secondary" data-action="dec-qty" data-product-id="${i.product_id}" data-qty="${i.quantity}">-</button>
        <span class="btn btn-light disabled">${i.quantity}</span>
        <button class="btn btn-outline-secondary" data-action="inc-qty" data-product-id="${i.product_id}" data-qty="${i.quantity}" data-stock="${i.stock}" ${i.quantity >= i.stock ? "disabled" : ""}>+</button>
        <button class="btn btn-outline-danger" data-action="remove-item" data-product-id="${i.product_id}">×</button>
      </div>
    </div>
  `).join("");
}

async function loadOrders() {
  const container = document.getElementById("ordersList");
  if (!currentUser) {
    container.innerHTML = `<div class="text-muted small">Login to view orders.</div>`;
    return;
  }
  const isAdmin = currentUser.role === "ADMIN";
  const data = await api(isAdmin ? "/api/orders?all=1" : "/api/orders");
  if (!data.orders.length) {
    container.innerHTML = `<div class="text-muted small">No orders yet.</div>`;
    return;
  }
  const statuses = ["PLACED", "PACKED", "SHIPPED", "DELIVERED"];
  container.innerHTML = data.orders.map(o => `
    <div class="border rounded p-2 small">
      <div class="d-flex justify-content-between align-items-center gap-2">
        <strong>Order #${o.id}</strong>
        ${isAdmin ? `
          <select class="form-select form-select-sm w-auto" data-action="order-status" data-order-id="${o.id}">
            ${statuses.map(s => `<option value="${s}" ${o.status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
        ` : `<span class="badge text-bg-dark">${o.status}</span>`}
      </div>
      <div class="text-muted mt-1">${isAdmin ? `${o.email} · ` : ""}Total: $${o.total_amount}</div>
    </div>
  `).join("");
}

document.getElementById("productsGrid").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-action='add-to-cart']");
  if (!btn) return;
  if (!currentUser) return showAlert("Please login first.", "warning");
  try {
    await api("/api/cart/items", {
      method: "POST",
      body: JSON.stringify({ product_id: Number(btn.dataset.productId), quantity: 1 }),
    });
    await loadCart();
    showAlert("Added to cart.", "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("cartItems").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-action]");
  if (!btn) return;
  const productId = Number(btn.dataset.productId);
  const qty = Number(btn.dataset.qty || 1);
  const stock = Number(btn.dataset.stock || 0);
  try {
    if (btn.dataset.action === "remove-item") {
      await api(`/api/cart/items/${productId}`, { method: "DELETE" });
    } else if (btn.dataset.action === "dec-qty") {
      if (qty <= 1) {
        await api(`/api/cart/items/${productId}`, { method: "DELETE" });
      } else {
        await api(`/api/cart/items/${productId}`, {
          method: "PATCH",
          body: JSON.stringify({ quantity: qty - 1 }),
        });
      }
    } else if (btn.dataset.action === "inc-qty") {
      if (qty >= stock) return showAlert(`Only ${stock} units in stock.`, "warning");
      await api(`/api/cart/items/${productId}`, {
        method: "PATCH",
        body: JSON.stringify({ quantity: qty + 1 }),
      });
    }
    await loadCart();
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("ordersList").addEventListener("change", async (e) => {
  const select = e.target.closest("select[data-action='order-status']");
  if (!select) return;
  try {
    await api(`/api/orders/${Number(select.dataset.orderId)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status: select.value }),
    });
    showAlert(`Order #${select.dataset.orderId} updated to ${select.value}.`, "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/auth/login", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    authModal?.hide();
    await refreshAll();
    showAlert("Logged in.", "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/auth/register", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    authModal?.hide();
    await refreshAll();
    showAlert("Account created.", "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("logoutBtn").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" });
  await refreshAll();
  showAlert("Logged out.", "info");
});

document.getElementById("searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  await loadProducts(document.getElementById("searchInput").value.trim());
});

document.getElementById("addProductForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/products", { method: "POST", body: JSON.stringify(Object.fromEntries(fd)) });
    e.target.reset();
    await loadProducts();
    showAlert("Product added.", "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

document.getElementById("checkoutBtn").addEventListener("click", async () => {
  try {
    const res = await api("/api/orders/checkout", { method: "POST" });
    await Promise.all([loadProducts(), loadCart(), loadOrders()]);
    showAlert(`Order #${res.order.id} placed!`, "success");
  } catch (err) {
    showAlert(err.message, "danger");
  }
});

async function refreshAll() {
  await loadMe();
  await Promise.all([loadProducts(), loadCart(), loadOrders()]);
}

refreshAll();