const KEY_REGEX = /^[a-z][a-z0-9_]{2,39}$/;

const boardState = {
  flags: [],
  head: 0,
  offline: false,
  pendingDisable: null,
  conflictFlagKey: null,
};

const els = {
  headBadge: document.getElementById("headVersionBadge"),
  searchInput: document.getElementById("searchInput"),
  showArchivedCheck: document.getElementById("showArchivedCheck"),
  createSection: document.getElementById("createFlagCard"),
  readonlyNotice: document.getElementById("readonlyNotice"),
  createForm: document.getElementById("createFlagForm"),
  newKeyInput: document.getElementById("newFlagKey"),
  newDescInput: document.getElementById("newFlagDesc"),
  keyFeedback: document.getElementById("keyValidationFeedback"),
  createBtn: document.getElementById("createFlagBtn"),
  loadingSpinner: document.getElementById("loadingSpinner"),
  emptyState: document.getElementById("emptyState"),
  offlineBanner: document.getElementById("offlineBanner"),
  retryBtn: document.getElementById("retryBtn"),
  tableWrap: document.getElementById("flagsTableWrap"),
  tableBody: document.getElementById("flagsTableBody"),
  mobileCards: document.getElementById("flagsMobileCards"),
  resetBtn: document.getElementById("resetDemoBtn"),
};

const disableModalEl = document.getElementById("disableConfirmModal");
const disableModal = new bootstrap.Modal(disableModalEl);
const disableFlagName = document.getElementById("disableFlagName");
const disableNoteInput = document.getElementById("disableNoteInput");
const confirmDisableBtn = document.getElementById("confirmDisableBtn");

const conflictModalEl = document.getElementById("conflictModal");
const conflictModal = new bootstrap.Modal(conflictModalEl);
const conflictSummary = document.getElementById("conflictSummary");
const reloadConflictBtn = document.getElementById("reloadConflictBtn");

const archiveModalEl = document.getElementById("archiveConfirmModal");
const archiveModal = new bootstrap.Modal(archiveModalEl);
const archiveFlagName = document.getElementById("archiveFlagName");
const archiveNoteInput = document.getElementById("archiveNoteInput");
const confirmArchiveBtn = document.getElementById("confirmArchiveBtn");
let pendingArchiveKey = null;

function setAdminUiVisibility() {
  const isAdmin = AppCommon.hasAdminKey();
  els.createSection.hidden = !isAdmin;
  els.readonlyNotice.hidden = isAdmin;
  if (els.resetBtn) els.resetBtn.hidden = !isAdmin;
}

function statusBadgeInfo(flag) {
  if (flag.archived) return { text: "Archived", cls: "bg-secondary" };
  if (!flag.enabled) return { text: "Off", cls: "bg-danger" };
  if (flag.rollout_pct === 100) return { text: "On 100%", cls: "bg-success" };
  if (flag.rollout_pct === 0) return { text: "On 0%", cls: "bg-warning text-dark" };
  return { text: `Partial ${flag.rollout_pct}%`, cls: "bg-primary" };
}

function buildSwitchControl(flag, idPrefix, isAdmin) {
  const wrap = document.createElement("div");
  wrap.className = "form-check form-switch d-inline-flex align-items-center gap-2 mb-0";

  const input = document.createElement("input");
  input.type = "checkbox";
  input.className = "form-check-input";
  input.role = "switch";
  input.id = `${idPrefix}-sw-${flag.key}`;
  input.checked = Boolean(flag.enabled);
  input.disabled = !isAdmin || flag.archived || boardState.offline;

  const label = document.createElement("label");
  label.className = "form-check-label small fw-medium";
  label.htmlFor = input.id;
  label.textContent = flag.enabled ? "On" : "Off";

  input.addEventListener("change", () => {
    const nextEnabled = input.checked;
    if (!nextEnabled) {
      // revert switch until user confirms in modal with a note
      input.checked = true;
      boardState.pendingDisable = { flag };
      disableFlagName.textContent = flag.key;
      disableNoteInput.value = "";
      disableModal.show();
      setTimeout(() => disableNoteInput.focus(), 150);
    } else {
      patchFlag(flag, { enabled: true, note: "" });
    }
  });

  wrap.appendChild(input);
  wrap.appendChild(label);
  return wrap;
}

