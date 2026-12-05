(function () {
  "use strict";

  const MEAL_KEYS = ["breakfast", "lunch", "dinner"];

  // Made-up initial demo values for Milestone 1.
  const DEMO_INITIAL_COUNTS = {
    breakfast: { prepared: 120, collected: 104 },
    lunch: { prepared: 240, collected: 195 },
    dinner: { prepared: 180, collected: 142 },
  };

  function cloneCounts(counts) {
    return {
      breakfast: { ...counts.breakfast },
      lunch: { ...counts.lunch },
      dinner: { ...counts.dinner },
    };
  }

  const savedCounts = cloneCounts(DEMO_INITIAL_COUNTS);
  const draftCounts = cloneCounts(DEMO_INITIAL_COUNTS);
  let lastSavedTime = null;

  function formatTodayDate(date) {
    return new Intl.DateTimeFormat(undefined, {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
    }).format(date);
  }

  function formatTime(date) {
    return new Intl.DateTimeFormat(undefined, {
      hour: "numeric",
      minute: "2-digit",
      second: "2-digit",
    }).format(date);
  }

  function parseQuantity(rawValue) {
    if (rawValue === "" || rawValue === null || rawValue === undefined) {
      return { valid: false, value: 0, message: "Enter a whole number (0 or more)." };
    }
    const parsed = Number(rawValue);
    if (!Number.isInteger(parsed) || parsed < 0) {
      return { valid: false, value: 0, message: "Quantities must be whole numbers (0 or more)." };
    }
    return { valid: true, value: parsed, message: "" };
  }

  function validateMeal(meal) {
    const preparedInput = document.getElementById(`${meal}-prepared`);
    const collectedInput = document.getElementById(`${meal}-collected`);

    const preparedCheck = parseQuantity(preparedInput.value.trim());
    const collectedCheck = parseQuantity(collectedInput.value.trim());

    if (!preparedCheck.valid) {
      return {
        valid: false,
        preparedValid: false,
        collectedValid: collectedCheck.valid,
        message: preparedCheck.message,
      };
    }

    if (!collectedCheck.valid) {
      return {
        valid: false,
        preparedValid: true,
        collectedValid: false,
        message: collectedCheck.message,
      };
    }

    if (collectedCheck.value > preparedCheck.value) {
      return {
        valid: false,
        preparedValid: true,
        collectedValid: false,
        message: "Collected cannot exceed prepared.",
      };
    }

    return {
      valid: true,
      preparedValid: true,
      collectedValid: true,
      prepared: preparedCheck.value,
      collected: collectedCheck.value,
      message: "",
    };
  }

  function calculateUncollected(prepared, collected) {
    return Math.max(0, prepared - collected);
  }

  function hasUnsavedChanges() {
    return MEAL_KEYS.some(
      (meal) =>
        draftCounts[meal].prepared !== savedCounts[meal].prepared ||
        draftCounts[meal].collected !== savedCounts[meal].collected
    );
  }

  function renderSummary() {
    let totalPrepared = 0;
    let totalCollected = 0;

    for (const meal of MEAL_KEYS) {
      totalPrepared += savedCounts[meal].prepared;
      totalCollected += savedCounts[meal].collected;
    }

    const totalUncollected = calculateUncollected(totalPrepared, totalCollected);

    document.getElementById("total-prepared").textContent = String(totalPrepared);
    document.getElementById("total-collected").textContent = String(totalCollected);
    document.getElementById("total-uncollected").textContent = String(totalUncollected);

    const lastSavedEl = document.getElementById("last-saved");
    lastSavedEl.textContent = lastSavedTime
      ? `Last saved at ${formatTime(lastSavedTime)}`
      : "Showing initial demo counts";
  }

  function renderMeal(meal) {
    const validation = validateMeal(meal);
    const preparedInput = document.getElementById(`${meal}-prepared`);
    const collectedInput = document.getElementById(`${meal}-collected`);
    const errorEl = document.getElementById(`error-${meal}`);
    const draftUncollectedEl = document.getElementById(`draft-uncollected-${meal}`);
    const savedBadgeEl = document.getElementById(`saved-badge-${meal}`);
    const savedSummaryEl = document.getElementById(`saved-summary-${meal}`);
    const progressEl = document.getElementById(`progress-${meal}`);
    const saveMealBtn = document.querySelector(`.save-meal-btn[data-meal="${meal}"]`);

    preparedInput.classList.toggle("input-invalid", !validation.preparedValid);
    collectedInput.classList.toggle("input-invalid", !validation.collectedValid);

    if (!validation.valid) {
      errorEl.textContent = validation.message;
      errorEl.hidden = false;
      draftUncollectedEl.textContent = "—";
    } else {
      errorEl.textContent = "";
      errorEl.hidden = true;
      draftCounts[meal].prepared = validation.prepared;
      draftCounts[meal].collected = validation.collected;
      draftUncollectedEl.textContent = String(
        calculateUncollected(validation.prepared, validation.collected)
      );
    }

    const savedMeal = savedCounts[meal];
    const savedUncollected = calculateUncollected(savedMeal.prepared, savedMeal.collected);
    const pct =
      savedMeal.prepared > 0
        ? Math.min(100, Math.round((savedMeal.collected / savedMeal.prepared) * 100))
        : 0;

    savedBadgeEl.textContent = `Saved: ${savedUncollected} uncollected`;
    savedSummaryEl.textContent = `${savedMeal.collected} / ${savedMeal.prepared} collected`;
    progressEl.style.width = `${pct}%`;

    const isDirty =
      validation.valid &&
      (draftCounts[meal].prepared !== savedMeal.prepared ||
        draftCounts[meal].collected !== savedMeal.collected);

    saveMealBtn.disabled = !validation.valid || !isDirty;
  }

  function renderStatusBar() {
    const indicator = document.getElementById("unsaved-indicator");
    const saveAllBtn = document.getElementById("save-all-btn");

    const allValid = MEAL_KEYS.every((meal) => validateMeal(meal).valid);
    const dirty = hasUnsavedChanges();

    if (!allValid) {
      indicator.textContent = "Fix invalid input to save";
      indicator.className = "status-pill status-dirty";
      saveAllBtn.disabled = true;
      return;
    }

    if (dirty) {
      indicator.textContent = "Unsaved changes";
      indicator.className = "status-pill status-dirty";
      saveAllBtn.disabled = false;
    } else {
      indicator.textContent = "Dashboard up to date";
      indicator.className = "status-pill status-saved";
      saveAllBtn.disabled = true;
    }
  }

  function renderAll() {
    renderSummary();
    for (const meal of MEAL_KEYS) {
      renderMeal(meal);
    }
    renderStatusBar();
  }

  function saveMeals(mealsToSave) {
    let savedAny = false;

    for (const meal of mealsToSave) {
      const validation = validateMeal(meal);
      if (!validation.valid) {
        continue;
      }
      savedCounts[meal].prepared = validation.prepared;
      savedCounts[meal].collected = validation.collected;
      draftCounts[meal].prepared = validation.prepared;
      draftCounts[meal].collected = validation.collected;
      savedAny = true;
    }

    if (savedAny) {
      lastSavedTime = new Date();
    }

    renderAll();
  }

  function init() {
    const todayDateEl = document.getElementById("today-date");
    const now = new Date();
    const localDateIso = [
      now.getFullYear(),
      String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0"),
    ].join("-");
    todayDateEl.textContent = formatTodayDate(now);
    todayDateEl.setAttribute("datetime", localDateIso);

    for (const meal of MEAL_KEYS) {
      const preparedInput = document.getElementById(`${meal}-prepared`);
      const collectedInput = document.getElementById(`${meal}-collected`);

      preparedInput.value = String(savedCounts[meal].prepared);
      collectedInput.value = String(savedCounts[meal].collected);

      preparedInput.addEventListener("input", () => {
        renderMeal(meal);
        renderStatusBar();
      });

      collectedInput.addEventListener("input", () => {
        renderMeal(meal);
        renderStatusBar();
      });
    }

    document.querySelectorAll(".save-meal-btn").forEach((button) => {
      button.addEventListener("click", () => {
        const meal = button.getAttribute("data-meal");
        if (meal) {
          saveMeals([meal]);
        }
      });
    });

    document.getElementById("save-all-btn").addEventListener("click", () => {
      saveMeals(MEAL_KEYS);
    });

    renderAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
