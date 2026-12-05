/* Student dashboard session check and logout. */
(() => {
  "use strict";
  const name = document.getElementById("student-name");
  const status = document.getElementById("dashboard-status");
  const logout = document.getElementById("logout-button");

  api("GET", "/api/auth/me").then((user) => {
    if (user.role !== "student") {
      window.location.replace("/login");
      return;
    }
    name.textContent = user.name || "student";
  }).catch(() => window.location.replace("/login"));

  logout.addEventListener("click", async () => {
    logout.disabled = true;
    logout.textContent = "Logging out…";
    try {
      await api("POST", "/api/auth/logout");
      window.location.replace("/login");
    } catch (error) {
      status.textContent = error?.message || "Could not log out. Please try again.";
      status.hidden = false;
      logout.disabled = false;
      logout.textContent = "Log out";
    }
  });
})();
