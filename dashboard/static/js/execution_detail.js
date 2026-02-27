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
    row.innerHTML = `
      <td>${index}</td>
      <td>${step.technique || "-"}</td>
      <td><span class="badge ${step.status || ""}">${step.status || "-"}</span></td>
      <td><code class="mono">${step.command || ""}</code></td>
    `;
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
