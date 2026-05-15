(() => {
  const officerEl = document.getElementById("officer");
  const serialEl = document.getElementById("serial");
  const btnSearch = document.getElementById("btn-search");
  const btnSubmit = document.getElementById("btn-submit");
  const btnCorrections = document.getElementById("btn-corrections");
  const btnSaveCorrections = document.getElementById("btn-save-corrections");
  const searchError = document.getElementById("search-error");
  const detailsPlaceholder = document.getElementById("details-placeholder");
  const detailsIssued = document.getElementById("details-issued");
  const detailsGridWrap = document.getElementById("details-grid-wrap");
  const detailsGrid = document.getElementById("details-grid");
  const successMsg = document.getElementById("success-msg");
  const datasetLabel = document.getElementById("dataset-label");
  const datasetMeta = document.getElementById("dataset-meta");
  const btnPickFile = document.getElementById("btn-pick-file");
  const fileInput = document.getElementById("file-input");
  const btnUpload = document.getElementById("btn-upload");
  const btnReloadDefault = document.getElementById("btn-reload-default");
  const btnHistory = document.getElementById("btn-history");
  const historyPanel = document.getElementById("history-panel");
  const historyList = document.getElementById("history-list");

  /** @type {string[]} */
  let columns = [];
  /** @type {Record<string, string>|null} */
  let currentRecord = null;
  let editing = false;
  /** @type {File|null} */
  let pendingFile = null;

  function showSearchError(text) {
    if (!text) {
      searchError.hidden = true;
      searchError.textContent = "";
      return;
    }
    searchError.hidden = false;
    searchError.textContent = text;
  }

  function hideSuccess() {
    successMsg.hidden = true;
    successMsg.textContent = "";
  }

  function setDetailsVisible(mode) {
    detailsPlaceholder.hidden = mode !== "placeholder";
    detailsIssued.hidden = mode !== "issued";
    detailsGridWrap.hidden = mode !== "grid";
  }

  function renderDatasetBanner(info) {
    datasetLabel.textContent = info.dataset_name || "(unnamed)";
    const serial = info.serial_column ? `Serial column: ${info.serial_column}` : "Serial column: (none)";
    datasetMeta.textContent = `${info.row_count ?? 0} rows · ${serial}`;
  }

  async function refreshBootstrap() {
    const res = await fetch("/api/bootstrap");
    const data = await res.json();
    if (!data.ok && data.detail) {
      datasetLabel.textContent = "Error";
      datasetMeta.textContent = data.detail;
      return;
    }
    columns = data.columns || [];
    renderDatasetBanner(data);
  }

  function humanizeKey(key) {
    return key.replace(/_/g, " ");
  }

  function renderGridFromRecord(record) {
    detailsGrid.innerHTML = "";
    const cols = columns.length ? columns : Object.keys(record);
    for (const key of cols) {
      const k = document.createElement("div");
      k.className = "detail-key";
      k.textContent = humanizeKey(key);

      const v = document.createElement("div");
      v.className = "detail-val";
      v.dataset.field = key;

      if (editing) {
        const input = document.createElement("input");
        input.type = "text";
        input.value = record[key] ?? "";
        v.appendChild(input);
      } else {
        v.textContent = record[key] ?? "";
      }

      detailsGrid.appendChild(k);
      detailsGrid.appendChild(v);
    }
  }

  function readRecordFromGrid() {
    if (!currentRecord) return null;
    const next = { ...currentRecord };
    detailsGrid.querySelectorAll(".detail-val").forEach((cell) => {
      const key = cell.dataset.field;
      const input = cell.querySelector("input");
      if (key && input) {
        next[key] = input.value;
      }
    });
    return next;
  }

  function setEditing(next) {
    editing = next;
    btnCorrections.disabled = !currentRecord || editing;
    btnSaveCorrections.hidden = !editing;
    btnSaveCorrections.disabled = !editing;
    btnSubmit.disabled = !currentRecord || editing;
    if (currentRecord) {
      renderGridFromRecord(currentRecord);
    }
  }

  async function doSearch() {
    hideSuccess();
    showSearchError("");
    const officer = officerEl.value.trim();
    const serial = serialEl.value.trim();
    if (!officer) {
      showSearchError("Enter the officer name before searching.");
      return;
    }
    if (!serial) {
      showSearchError("Enter a student serial or ID.");
      return;
    }

    btnSearch.disabled = true;
    try {
      const res = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ officer, serial }),
      });
      const data = await res.json();
      if (!res.ok) {
        showSearchError(data.detail || "Search failed.");
        return;
      }

      if (data.status === "not_found") {
        currentRecord = null;
        editing = false;
        setDetailsVisible("placeholder");
        detailsPlaceholder.textContent = "No matching student for that serial in the current dataset.";
        btnSubmit.disabled = true;
        btnCorrections.disabled = true;
        btnSaveCorrections.hidden = true;
        return;
      }

      if (data.status === "already_issued") {
        currentRecord = null;
        editing = false;
        detailsGrid.innerHTML = "";
        setDetailsVisible("issued");
        detailsIssued.className = "msg-issued";
        const ts = formatTs(data.issued_at);
        detailsIssued.textContent = `This student is already issued. Issuing officer: ${data.issued_by}. Time: ${ts}.`;
        btnSubmit.disabled = true;
        btnCorrections.disabled = true;
        btnSaveCorrections.hidden = true;
        return;
      }

      if (data.status === "ok") {
        columns = data.columns || columns;
        currentRecord = data.record || {};
        editing = false;
        setDetailsVisible("grid");
        detailsPlaceholder.textContent = "";
        renderGridFromRecord(currentRecord);
        btnSubmit.disabled = false;
        btnCorrections.disabled = false;
        btnSaveCorrections.hidden = true;
        btnSaveCorrections.disabled = true;
      }
    } catch (e) {
      showSearchError("Network error while searching.");
    } finally {
      btnSearch.disabled = false;
    }
  }

  function formatTs(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString();
  }

  async function doSubmit() {
    if (!currentRecord || editing) return;
    const officer = officerEl.value.trim();
    const serial = serialEl.value.trim();
    if (!officer || !serial) return;

    btnSubmit.disabled = true;
    try {
      const res = await fetch("/api/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ officer, serial, record: currentRecord }),
      });
      const data = await res.json();
      if (!res.ok) {
        showSearchError(data.detail || "Submit failed.");
        return;
      }

      const ts = formatTs(data.issued_at);
      successMsg.innerHTML = `✓ Submitted successfully — issued by <strong>${escapeHtml(
        data.issued_by || officer
      )}</strong> at <strong>${escapeHtml(ts)}</strong>`;
      successMsg.hidden = false;

      currentRecord = null;
      editing = false;
      serialEl.value = "";
      setDetailsVisible("placeholder");
      detailsPlaceholder.textContent = "Search a student to load details from the active dataset.";
      btnCorrections.disabled = true;
      btnSaveCorrections.hidden = true;
    } catch (e) {
      showSearchError("Network error while submitting.");
    } finally {
      btnSubmit.disabled = !currentRecord || editing;
    }
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function enterCorrections() {
    if (!currentRecord) return;
    setEditing(true);
  }

  function saveCorrections() {
    const next = readRecordFromGrid();
    if (next) {
      currentRecord = next;
    }
    setEditing(false);
  }

  btnPickFile.addEventListener("click", () => fileInput.click());

  fileInput.addEventListener("change", () => {
    const f = fileInput.files && fileInput.files[0];
    pendingFile = f || null;
    btnUpload.disabled = !pendingFile;
    if (pendingFile) {
      datasetMeta.textContent = `Selected file: ${pendingFile.name} (click “Update and read dataset” to load)`;
    }
  });

  btnUpload.addEventListener("click", async () => {
    if (!pendingFile) return;
    const fd = new FormData();
    fd.append("file", pendingFile);
    btnUpload.disabled = true;
    try {
      const res = await fetch("/api/dataset/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) {
        showSearchError(data.detail || "Could not load dataset.");
        btnUpload.disabled = false;
        return;
      }
      columns = data.columns || [];
      renderDatasetBanner(data);
      pendingFile = null;
      fileInput.value = "";
      btnUpload.disabled = true;
      hideSuccess();
      currentRecord = null;
      editing = false;
      setDetailsVisible("placeholder");
      detailsPlaceholder.textContent = "Dataset updated. Search a student to load details.";
    } catch (e) {
      showSearchError("Network error while uploading dataset.");
      btnUpload.disabled = false;
    }
  });

  btnReloadDefault.addEventListener("click", async () => {
    btnReloadDefault.disabled = true;
    try {
      const res = await fetch("/api/dataset/reload-default", { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showSearchError(data.detail || "Could not reload default dataset.");
        return;
      }
      columns = data.columns || [];
      renderDatasetBanner(data);
      hideSuccess();
      currentRecord = null;
      editing = false;
      setDetailsVisible("placeholder");
      detailsPlaceholder.textContent = "Default dataset reloaded. Search a student to load details.";
    } catch (e) {
      showSearchError("Network error while reloading dataset.");
    } finally {
      btnReloadDefault.disabled = false;
    }
  });

  async function toggleHistory() {
    const open = !historyPanel.hidden;
    if (open) {
      historyPanel.hidden = true;
      return;
    }
    historyPanel.hidden = false;
    historyList.textContent = "Loading…";
    try {
      const res = await fetch("/api/history");
      const data = await res.json();
      historyList.innerHTML = "";
      if (!data.items || !data.items.length) {
        historyList.textContent = "No history yet.";
        return;
      }
      for (const row of data.items) {
        const div = document.createElement("div");
        div.className = "history-item";
        if (row.event === "search") {
    div.classList.add("history-item--searched");
} else if (row.event === "submit") {
    div.classList.add("history-item--issued");
}
        if (row.event === "search") {
          div.classList.add("history-item--searched");
        } else if (row.event === "submit") {
          div.classList.add("history-item--issued");
        }
        const ts = formatTs(row.ts);
        div.innerHTML = `<strong>${escapeHtml(row.event)}</strong> · ${escapeHtml(ts)}<br/>
          <span>${escapeHtml(row.dataset_name)}</span> · officer ${escapeHtml(row.officer)}${
          row.serial ? ` · serial ${escapeHtml(row.serial)}` : ""
        }`;
        historyList.appendChild(div);
      }
    } catch (e) {
      historyList.textContent = "Could not load history.";
    }
  }

  btnHistory.addEventListener("click", toggleHistory);

  btnSearch.addEventListener("click", doSearch);
  serialEl.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") doSearch();
  });

  btnSubmit.addEventListener("click", doSubmit);
  btnCorrections.addEventListener("click", enterCorrections);
  btnSaveCorrections.addEventListener("click", saveCorrections);

  officerEl.addEventListener("input", hideSuccess);

  setDetailsVisible("placeholder");
  refreshBootstrap().catch(() => {
    datasetLabel.textContent = "Offline?";
    datasetMeta.textContent = "Could not reach /api/bootstrap.";
  });
})();
