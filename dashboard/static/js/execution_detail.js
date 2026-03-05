(function () {
  const execId = window.__EXEC_ID__;
  if (!execId) {
    return;
  }

  const logEl = document.getElementById("sse-log");
  const statusEl = document.getElementById("status-badge");
  const stepBody = document.querySelector("#step-table tbody");

  const appendLog = (line) => {
    if (!logEl) return;
    const ts = new Date().toISOString();
    logEl.textContent += `[${ts}] ${line}\n`;
    logEl.scrollTop = logEl.scrollHeight;
  };

  const addStep = (step) => {
    if (!stepBody) return;
    const emptyRow = stepBody.querySelector("tr td[colspan='4']");
    if (emptyRow) {
      emptyRow.parentElement.remove();
    }

    const row = document.createElement("tr");
    const index = stepBody.querySelectorAll("tr").length + 1;

    const indexCell = document.createElement("td");
    indexCell.textContent = String(index);

    const techniqueCell = document.createElement("td");
    techniqueCell.textContent = step.technique || "-";

    const statusCell = document.createElement("td");
    const statusBadge = document.createElement("span");
    statusBadge.className = `badge ${step.status || ""}`;
    statusBadge.textContent = step.status || "-";
    statusCell.appendChild(statusBadge);

    const commandCell = document.createElement("td");
    const commandCode = document.createElement("code");
    commandCode.className = "mono";
    commandCode.textContent = step.command || "";
    commandCell.appendChild(commandCode);

    row.appendChild(indexCell);
    row.appendChild(techniqueCell);
    row.appendChild(statusCell);
    row.appendChild(commandCell);
    stepBody.appendChild(row);
  };

  appendLog("SSE stream connected");
  const es = new EventSource(`/events/${encodeURIComponent(execId)}`);

  es.addEventListener("status", (evt) => {
    const next = (evt.data || "").trim();
    appendLog(`status: ${next}`);
    if (statusEl && next) {
      statusEl.className = `badge ${next}`;
      statusEl.textContent = next;
    }
  });

  es.addEventListener("step", (evt) => {
    try {
      const step = JSON.parse(evt.data);
      addStep(step);
      appendLog(`step: ${step.technique} -> ${step.status}`);
    } catch (err) {
      appendLog(`step parse error: ${String(err)}`);
    }
  });

  es.addEventListener("done", (evt) => {
    appendLog(`done: ${evt.data}`);
    es.close();
  });

  es.addEventListener("timeout", (evt) => {
    appendLog(`timeout: ${evt.data || "stream timeout"}`);
    es.close();
  });

  es.addEventListener("error", () => {
    appendLog("stream error");
  });
})();