function buildRolloutControl(flag, isAdmin) {
  const wrap = document.createElement("div");
  wrap.className = "rollout-controls";

  const range = document.createElement("input");
  range.type = "range";
  range.className = "form-range";
  range.min = "0";
  range.max = "100";
  range.value = String(flag.rollout_pct);
  range.setAttribute("aria-label", `Rollout percentage slider for ${flag.key}`);
  range.disabled = !isAdmin || flag.archived || boardState.offline;

  const num = document.createElement("input");
  num.type = "number";
  num.className = "form-control form-control-sm";
  num.min = "0";
  num.max = "100";
  num.value = String(flag.rollout_pct);
  num.setAttribute("aria-label", `Rollout percentage for ${flag.key}`);
  num.disabled = !isAdmin || flag.archived || boardState.offline;

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "btn btn-sm btn-outline-primary";
  saveBtn.textContent = "Save";
  saveBtn.disabled = true;

  function syncDirty() {
    const val = Number(num.value);
    const dirty = !Number.isNaN(val) && val !== flag.rollout_pct;
    saveBtn.disabled = !isAdmin || flag.archived || boardState.offline || !dirty;
  }

  range.addEventListener("input", () => {
    num.value = range.value;
    syncDirty();
  });

  num.addEventListener("input", () => {
    const parsed = Number(num.value);
    if (!Number.isNaN(parsed) && parsed >= 0 && parsed <= 100) {
      range.value = String(parsed);
    }
    syncDirty();
  });

  saveBtn.addEventListener("click", () => {
    const pct = Number(num.value);
    if (Number.isNaN(pct) || pct < 0 || pct > 100) {
      AppCommon.showToast("Rollout percentage must be between 0 and 100.", "warning");
      return;
    }
    patchFlag(flag, { rollout_pct: pct, note: "" });
  });

  wrap.appendChild(range);
  wrap.appendChild(num);
  if (isAdmin && !flag.archived) {
    wrap.appendChild(saveBtn);
  }
  return wrap;
}

