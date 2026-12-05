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

  refreshButton.addEventListener("click", loadDashboard);
  loadDashboard();
})();
