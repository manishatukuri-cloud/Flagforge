const els = {
  filterSelect: document.getElementById("flagFilterSelect"),
  refreshBtn: document.getElementById("refreshChangesBtn"),
  autoRefreshCheck: document.getElementById("autoRefreshCheck"),
  headBadge: document.getElementById("changesHeadBadge"),
  spinner: document.getElementById("changesSpinner"),
  emptyState: document.getElementById("changesEmpty"),
  tableWrap: document.getElementById("changesTableWrap"),
  tableBody: document.getElementById("changesTableBody"),
};

let refreshTimer = null;

async function populateFlagFilter() {
  try {
    const data = await AppCommon.apiFetch("/api/flags?include_archived=true", {
      headers: AppCommon.readHeaders(),
    });
    const currentVal = els.filterSelect.value;
    els.filterSelect.innerHTML = "";

    const allOpt = document.createElement("option");
    allOpt.value = "";
    allOpt.textContent = "All flags";
    els.filterSelect.appendChild(allOpt);

    (data.flags || []).forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.key;
      opt.textContent = f.archived ? `${f.key} (archived)` : f.key;
      els.filterSelect.appendChild(opt);
    });

    if (currentVal) els.filterSelect.value = currentVal;
  } catch (_err) {
    // ignore filter load failure; main fetch handles error toast
  }
}

async function loadChanges(showSpinner = false) {
  if (showSpinner) els.spinner.hidden = false;
  try {
    const selectedFlag = els.filterSelect.value;
    let url = "/api/changes?since=0&limit=500";
    if (selectedFlag) {
      url += `&flag_key=${encodeURIComponent(selectedFlag)}`;
    }
    const data = await AppCommon.apiFetch(url, {
      headers: AppCommon.readHeaders(),
    });

    els.headBadge.textContent = `v${data.head}`;
    const events = (data.events || []).slice().reverse(); // newest first

    els.tableBody.innerHTML = "";
    if (events.length === 0) {
      els.tableWrap.hidden = true;
      els.emptyState.hidden = false;
      return;
    }

    els.emptyState.hidden = true;
    els.tableWrap.hidden = false;

    events.forEach((ev) => {
      const tr = document.createElement("tr");

      const tdVer = document.createElement("td");
      tdVer.className = "mono fw-medium";
      tdVer.textContent = `v${ev.version}`;

      const tdTs = document.createElement("td");
      tdTs.className = "mono small text-muted";
      tdTs.textContent = ev.ts;

      const tdFlag = document.createElement("td");
      const link = document.createElement("a");
      link.href = `/flag.html?key=${encodeURIComponent(ev.flag_key)}`;
      link.className = "flag-key text-decoration-none";
      link.textContent = ev.flag_key;
      tdFlag.appendChild(link);

      const tdField = document.createElement("td");
      tdField.textContent = ev.field;

      const tdVal = document.createElement("td");
      tdVal.className = "mono small";
      tdVal.textContent = ev.old_value === null ? ev.new_value : `${ev.old_value} -> ${ev.new_value}`;

      const tdActor = document.createElement("td");
      tdActor.textContent = ev.actor;

      const tdNote = document.createElement("td");
      tdNote.textContent = ev.note || "-";

      tr.append(tdVer, tdTs, tdFlag, tdField, tdVal, tdActor, tdNote);
      els.tableBody.appendChild(tr);
    });
  } catch (err) {
    AppCommon.showToast(err.message || "Could not load change log.", "danger");
  } finally {
    els.spinner.hidden = true;
  }
}

function scheduleRefresh() {
  if (refreshTimer) clearInterval(refreshTimer);
  if (els.autoRefreshCheck.checked) {
    refreshTimer = setInterval(() => loadChanges(false), 2000);
  }
}

els.filterSelect.addEventListener("change", () => loadChanges(true));
els.refreshBtn.addEventListener("click", () => loadChanges(true));
els.autoRefreshCheck.addEventListener("change", scheduleRefresh);

AppCommon.initAdminKeyModal(() => loadChanges(false));

populateFlagFilter().then(() => {
  loadChanges(true);
  scheduleRefresh();
});