function renderFlags() {
  const query = (els.searchInput.value || "").trim().toLowerCase();
  const isAdmin = AppCommon.hasAdminKey();

  const filtered = boardState.flags.filter((f) => {
    if (!query) return true;
    return f.key.toLowerCase().includes(query) || (f.description || "").toLowerCase().includes(query);
  });

  els.headBadge.textContent = `v${boardState.head}`;
  els.tableBody.innerHTML = "";
  els.mobileCards.innerHTML = "";

  if (filtered.length === 0) {
    els.tableWrap.hidden = true;
    els.mobileCards.hidden = true;
    els.emptyState.hidden = false;
    const msgEl = document.getElementById("emptyStateText");
    msgEl.textContent =
      boardState.flags.length === 0
        ? "No flags yet. Create your first flag."
        : "No flags match your search.";
    return;
  }

  els.emptyState.hidden = true;
  els.tableWrap.hidden = false;
  els.mobileCards.hidden = false;

  filtered.forEach((flag) => {
    const badgeInfo = statusBadgeInfo(flag);
    const stale = AppCommon.isStaleFlag(flag);
    const lastText = `${AppCommon.relativeTime(flag.updated_at)}, by ${flag.last_actor || "admin"}`;

    // Desktop table row
    const tr = document.createElement("tr");
    if (flag.archived) tr.className = "table-light text-muted";

    const tdKey = document.createElement("td");
    const link = document.createElement("a");
    link.href = `/flag.html?key=${encodeURIComponent(flag.key)}`;
    link.className = "flag-key text-decoration-none";
    link.textContent = flag.key;
    tdKey.appendChild(link);

    const revNote = document.createElement("div");
    revNote.className = "small text-muted";
    revNote.textContent = `rev ${flag.rev}`;
    tdKey.appendChild(revNote);

    const tdDesc = document.createElement("td");
    tdDesc.textContent = flag.description || "-";
    if (stale) {
      const hint = document.createElement("div");
      hint.className = "stale-hint";
      hint.textContent = "Ready to clean up (unchanged > 14d)";
      tdDesc.appendChild(hint);
    }

    const tdSwitch = document.createElement("td");
    tdSwitch.appendChild(buildSwitchControl(flag, "tbl", isAdmin));

    const tdRollout = document.createElement("td");
    tdRollout.appendChild(buildRolloutControl(flag, isAdmin));

    const tdStatus = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `badge status-badge ${badgeInfo.cls}`;
    badge.textContent = badgeInfo.text;
    tdStatus.appendChild(badge);

    const tdUpdated = document.createElement("td");
    tdUpdated.className = "small text-muted";
    tdUpdated.textContent = lastText;

    const tdActions = document.createElement("td");
    tdActions.className = "text-end";
    if (isAdmin && !flag.archived) {
      const archBtn = document.createElement("button");
      archBtn.type = "button";
      archBtn.className = "btn btn-sm btn-outline-secondary";
      archBtn.textContent = "Archive";
      archBtn.disabled = boardState.offline;
      archBtn.addEventListener("click", () => {
        pendingArchiveKey = flag.key;
        archiveFlagName.textContent = flag.key;
        archiveNoteInput.value = "";
        archiveModal.show();
      });
      tdActions.appendChild(archBtn);
    }

    tr.append(tdKey, tdDesc, tdSwitch, tdRollout, tdStatus, tdUpdated, tdActions);
    els.tableBody.appendChild(tr);

    // Mobile stacked card (< 768px)
    const card = document.createElement("div");
    card.className = "card mb-3";

    const cardBody = document.createElement("div");
    cardBody.className = "card-body";

    const topRow = document.createElement("div");
    topRow.className = "d-flex justify-content-between align-items-start gap-2 mb-2";

    const leftMeta = document.createElement("div");
    const mLink = document.createElement("a");
    mLink.href = `/flag.html?key=${encodeURIComponent(flag.key)}`;
    mLink.className = "flag-key text-decoration-none d-block";
    mLink.textContent = flag.key;
    leftMeta.appendChild(mLink);

    const mBadge = document.createElement("span");
    mBadge.className = `badge status-badge mt-1 ${badgeInfo.cls}`;
    mBadge.textContent = badgeInfo.text;
    leftMeta.appendChild(mBadge);

    topRow.appendChild(leftMeta);
    topRow.appendChild(buildSwitchControl(flag, "mob", isAdmin));

    const mDesc = document.createElement("p");
    mDesc.className = "small text-muted mb-2";
    mDesc.textContent = flag.description || "-";

    const mRolloutLabel = document.createElement("div");
    mRolloutLabel.className = "small fw-medium mb-1";
    mRolloutLabel.textContent = "Rollout %";

    const mFooter = document.createElement("div");
    mFooter.className = "d-flex justify-content-between align-items-center mt-2 pt-2 border-top";

    const mTime = document.createElement("span");
    mTime.className = "small text-muted";
    mTime.textContent = lastText;
    mFooter.appendChild(mTime);

    if (isAdmin && !flag.archived) {
      const mArchBtn = document.createElement("button");
      mArchBtn.type = "button";
      mArchBtn.className = "btn btn-sm btn-outline-secondary";
      mArchBtn.textContent = "Archive";
      mArchBtn.disabled = boardState.offline;
      mArchBtn.addEventListener("click", () => {
        pendingArchiveKey = flag.key;
        archiveFlagName.textContent = flag.key;
        archiveNoteInput.value = "";
        archiveModal.show();
      });
      mFooter.appendChild(mArchBtn);
    }

    cardBody.append(topRow, mDesc, mRolloutLabel, buildRolloutControl(flag, isAdmin), mFooter);
    card.appendChild(cardBody);
    els.mobileCards.appendChild(card);
  });
}

async function loadFlags() {
  els.loadingSpinner.hidden = false;
  try {
    const includeArchived = els.showArchivedCheck.checked ? "true" : "false";
    const data = await AppCommon.apiFetch(`/api/flags?include_archived=${includeArchived}`, {
      headers: AppCommon.readHeaders(),
    });
    boardState.flags = data.flags || [];
    boardState.head = data.head || 0;
    boardState.offline = false;
    els.offlineBanner.hidden = true; els.offlineBanner.classList.add("d-none");
    renderFlags();
  } catch (err) {
    if (!err.status) {
      boardState.offline = true;
      els.offlineBanner.hidden = false; els.offlineBanner.classList.remove("d-none");
      renderFlags();
    } else {
      AppCommon.showToast(err.message, "danger");
    }
  } finally {
    els.loadingSpinner.hidden = true;
  }
}

async function patchFlag(flag, changes) {
  try {
    const payload = { rev: flag.rev, ...changes };
    await AppCommon.apiFetch(`/api/flags/${encodeURIComponent(flag.key)}`, {
      method: "PATCH",
      headers: AppCommon.writeHeaders(),
      body: JSON.stringify(payload),
    });
    AppCommon.showToast(`Updated ${flag.key}.`, "success");
    await loadFlags();
  } catch (err) {
    if (!err.status) {
      boardState.offline = true;
      els.offlineBanner.hidden = false; els.offlineBanner.classList.remove("d-none");
      AppCommon.showToast("Server not reachable. Is uvicorn running?", "danger");
      renderFlags();
      return;
    }

    if (err.status === 409 && err.code === "stale_rev" && err.data && err.data.current) {
      const cur = err.data.current;
      const attempted =
        changes.enabled !== undefined
          ? `enabled=${changes.enabled ? "On" : "Off"}`
          : `rollout=${changes.rollout_pct}%`;
      conflictSummary.textContent =
        `Flag "${flag.key}" was updated by someone else while you had rev ${flag.rev} open. ` +
        `Your edit (${attempted}) was not saved. Current server state is rev ${cur.rev}: ` +
        `${cur.enabled ? "On" : "Off"}, rollout ${cur.rollout_pct}%.`;
      conflictModal.show();
      return;
    }

    AppCommon.showToast(err.message, "danger");
    await loadFlags();
  }
}

