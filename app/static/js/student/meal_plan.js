(() => {
  const monday = new Date(`${window.STUDENT_WEEK_START}T12:00:00`);
  const meals = ["breakfast", "lunch", "dinner"];
  const wrap = document.getElementById("meal-plan-items");
  const form = document.getElementById("meal-plan-form");
  const status = document.getElementById("plan-status");
  const submit = document.getElementById("plan-submit");
  const rows = [];
  for (let day = 0; day < 7; day++) {
    const date = new Date(monday); date.setDate(monday.getDate() + day);
    const iso = date.toISOString().slice(0, 10);
    const section = document.createElement("section");
    section.style.cssText = "padding:12px 0;border-bottom:1px solid #ddd";
    const heading = document.createElement("h2"); heading.textContent = date.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" }); section.append(heading);
    for (const meal of meals) {
      const label = document.createElement("label"); label.style.cssText = "display:inline-flex;gap:8px;margin:8px 16px 8px 0;align-items:center";
      const name = document.createElement("span"); name.textContent = meal[0].toUpperCase() + meal.slice(1);
      const select = document.createElement("select"); select.setAttribute("aria-label", `${meal} ${iso}`);
      [["", "No answer"], ["yes", "Yes"], ["no", "No"]].forEach(([value, text]) => { const option = document.createElement("option"); option.value = value; option.textContent = text; select.append(option); });
      label.append(name, select); section.append(label); rows.push({ meal_date: iso, meal_type: meal, select });
    }
    wrap.append(section);
  }
  async function load() {
    try {
      const plan = await api("GET", `/api/student/meal-plans/${window.STUDENT_WEEK_START}`);
      for (const item of plan.items) { const row = rows.find((r) => r.meal_date === item.meal_date && r.meal_type === item.meal_type); if (row) row.select.value = item.will_attend ? "yes" : "no"; }
      if (plan.submitted) { status.textContent = "This meal plan has been submitted and is locked."; submit.disabled = true; rows.forEach((r) => { r.select.disabled = true; }); }
      else status.textContent = plan.can_submit ? "Choose at least one meal, then submit. Submitted plans cannot be changed." : "This week can no longer be submitted.";
    } catch (error) { status.textContent = error?.message || "Could not load the meal plan."; submit.disabled = true; }
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const items = rows.filter((r) => r.select.value).map((r) => ({ meal_date: r.meal_date, meal_type: r.meal_type, will_attend: r.select.value === "yes" }));
    if (!items.length) { status.textContent = "Choose Yes or No for at least one meal."; return; }
    if (!window.confirm("Submit this plan? You cannot edit it after submission.")) return;
    submit.disabled = true;
    try { await api("POST", `/api/student/meal-plans/${window.STUDENT_WEEK_START}`, { items }); await load(); }
    catch (error) { status.textContent = error?.message || "Could not submit the plan."; submit.disabled = false; }
  });
  load();
})();
