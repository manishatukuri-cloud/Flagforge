const params = new URLSearchParams(window.location.search);
const flagKey = params.get("key") || "";

let flagData = null;

const els = {
  spinner: document.getElementById("detailSpinner"),
  errorBox: document.getElementById("detailError"),
  content: document.getElementById("detailContent"),
  title: document.getElementById("flagTitle"),
  desc: document.getElementById("flagDescription"),
  statusBadge: document.getElementById("flagStatusBadge"),
  metaLine: document.getElementById("flagMeta"),
  recentWarn: document.getElementById("recentlyEvaluatedWarn"),
  archiveBtn: document.getElementById("detailArchiveBtn"),
  previewSlider: document.getElementById("previewSlider"),
  previewPctLabel: document.getElementById("previewPctLabel"),
  previewEnabledCheck: document.getElementById("previewEnabledCheck"),
  previewBody: document.getElementById("previewTableBody"),
  previewSummary: document.getElementById("previewSummary"),
  overridesBody: document.getElementById("overridesTableBody"),
  overridesEmpty: document.getElementById("overridesEmpty"),
  addOverrideForm: document.getElementById("addOverrideForm"),
  overrideUserSelect: document.getElementById("overrideUserSelect"),
  overrideValueSelect: document.getElementById("overrideValueSelect"),
  historyBody: document.getElementById("historyTableBody"),
  historyEmpty: document.getElementById("historyEmpty"),
};

function evalPreviewRow(user, b, enabled, pct, overrideMap, archived) {
  if (archived) return { value: false, reason: "unknown flag" };
  if (!enabled) return { value: false, reason: "off" };
  if (user in overrideMap) return { value: overrideMap[user], reason: "override" };
  if (b < pct) return { value: true, reason: `rollout: bucket ${b} < ${pct}` };
  return { value: false, reason: `rollout: bucket ${b} >= ${pct}` };
}

function renderPreview() {
  if (!flagData) return;
  const pct = Number(els.previewSlider.value);
  const enabled = els.previewEnabledCheck.checked;
  els.previewPctLabel.textContent = `${pct}%`;

  const ovMap = {};
  (flagData.overrides || []).forEach((o) => {
    ovMap[o.user_id] = Boolean(o.value);
  });

  const users = Object.keys(flagData.buckets || {}).sort();
  els.previewBody.innerHTML = "";
  let onCount = 0;

  users.forEach((user) => {
    const b = flagData.buckets[user];
    const res = evalPreviewRow(user, b, enabled, pct, ovMap, flagData.archived);
    if (res.value) onCount++;

    const tr = document.createElement("tr");
    const tdUser = document.createElement("td");
    tdUser.className = "fw-medium";
    tdUser.textContent = user;

    const tdBucket = document.createElement("td");
    tdBucket.className = "mono";
    tdBucket.textContent = String(b);

    const tdResult = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = res.value ? "badge bg-success" : "badge bg-secondary";
    badge.textContent = res.value ? "ON" : "OFF";
    tdResult.appendChild(badge);

    const tdReason = document.createElement("td");
    tdReason.className = "mono small";
    tdReason.textContent = res.reason;

    tr.append(tdUser, tdBucket, tdResult, tdReason);
    els.previewBody.appendChild(tr);
  });

  els.previewSummary.textContent = `${onCount} of ${users.length} demo users receive this flag`;
}

function renderOverrides() {
  const isAdmin = AppCommon.hasAdminKey();
  els.addOverrideForm.hidden = !isAdmin || flagData.archived;

  const list = flagData.overrides || [];
  els.overridesBody.innerHTML = "";
  els.overridesEmpty.hidden = list.length > 0;

  list.forEach((ov) => {
    const tr = document.createElement("tr");

    const tdUser = document.createElement("td");
    tdUser.textContent = ov.user_id;

    const tdVal = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = ov.value ? "badge bg-success" : "badge bg-danger";
    badge.textContent = ov.value ? "Force ON" : "Force OFF";
    tdVal.appendChild(badge);

    const tdTime = document.createElement("td");
    tdTime.className = "small text-muted";
    tdTime.textContent = AppCommon.relativeTime(ov.created_at);

    const tdAct = document.createElement("td");
    tdAct.className = "text-end";
    if (isAdmin && !flagData.archived) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-sm btn-outline-danger";
      btn.textContent = "Remove";
      btn.addEventListener("click", () => removeOverride(ov.user_id));
      tdAct.appendChild(btn);
    }

    tr.append(tdUser, tdVal, tdTime, tdAct);
    els.overridesBody.appendChild(tr);
  });

  // populate user dropdown
  els.overrideUserSelect.innerHTML = "";
  Object.keys(flagData.buckets || {})
    .sort()
    .forEach((u) => {
      const opt = document.createElement("option");
      opt.value = u;
      opt.textContent = u;
      els.overrideUserSelect.appendChild(opt);
    });
}

