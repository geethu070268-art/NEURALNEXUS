(function () {
  "use strict";

  const root = document.getElementById("dashboard-root");
  if (!root) return;

  const today = root.dataset.today;
  const meals = ["breakfast", "lunch", "dinner"];
  const mealNames = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner" };
  const status = document.getElementById("dashboard-status");
  const tableBody = document.getElementById("collections-table");
  const refreshButton = document.getElementById("refresh-dashboard");
  const forecastForm = document.getElementById("forecast-form");
  const forecastDate = document.getElementById("forecast-date");
  const forecastStatus = document.getElementById("forecast-status");
  const forecastTable = document.getElementById("forecast-table");
  const generateForecastButton = document.getElementById("generate-forecast");

  function showError(error) {
    if (error && (error.code === "unauthorized" || error.status === 401)) {
      window.location.assign("/canteen/login");
      return;
    }
    status.textContent = (error && error.message) || "Could not load today's canteen data.";
    status.className = "form-message is-error";
  }

  function showNumber(value) {
    return value === null || value === undefined ? "—" : Number(value).toLocaleString("en-IN");
  }

  function addDays(isoDate, count) {
    const parts = isoDate.split("-").map(Number);
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + count)).toISOString().slice(0, 10);
  }

  function nextPlanMonday(isoDate) {
    const parts = isoDate.split("-").map(Number);
    const weekday = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2])).getUTCDay();
    return addDays(isoDate, weekday === 1 ? 7 : (8 - weekday) % 7);
  }

  function renderForecast(rows) {
    forecastTable.replaceChildren();
    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = "empty-cell";
      td.textContent = "No saved forecast for this date yet. Select Generate forecast to create one.";
      tr.appendChild(td);
      forecastTable.appendChild(tr);
      return;
    }

    rows.forEach(function (row) {
      const tr = document.createElement("tr");
      const confidence = row.low_confidence ? " · low confidence" : "";
      const values = [
        mealNames[row.meal_type] || row.meal_type,
        showNumber(row.planned_yes_count),
        showNumber(row.predicted_count) + confidence,
        showNumber(row.baseline_count),
        showNumber(row.predicted_count)
      ];
      values.forEach(function (value) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      });
      forecastTable.appendChild(tr);
    });
  }

  async function loadForecast() {
    const date = forecastDate.value;
    if (!date) return;
    if (date < forecastDate.min) {
      forecastStatus.textContent = "Forecasts can only be generated for a future date.";
      renderForecast([]);
      return;
    }
    forecastStatus.textContent = "Loading forecast…";
    forecastStatus.className = "muted";
    try {
      const result = await api("GET", "/api/forecast?date=" + encodeURIComponent(date));
      renderForecast(result.forecasts || []);
      const source = (result.forecasts || []).some(function (row) { return row.dataset_kind === "demo"; })
        ? " · demo data" : "";
      forecastStatus.textContent = (result.forecasts || []).length
        ? "Showing saved forecast for " + date + source + "."
        : "No saved forecast for " + date + ". Generate one when the meal plan is ready.";
    } catch (error) {
      showForecastError(error);
    }
  }

  function showForecastError(error) {
    if (error && (error.code === "unauthorized" || error.status === 401)) {
      window.location.assign("/canteen/login");
      return;
    }
    forecastStatus.textContent = (error && error.message) || "Could not load the forecast.";
    forecastStatus.className = "form-message is-error";
  }

  async function generateForecast(event) {
    event.preventDefault();
    if (!forecastDate.value || forecastDate.value < forecastDate.min) {
      showForecastError({ message: "Choose a date after today." });
      return;
    }
    generateForecastButton.disabled = true;
    forecastStatus.textContent = "Generating forecast…";
    forecastStatus.className = "muted";
    try {
      const result = await api("POST", "/api/forecast/generate", { date: forecastDate.value });
      await loadForecast();
      if (!result.generated) {
        forecastStatus.textContent = "No forecast was generated. Check that the selected date is in the future.";
      }
    } catch (error) {
      showForecastError(error);
    } finally {
      generateForecastButton.disabled = false;
    }
  }

  function updateSummary(summary) {
    let totalPrepared = 0;
    let preparedMeals = 0;
    let totalCollected = 0;
    let totalUncollected = 0;

    summary.meals.forEach(function (meal) {
      const card = document.querySelector('.meal-card[data-meal="' + meal.meal_type + '"]');
      if (!card) return;
      const prepared = meal.prepared;
      const collected = Number(meal.collected || 0);
      const uncollected = prepared === null || prepared === undefined
        ? null
        : Math.max(0, Number(prepared) - collected);

      card.querySelector('[data-value="collected"]').textContent = showNumber(collected);
      card.querySelector('[data-value="prepared"]').textContent = showNumber(prepared);
      card.querySelector('[data-value="uncollected"]').textContent = showNumber(uncollected);
      card.querySelector('[data-value="forecast"]').textContent = showNumber(meal.forecast);
      card.querySelector('[data-value="planned"]').textContent = showNumber(meal.planned_yes);

      totalCollected += collected;
      if (prepared !== null && prepared !== undefined) {
        totalPrepared += Number(prepared);
        totalUncollected += uncollected;
        preparedMeals += 1;
      }
    });

    document.getElementById("total-prepared").textContent = showNumber(totalPrepared);
    document.getElementById("total-collected").textContent = showNumber(totalCollected);
    document.getElementById("total-uncollected").textContent =
      preparedMeals ? showNumber(totalUncollected) : "—";
    document.getElementById("prepared-note").textContent =
      preparedMeals + " of 3 meals have preparation records";
  }

  function renderCollections(collections) {
    tableBody.replaceChildren();
    collections.sort(function (a, b) {
      return String(b.collected_at).localeCompare(String(a.collected_at));
    });

    if (!collections.length) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 4;
      cell.className = "empty-cell";
      cell.textContent = "No meal collections have been recorded today.";
      row.appendChild(cell);
      tableBody.appendChild(row);
      return;
    }

    collections.slice(0, 30).forEach(function (item) {
      const row = document.createElement("tr");
      const values = [
        item.collected_at || "—",
        mealNames[item.meal_type] || item.meal_type,
        item.student && item.student.full_name ? item.student.full_name : "—",
        item.student && item.student.usn ? item.student.usn : "—"
      ];
      values.forEach(function (value) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      });
      tableBody.appendChild(row);
    });
  }

  async function loadDashboard() {
    refreshButton.disabled = true;
    status.textContent = "Loading today's summary…";
    status.className = "muted";

    try {
      const summary = await api(
        "GET",
        "/api/canteen/collections/summary?date=" + encodeURIComponent(today)
      );
      updateSummary(summary);

      const responses = await Promise.all(meals.map(function (meal) {
        return api(
          "GET",
          "/api/canteen/collections?date=" + encodeURIComponent(today) +
            "&meal_type=" + encodeURIComponent(meal)
        );
      }));
      const collections = [];
      responses.forEach(function (response) {
        collections.push.apply(collections, response.collections || []);
      });
      renderCollections(collections);

      const time = new Intl.DateTimeFormat("en-IN", {
        hour: "numeric",
        minute: "2-digit",
        timeZone: "Asia/Kolkata"
      }).format(new Date());
      status.textContent = "Updated at " + time + " IST";
      status.className = "muted";
    } catch (error) {
      showError(error);
    } finally {
      refreshButton.disabled = false;
    }
  }

  const todayDate = document.getElementById("today-date");
  const dateValue = new Date(today + "T00:00:00+05:30");
  todayDate.textContent = new Intl.DateTimeFormat("en-IN", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "Asia/Kolkata"
  }).format(dateValue);

  forecastDate.min = addDays(today, 1);
  // Plans are only accepted for a future Monday-starting week, so start at its first day.
  forecastDate.value = nextPlanMonday(today);
  forecastDate.addEventListener("change", loadForecast);
  forecastForm.addEventListener("submit", generateForecast);

  refreshButton.addEventListener("click", loadDashboard);
  loadDashboard();
  loadForecast();
})();