els.newKeyInput.addEventListener("input", () => {
  const val = els.newKeyInput.value.trim();
  if (!val) {
    els.newKeyInput.classList.remove("is-valid", "is-invalid");
    els.keyFeedback.textContent = "Lowercase letters, digits, or underscore (3-40 chars, start with letter).";
    els.keyFeedback.className = "form-text";
    return;
  }
  if (KEY_REGEX.test(val)) {
    els.newKeyInput.classList.add("is-valid");
    els.newKeyInput.classList.remove("is-invalid");
    els.keyFeedback.textContent = "Valid key.";
    els.keyFeedback.className = "form-text text-success";
  } else {
    els.newKeyInput.classList.add("is-invalid");
    els.newKeyInput.classList.remove("is-valid");
    els.keyFeedback.textContent = "Use 3 to 40 lowercase letters, digits or _, starting with a letter.";
    els.keyFeedback.className = "form-text text-danger";
  }
});

els.createForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = els.newKeyInput.value.trim();
  const description = els.newDescInput.value.trim();

  els.createBtn.disabled = true;
  try {
    await AppCommon.apiFetch("/api/flags", {
      method: "POST",
      headers: AppCommon.writeHeaders(),
      body: JSON.stringify({ key, description }),
    });
    els.newKeyInput.value = "";
    els.newDescInput.value = "";
    els.newKeyInput.classList.remove("is-valid", "is-invalid");
    els.keyFeedback.textContent = "Lowercase letters, digits, or underscore (3-40 chars, start with letter).";
    els.keyFeedback.className = "form-text";
    AppCommon.showToast(`Created flag "${key}" (starts Off).`, "success");
    await loadFlags();
  } catch (err) {
    AppCommon.showToast(err.message, "danger");
  } finally {
    els.createBtn.disabled = false;
  }
});

confirmDisableBtn.addEventListener("click", async () => {
  const note = disableNoteInput.value.trim();
  if (!note) {
    AppCommon.showToast("Please add a short reason before turning a flag off.", "warning");
    disableNoteInput.focus();
    return;
  }
  const pending = boardState.pendingDisable;
  boardState.pendingDisable = null;
  disableModal.hide();
  if (pending) {
    await patchFlag(pending.flag, { enabled: false, note });
  }
});

confirmArchiveBtn.addEventListener("click", async () => {
  if (!pendingArchiveKey) return;
  const key = pendingArchiveKey;
  const note = archiveNoteInput.value.trim();
  pendingArchiveKey = null;
  archiveModal.hide();

  try {
    await AppCommon.apiFetch(`/api/flags/${encodeURIComponent(key)}/archive`, {
      method: "POST",
      headers: AppCommon.writeHeaders(),
      body: JSON.stringify({ note }),
    });
    AppCommon.showToast(`Archived flag "${key}".`, "secondary");
    await loadFlags();
  } catch (err) {
    AppCommon.showToast(err.message, "danger");
  }
});

reloadConflictBtn.addEventListener("click", () => {
  conflictModal.hide();
  loadFlags();
});

els.searchInput.addEventListener("input", renderFlags);
els.showArchivedCheck.addEventListener("change", loadFlags);
els.retryBtn.addEventListener("click", loadFlags);

if (els.resetBtn) {
  els.resetBtn.addEventListener("click", async () => {
    if (!window.confirm("Reset all flags, overrides, and change log back to sample-data.json?")) return;
    try {
      const res = await AppCommon.apiFetch("/api/admin/reset", {
        method: "POST",
        headers: AppCommon.writeHeaders(),
      });
      AppCommon.showToast(`Demo data reset (v${res.head}).`, "primary");
      await loadFlags();
    } catch (err) {
      AppCommon.showToast(err.message, "danger");
    }
  });
}

AppCommon.initAdminKeyModal(() => {
  setAdminUiVisibility();
  renderFlags();
});

setAdminUiVisibility();
loadFlags();
