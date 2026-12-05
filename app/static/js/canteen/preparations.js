(function () {
  "use strict";

  const root = document.getElementById("preparations-root");
  if (!root) return;

  const dateField = document.getElementById("prep-date");
  const mealField = document.getElementById("prep-meal");
  const preparedField = document.getElementById("servings-prepared");
  const leftoverField = document.getElementById("servings-leftover");
  const notesField = document.getElementById("menu-notes");
  const form = document.getElementById("preparation-form");
  const saveButton = document.getElementById("save-preparation");
  const message = document.getElementById("preparation-message");
  const tableBody = document.getElementById("preparations-table");
  const mealNames = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner" };
  let records = [];

  function setMessage(text, kind) {
    message.textContent = text || "";
    message.className = "form-message" + (kind ? " is-" + kind : "");
  }

  function handleAuthError(error) {
    if (error && (error.code === "unauthorized" || error.status === 401)) {
      window.location.assign("/canteen/login");
      return true;
    }
    return false;
  }

  function selectedRecord() {
    return records.find(function (record) {
      return record.meal_date === dateField.value && record.meal_type === mealField.value;
    }) || null;
  }

  function fillForm() {
    const record = selectedRecord();
    preparedField.value = record ? String(record.servings_prepared) : "";
    leftoverField.value = record && record.servings_leftover !== null
      ? String(record.servings_leftover)
      : "";
    notesField.value = record && record.menu_notes ? record.menu_notes : "";
  }

  function renderRows() {
    tableBody.replaceChildren();
    const selected = records.slice().sort(function (a, b) {
      return ["breakfast", "lunch", "dinner"].indexOf(a.meal_type) -
        ["breakfast", "lunch", "dinner"].indexOf(b.meal_type);
    });
    if (!selected.length) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 5;
      cell.className = "empty-cell";
      cell.textContent = "No preparation records for this date yet.";
      row.appendChild(cell);
      tableBody.appendChild(row);
      return;
    }
    selected.forEach(function (record) {
      const row = document.createElement("tr");
      [
        mealNames[record.meal_type] || record.meal_type,
        record.servings_prepared,
        record.servings_leftover === null ? "—" : record.servings_leftover,
        record.menu_notes || "—",
        record.updated_at || "—"
      ].forEach(function (value) {
        const cell = document.createElement("td");
        cell.textContent = String(value);
        row.appendChild(cell);
      });
      tableBody.appendChild(row);
    });
  }

  async function loadRecords() {
    if (!dateField.value) return;
    try {
      const query = "/api/canteen/preparations?from=" + encodeURIComponent(dateField.value) +
        "&to=" + encodeURIComponent(dateField.value);
      const response = await api("GET", query);
      records = response.preparations || [];
      renderRows();
      fillForm();
    } catch (error) {
      if (handleAuthError(error)) return;
      setMessage(error.message || "Could not load preparation records.", "error");
      tableBody.replaceChildren();
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 5;
      cell.className = "empty-cell";
      cell.textContent = error.message || "Could not load preparation records.";
      row.appendChild(cell);
      tableBody.appendChild(row);
    }
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const prepared = preparedField.value.trim();
    const leftover = leftoverField.value.trim();
    if (!dateField.value) {
      setMessage("Choose the meal date.", "error");
      return;
    }
    if (prepared === "" || !Number.isInteger(Number(prepared)) || Number(prepared) < 0) {
      setMessage("Servings prepared must be a whole number of 0 or more.", "error");
      preparedField.focus();
      return;
    }
    if (leftover !== "" && (!Number.isInteger(Number(leftover)) || Number(leftover) < 0)) {
      setMessage("Servings left over must be a whole number of 0 or more.", "error");
      leftoverField.focus();
      return;
    }

    const body = {
      servings_prepared: Number(prepared),
      servings_leftover: leftover === "" ? null : Number(leftover),
      menu_notes: notesField.value.trim() || null
    };
    const path = "/api/canteen/preparations/" + encodeURIComponent(dateField.value) +
      "/" + encodeURIComponent(mealField.value);
    saveButton.disabled = true;
    setMessage("Saving preparation…");
    try {
      await api("PUT", path, body);
      await loadRecords();
      setMessage("Preparation saved.", "success");
    } catch (error) {
      if (!handleAuthError(error)) {
        setMessage(error.message || "Could not save this preparation.", "error");
      }
    } finally {
      saveButton.disabled = false;
    }
  });

  dateField.addEventListener("change", function () {
    setMessage("");
    loadRecords();
  });
  mealField.addEventListener("change", fillForm);
  dateField.value = root.dataset.today;
  loadRecords();
})();
