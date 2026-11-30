// Public read-only client key (meant to be public in browser pages).
// Admin key is NEVER stored in JS files; it is kept in sessionStorage only.
window.FLAGPOLE_CLIENT_KEY = "fp_client_demo_2026";

const ADMIN_KEY_STORAGE = "flagpole:admin_key";

window.AppCommon = {
  getAdminKey() {
    try {
      return sessionStorage.getItem(ADMIN_KEY_STORAGE) || "";
    } catch (_err) {
      return "";
    }
  },

  setAdminKey(key) {
    try {
      const trimmed = (key || "").trim();
      if (trimmed) {
        sessionStorage.setItem(ADMIN_KEY_STORAGE, trimmed);
      } else {
        sessionStorage.removeItem(ADMIN_KEY_STORAGE);
      }
    } catch (_err) {
      // sessionStorage blocked
    }
  },

  hasAdminKey() {
    return this.getAdminKey().length > 0;
  },

  readHeaders() {
    const adminKey = this.getAdminKey();
    if (adminKey) {
      return { "X-Admin-Key": adminKey };
    }
    return { "X-Client-Key": window.FLAGPOLE_CLIENT_KEY };
  },

  writeHeaders() {
    const adminKey = this.getAdminKey();
    const headers = { "Content-Type": "application/json" };
    if (adminKey) {
      headers["X-Admin-Key"] = adminKey;
    } else {
      headers["X-Client-Key"] = window.FLAGPOLE_CLIENT_KEY;
    }
    return headers;
  },

  async apiFetch(url, options = {}) {
    const res = await fetch(url, options);
    let data = null;
    try {
      data = await res.json();
    } catch (_err) {
      data = null;
    }
    if (!res.ok) {
      const err = new Error((data && data.detail) || `Request failed (${res.status})`);
      err.status = res.status;
      err.code = data && data.error ? data.error : "http_error";
      err.data = data;
      throw err;
    }
    return data;
  },

  showToast(message, variant = "danger") {
    const container = document.getElementById("toastContainer");
    if (!container) return;

    const toastEl = document.createElement("div");
    toastEl.className = `toast align-items-center text-bg-${variant} border-0`;
    toastEl.setAttribute("role", "alert");
    toastEl.setAttribute("aria-live", "assertive");
    toastEl.setAttribute("aria-atomic", "true");

    const row = document.createElement("div");
    row.className = "d-flex";

    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close btn-close-white me-2 m-auto";
    closeBtn.setAttribute("data-bs-dismiss", "toast");
    closeBtn.setAttribute("aria-label", "Close");

    row.appendChild(body);
    row.appendChild(closeBtn);
    toastEl.appendChild(row);
    container.appendChild(toastEl);

    const toast = new bootstrap.Toast(toastEl, { delay: 4500 });
    toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
    toast.show();
  },

  relativeTime(isoString) {
    if (!isoString) return "-";
    const then = Date.parse(isoString);
    if (Number.isNaN(then)) return isoString;
    const diffSec = Math.max(0, Math.floor((Date.now() - then) / 1000));
    if (diffSec < 60) return `${diffSec} s ago`;
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins} min ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs} hr ago`;
    const days = Math.floor(hrs / 24);
    return `${days} d ago`;
  },

  isStaleFlag(flag) {
    if (flag.archived) return false;
    const fullyOff = !flag.enabled || flag.rollout_pct === 0;
    const fullyOn = flag.enabled && flag.rollout_pct === 100;
    if (!fullyOff && !fullyOn) return false;
    const updated = Date.parse(flag.updated_at);
    if (Number.isNaN(updated)) return false;
    const ageDays = (Date.now() - updated) / (1000 * 60 * 60 * 24);
    return ageDays > 14;
  },

  initAdminKeyModal(onChange) {
    const btn = document.getElementById("adminKeyBtn");
    const badge = document.getElementById("roleBadge");
    const modalEl = document.getElementById("adminKeyModal");
    const input = document.getElementById("adminKeyInput");
    const saveBtn = document.getElementById("saveAdminKeyBtn");
    const clearBtn = document.getElementById("clearAdminKeyBtn");

    function refreshBadge() {
      if (!badge) return;
      if (AppCommon.hasAdminKey()) {
        badge.textContent = "Admin";
        badge.className = "badge bg-success ms-1";
      } else {
        badge.textContent = "Read-only";
        badge.className = "badge bg-secondary ms-1";
      }
    }

    refreshBadge();
    if (!btn || !modalEl) return;

    const modal = new bootstrap.Modal(modalEl);

    btn.addEventListener("click", () => {
      if (input) input.value = AppCommon.getAdminKey();
      modal.show();
    });

    if (saveBtn) {
      saveBtn.addEventListener("click", () => {
        AppCommon.setAdminKey(input ? input.value : "");
        refreshBadge();
        modal.hide();
        AppCommon.showToast(
          AppCommon.hasAdminKey() ? "Admin key saved for this tab." : "Switched to read-only mode.",
          "primary"
        );
        if (onChange) onChange();
      });
    }

    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        AppCommon.setAdminKey("");
        if (input) input.value = "";
        refreshBadge();
        modal.hide();
        AppCommon.showToast("Admin key cleared.", "secondary");
        if (onChange) onChange();
      });
    }
  },
};
