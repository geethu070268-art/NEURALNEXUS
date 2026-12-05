(function () {
  "use strict";

  const button = document.getElementById("logout-button");
  if (!button) return;

  button.addEventListener("click", async function () {
    button.disabled = true;
    try {
      await api("POST", "/api/auth/logout");
      window.location.assign("/canteen/login");
    } catch (error) {
      button.disabled = false;
      window.alert(error.message || "Could not log out. Check the connection and try again.");
    }
  });
})();
