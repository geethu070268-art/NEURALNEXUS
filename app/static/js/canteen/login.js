(function () {
  "use strict";

  const form = document.getElementById("staff-login-form");
  const identifier = document.getElementById("staff-identifier");
  const password = document.getElementById("staff-password");
  const message = document.getElementById("login-message");
  const button = document.getElementById("login-submit");

  function showMessage(text, kind) {
    message.textContent = text || "";
    message.className = "form-message" + (kind ? " is-" + kind : "");
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const username = identifier.value.trim();
    if (!username || !password.value) {
      showMessage("Enter your username and password.", "error");
      return;
    }

    button.disabled = true;
    showMessage("Signing in…");
    try {
      await api("POST", "/api/auth/login", {
        role: "staff",
        identifier: username,
        password: password.value
      });
      window.location.assign("/canteen");
    } catch (error) {
      if (error.code === "invalid_credentials") {
        showMessage("That username or password did not match.", "error");
      } else if (error.code === "account_inactive") {
        showMessage("This staff account is inactive. Ask an administrator for help.", "error");
      } else if (error.code === "NETWORK_ERROR") {
        showMessage(error.message, "error");
      } else {
        showMessage(error.message || "Could not sign in. Please try again.", "error");
      }
      button.disabled = false;
    }
  });
})();