function renderHistory() {
  const hist = flagData.history || [];
  els.historyBody.innerHTML = "";
  els.historyEmpty.hidden = hist.length > 0;

  hist.forEach((c) => {
    const tr = document.createElement("tr");

    const tdVer = document.createElement("td");
    tdVer.className = "mono";
    tdVer.textContent = `v${c.version}`;

    const tdTime = document.createElement("td");
    tdTime.className = "small text-muted mono";
    tdTime.textContent = c.ts;

    const tdField = document.createElement("td");
    tdField.textContent = c.field;

    const tdChange = document.createElement("td");
    tdChange.className = "mono small";
    tdChange.textContent = c.old_value === null ? c.new_value : `${c.old_value} -> ${c.new_value}`;

    const tdActor = document.createElement("td");
    tdActor.textContent = c.actor;

    const tdNote = document.createElement("td");
    tdNote.textContent = c.note || "-";

    tr.append(tdVer, tdTime, tdField, tdChange, tdActor, tdNote);
    els.historyBody.appendChild(tr);
  });
}

function renderAll() {
  const isAdmin = AppCommon.hasAdminKey();
  els.title.textContent = flagData.key;
  els.desc.textContent = flagData.description || "No description provided.";

  if (flagData.archived) {
    els.statusBadge.textContent = "Archived";
    els.statusBadge.className = "badge bg-secondary";
  } else if (!flagData.enabled) {
    els.statusBadge.textContent = "Off";
    els.statusBadge.className = "badge bg-danger";
  } else if (flagData.rollout_pct === 100) {
    els.statusBadge.textContent = "On 100%";
    els.statusBadge.className = "badge bg-success";
  } else {
    els.statusBadge.textContent = `Partial ${flagData.rollout_pct}%`;
    els.statusBadge.className = "badge bg-primary";
  }

  els.metaLine.textContent = `rev ${flagData.rev} · updated ${AppCommon.relativeTime(flagData.updated_at)}`;
  els.recentWarn.hidden = !flagData.evaluated_recently || flagData.archived;
  els.archiveBtn.hidden = !isAdmin || flagData.archived;

  els.previewSlider.value = String(flagData.rollout_pct);
  els.previewEnabledCheck.checked = Boolean(flagData.enabled);

  renderPreview();
  renderOverrides();
  renderHistory();
}

async function loadDetail() {
  if (!flagKey) {
    els.spinner.hidden = true;
    els.errorBox.hidden = false;
    els.errorBox.textContent = "Missing flag key in URL (expected ?key=...).";
    return;
  }

  els.spinner.hidden = false;
  els.errorBox.hidden = true;
  try {
    flagData = await AppCommon.apiFetch(`/api/flags/${encodeURIComponent(flagKey)}`, {
      headers: AppCommon.readHeaders(),
    });
    els.content.hidden = false;
    renderAll();
  } catch (err) {
    els.content.hidden = true;
    els.errorBox.hidden = false;
    els.errorBox.textContent = err.message;
  } finally {
    els.spinner.hidden = true;
  }
}

async function removeOverride(userId) {
  try {
    await AppCommon.apiFetch(
      `/api/flags/${encodeURIComponent(flagKey)}/overrides/${encodeURIComponent(userId)}`,
      {
        method: "DELETE",
        headers: AppCommon.writeHeaders(),
      }
    );
    AppCommon.showToast(`Removed override for ${userId}.`, "secondary");
    await loadDetail();
  } catch (err) {
    AppCommon.showToast(err.message, "danger");
  }
}

els.addOverrideForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const user = els.overrideUserSelect.value;
  const value = els.overrideValueSelect.value === "true";

  try {
    await AppCommon.apiFetch(
      `/api/flags/${encodeURIComponent(flagKey)}/overrides/${encodeURIComponent(user)}`,
      {
        method: "PUT",
        headers: AppCommon.writeHeaders(),
        body: JSON.stringify({ value }),
      }
    );
    AppCommon.showToast(`Override saved for ${user}.`, "success");
    await loadDetail();
  } catch (err) {
    AppCommon.showToast(err.message, "danger");
  }
});

els.archiveBtn.addEventListener("click", async () => {
  const warnText = flagData.evaluated_recently
    ? "Warning: this flag was evaluated in the last 5 minutes. Archive it anyway?"
    : `Archive flag "${flagKey}"? It will evaluate as off and cannot be reused.`;
  if (!window.confirm(warnText)) return;

  try {
    await AppCommon.apiFetch(`/api/flags/${encodeURIComponent(flagKey)}/archive`, {
      method: "POST",
      headers: AppCommon.writeHeaders(),
      body: JSON.stringify({ note: "Archived from Flag Detail" }),
    });
    AppCommon.showToast(`Archived ${flagKey}.`, "secondary");
    await loadDetail();
  } catch (err) {
    AppCommon.showToast(err.message, "danger");
  }
});

els.previewSlider.addEventListener("input", renderPreview);
els.previewEnabledCheck.addEventListener("change", renderPreview);

AppCommon.initAdminKeyModal(() => {
  if (flagData) renderAll();
});

loadDetail();
