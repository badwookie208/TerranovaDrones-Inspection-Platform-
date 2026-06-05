(function () {
  "use strict";

  const QUEUE_KEY = "tnv_field_tablet_queue";

  const tbody = document.querySelector("#irradiance-table tbody");
  const addButton = document.querySelector("#add-reading");
  const form = document.querySelector("#intake-form");
  const status = document.querySelector("#status");
  const authCard = document.querySelector("#auth-card");
  const queueBadge = document.querySelector("#queue-badge");
  const queueCount = document.querySelector("#queue-count");
  const retryButton = document.querySelector("#queue-retry");

  // ---------------------------------------------------------------------
  // Offline submission queue
  // ---------------------------------------------------------------------
  //
  // localStorage-backed queue so the pilot can fill the form out of
  // Wi-Fi range and submit when they're back in cell signal / office
  // LAN. Each entry is one POST payload + the timestamp it was
  // queued + the most recent error message. The page calls
  // `retryQueue()` once on load and again after every successful
  // online submit; the operator can also force a retry via the
  // "Retry now" button.

  function loadQueue() {
    try {
      const raw = localStorage.getItem(QUEUE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
      return [];
    }
  }

  function saveQueue(queue) {
    try {
      localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
    } catch (err) {
      // localStorage full / disabled — surface in status if possible.
      if (status) {
        status.textContent =
          "Couldn't save to local queue: " + (err && err.message ? err.message : err);
        status.className = "status err";
      }
    }
  }

  function genQueueId() {
    return "q-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
  }

  function enqueue(payload, errorMessage) {
    const queue = loadQueue();
    queue.push({
      id: genQueueId(),
      payload: payload,
      queuedAt: new Date().toISOString(),
      lastError: errorMessage || "",
    });
    saveQueue(queue);
    renderQueueBadge();
  }

  function removeFromQueue(id) {
    const queue = loadQueue().filter(function (entry) {
      return entry.id !== id;
    });
    saveQueue(queue);
    renderQueueBadge();
  }

  function renderQueueBadge() {
    if (!queueBadge || !queueCount) return;
    const queue = loadQueue();
    if (queue.length === 0) {
      queueBadge.hidden = true;
      return;
    }
    queueBadge.hidden = false;
    queueCount.textContent = String(queue.length);
  }

  function postPayload(payload) {
    return fetch("/api/intake-submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(function (response) {
      if (!response.ok) {
        return response.json().then(function (body) {
          throw new Error(body && body.detail ? body.detail : "submit failed");
        });
      }
      return response.json();
    });
  }

  function retryQueue() {
    const queue = loadQueue();
    if (queue.length === 0) return Promise.resolve({ sent: 0, remaining: 0 });
    // Walk the queue sequentially. A 401 (wrong auth code) on one
    // entry doesn't prove every entry is bad — but we still don't
    // want to hammer the server in a tight loop, so on any failure
    // we stop and leave the rest for the next retry.
    let sent = 0;
    let chain = Promise.resolve();
    queue.forEach(function (entry) {
      chain = chain.then(function () {
        return postPayload(entry.payload)
          .then(function () {
            removeFromQueue(entry.id);
            sent += 1;
          })
          .catch(function (err) {
            // Stop on the first failure; keep remaining entries.
            entry.lastError = err && err.message ? err.message : String(err);
            saveQueue(loadQueue().map(function (e) {
              return e.id === entry.id ? entry : e;
            }));
            return Promise.reject(err);
          });
      });
    });
    return chain
      .then(function () {
        return { sent: sent, remaining: 0 };
      })
      .catch(function () {
        return { sent: sent, remaining: loadQueue().length };
      });
  }

  // ---------------------------------------------------------------------
  // Auth-code visibility probe (existing PR #68 behaviour)
  // ---------------------------------------------------------------------

  fetch("/api/auth-config")
    .then(function (response) {
      if (!response.ok) return null;
      return response.json();
    })
    .then(function (config) {
      if (config && config.required && authCard) {
        authCard.hidden = false;
        const codeInput = authCard.querySelector("input[name='auth_code']");
        if (codeInput) {
          codeInput.required = true;
        }
      }
    })
    .catch(function () {
      // Network error reading the probe — leave the card hidden. The
      // POST itself will 401 if a code was actually required.
    });

  // ---------------------------------------------------------------------
  // Form behaviour (irradiance rows + payload assembly)
  // ---------------------------------------------------------------------

  function nextSuggestedTime() {
    const rows = tbody.querySelectorAll("tr");
    if (rows.length === 0) return "09:30";
    const last = rows[rows.length - 1].querySelector("input[name='time']");
    if (!last) return "09:30";
    const parts = last.value.split(":");
    if (parts.length !== 2) return "09:30";
    const minutes = (parseInt(parts[0], 10) || 0) * 60 + (parseInt(parts[1], 10) || 0) + 30;
    const hh = String(Math.floor(minutes / 60) % 24).padStart(2, "0");
    const mm = String(minutes % 60).padStart(2, "0");
    return `${hh}:${mm}`;
  }

  function addReadingRow(time, value) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input name="time" type="text" value="${time}" placeholder="HH:MM" pattern="[0-9]{1,2}:[0-9]{2}" required /></td>
      <td><input name="w_per_m2" type="number" value="${value || 0}" min="0" required /></td>
      <td><button type="button" class="icon" aria-label="Remove">×</button></td>
    `;
    tr.querySelector("button.icon").addEventListener("click", function () {
      tr.remove();
    });
    tbody.appendChild(tr);
  }

  if (addButton) {
    addButton.addEventListener("click", function () {
      addReadingRow(nextSuggestedTime(), 0);
    });
  }

  function gatherReadings() {
    const out = [];
    tbody.querySelectorAll("tr").forEach(function (tr) {
      const time = tr.querySelector("input[name='time']").value.trim();
      const value = parseInt(tr.querySelector("input[name='w_per_m2']").value, 10);
      if (!time || Number.isNaN(value)) return;
      out.push({ time: time, w_per_m2: value });
    });
    return out;
  }

  function gatherPayload() {
    const data = new FormData(form);
    // Emissivity has an HTML default of 0.88 (PR α's IEC PV-glass value),
    // so we don't `|| 0` it the way the other numerics fall back — that
    // would silently drop the default to 0 if the input were ever
    // missing in a future form revision. Use `|| 0.88` for symmetry
    // with the form default; the server's Pydantic model has the same
    // default if the field is omitted from the JSON entirely.
    return {
      short_id: (data.get("short_id") || "").toString().trim(),
      auth_code: (data.get("auth_code") || "").toString().trim(),
      pilot: (data.get("pilot") || "").toString().trim(),
      pilot_credential: (data.get("pilot_credential") || "").toString().trim(),
      aircraft: (data.get("aircraft") || "").toString().trim(),
      flight_date: (data.get("flight_date") || "").toString().trim(),
      irradiance_readings: gatherReadings(),
      ambient_c_takeoff: parseFloat(data.get("ambient_c_takeoff")) || 0,
      ambient_c_landing: parseFloat(data.get("ambient_c_landing")) || 0,
      wind_avg_m_per_s: parseFloat(data.get("wind_avg_m_per_s")) || 0,
      wind_gust_m_per_s: parseFloat(data.get("wind_gust_m_per_s")) || 0,
      reflected_temp_c: parseFloat(data.get("reflected_temp_c")) || 0,
      notes: (data.get("notes") || "").toString().trim(),
      emissivity: parseFloat(data.get("emissivity")) || 0.88,
      rh_percent: parseFloat(data.get("rh_percent")) || 0,
      pressure_hpa: parseFloat(data.get("pressure_hpa")) || 0,
      distance_to_target_m: parseFloat(data.get("distance_to_target_m")) || 0,
      sensor_calibration_id: (data.get("sensor_calibration_id") || "").toString().trim(),
      calibration_date_utc: (data.get("calibration_date_utc") || "").toString().trim(),
      nuc_last_done_utc: (data.get("nuc_last_done_utc") || "").toString().trim(),
    };
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    status.textContent = "Submitting…";
    status.className = "status";

    const payload = gatherPayload();
    if (!payload.short_id) {
      status.textContent = "Site short id is required.";
      status.className = "status err";
      return;
    }

    postPayload(payload)
      .then(function () {
        status.textContent = "Submitted to office.";
        status.className = "status ok";
        // Take advantage of the just-proven connectivity to flush
        // anything that was queued from a prior offline session.
        return retryQueue();
      })
      .then(function (result) {
        if (result && result.sent > 0) {
          status.textContent =
            "Submitted to office. (Also synced " + result.sent + " queued submission(s).)";
        }
      })
      .catch(function (err) {
        const message = err && err.message ? err.message : String(err);
        enqueue(payload, message);
        status.textContent =
          "No connection — saved locally. Will retry when reachable. (" + message + ")";
        status.className = "status warn";
      });
  });

  if (retryButton) {
    retryButton.addEventListener("click", function () {
      status.textContent = "Retrying queued submissions…";
      status.className = "status";
      retryQueue().then(function (result) {
        if (result.sent === 0 && result.remaining > 0) {
          status.textContent = "Still no connection (" + result.remaining + " queued).";
          status.className = "status warn";
        } else if (result.sent > 0 && result.remaining === 0) {
          status.textContent = "Sent " + result.sent + " queued submission(s).";
          status.className = "status ok";
        } else if (result.sent > 0) {
          status.textContent =
            "Sent " + result.sent + " queued. " + result.remaining + " still waiting.";
          status.className = "status warn";
        }
      });
    });
  }

  // Initial queue retry on page load — the pilot may have arrived
  // back at the office and just reopened the form.
  renderQueueBadge();
  retryQueue();
})();
