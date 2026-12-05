(function () {
  "use strict";

  const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  function setFieldError(inputId, errorId, message) {
    const input = document.getElementById(inputId);
    const errorEl = document.getElementById(errorId);
    if (!input || !errorEl) {
      return;
    }

    if (message) {
      input.classList.add("input-invalid");
      input.setAttribute("aria-invalid", "true");
      errorEl.textContent = message;
      errorEl.hidden = false;
    } else {
      input.classList.remove("input-invalid");
      input.removeAttribute("aria-invalid");
      errorEl.textContent = "";
      errorEl.hidden = true;
    }
  }

  function showStatusBanner(message) {
    const banner = document.getElementById("form-status");
    if (!banner) {
      return;
    }
    banner.textContent = message;
    banner.hidden = false;
  }

  function clearStatusBanner() {
    const banner = document.getElementById("form-status");
    if (!banner) {
      return;
    }
    banner.textContent = "";
    banner.hidden = true;
  }

  function setupPasswordToggles() {
    document.querySelectorAll(".toggle-password").forEach((button) => {
      button.addEventListener("click", () => {
        const targetId = button.getAttribute("data-target");
        const input = targetId ? document.getElementById(targetId) : null;
        if (!input) {
          return;
        }

        const showing = input.type === "text";
        input.type = showing ? "password" : "text";
        button.textContent = showing ? "Show" : "Hide";
        button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      });
    });
  }

  function validateRegisterForm() {
    const fullName = document.getElementById("full-name").value.trim();
    const usn = document.getElementById("usn").value.trim();
    const email = document.getElementById("email").value.trim();
    const password = document.getElementById("password").value;
    const confirmPassword = document.getElementById("confirm-password").value;

    let isValid = true;

    if (!fullName) {
      setFieldError("full-name", "error-full-name", "Full name is required.");
      isValid = false;
    } else {
      setFieldError("full-name", "error-full-name", "");
    }

    if (!usn) {
      setFieldError("usn", "error-usn", "USN is required.");
      isValid = false;
    } else {
      setFieldError("usn", "error-usn", "");
    }

    if (!email) {
      setFieldError("email", "error-email", "College email is required.");
      isValid = false;
    } else if (!EMAIL_PATTERN.test(email)) {
      setFieldError("email", "error-email", "Enter a valid email address.");
      isValid = false;
    } else {
      setFieldError("email", "error-email", "");
    }

    if (!password) {
      setFieldError("password", "error-password", "Password is required.");
      isValid = false;
    } else if (password.length < 8) {
      setFieldError("password", "error-password", "Password must be at least 8 characters.");
      isValid = false;
    } else {
      setFieldError("password", "error-password", "");
    }

    if (!confirmPassword) {
      setFieldError("confirm-password", "error-confirm-password", "Please confirm your password.");
      isValid = false;
    } else if (confirmPassword !== password) {
      setFieldError("confirm-password", "error-confirm-password", "Passwords do not match.");
      isValid = false;
    } else {
      setFieldError("confirm-password", "error-confirm-password", "");
    }

    return isValid;
  }

  function validateLoginForm() {
    const identifier = document.getElementById("login-identifier").value.trim();
    const password = document.getElementById("login-password").value;

    let isValid = true;

    if (!identifier) {
      setFieldError(
        "login-identifier",
        "error-login-identifier",
        "Enter your Student ID or college email."
      );
      isValid = false;
    } else {
      setFieldError("login-identifier", "error-login-identifier", "");
    }

    if (!password) {
      setFieldError("login-password", "error-login-password", "Password is required.");
      isValid = false;
    } else {
      setFieldError("login-password", "error-login-password", "");
    }

    return isValid;
  }

  function initRegisterPage() {
    const form = document.getElementById("register-form");
    if (!form) {
      return;
    }

    form.querySelectorAll("input").forEach((input) => {
      input.addEventListener("input", () => {
        clearStatusBanner();
      });
    });

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      clearStatusBanner();

      if (!validateRegisterForm()) {
        return;
      }

      // No database or fake account creation yet; backend integration will be added later.
      showStatusBanner(
        "Registration details validated. No account was saved yet—backend connection will be added later."
      );
    });
  }

  function initLoginPage() {
    const form = document.getElementById("login-form");
    if (!form) {
      return;
    }

    form.querySelectorAll("input").forEach((input) => {
      input.addEventListener("input", () => {
        clearStatusBanner();
      });
    });

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      clearStatusBanner();

      if (!validateLoginForm()) {
        return;
      }

      // No database or fake authentication yet; backend integration will be added later.
      showStatusBanner(
        "Login details validated. Authentication is not connected yet—backend integration will be added later."
      );
    });
  }

  function init() {
    setupPasswordToggles();

    const page = document.body.getAttribute("data-page");
    if (page === "register") {
      initRegisterPage();
    } else if (page === "login") {
      initLoginPage();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
