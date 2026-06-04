(function () {
  "use strict";

  const tbody = document.querySelector("#irradiance-table tbody");
  const addButton = document.querySelector("#add-reading");
  const form = document.querySelector("#intake-form");
  const status = document.querySelector("#status");
  const authCard = document.querySelector("#auth-card");

  // On load, ask the server whether an auth code is required for the
  // current session. The "Office code" card is hidden by default and
  // only shown when the server reports `required: true`.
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
      // POST itself will 401 if a code was actually required, and the
      // submit handler surfaces that.
    });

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

  addButton.addEventListener("click", function () {
    addReadingRow(nextSuggestedTime(), 0);
  });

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

    fetch("/api/intake-submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (response) {
        if (!response.ok) {
          return response.json().then(function (body) {
            throw new Error(body && body.detail ? body.detail : "submit failed");
          });
        }
        return response.json();
      })
      .then(function () {
        status.textContent = "Submitted to office.";
        status.className = "status ok";
      })
      .catch(function (err) {
        status.textContent = "Error: " + (err && err.message ? err.message : err);
        status.className = "status err";
      });
  });
})();
