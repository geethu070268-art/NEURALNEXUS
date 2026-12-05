/* Student registration and login. All requests use the shared api() wrapper. */
(function () {
  "use strict";

  const USN_PATTERN = /^[A-Z0-9]{3}[0-9]{2}[A-Z]{2}[0-9]{3}$/;
  const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  function byId(id) { return document.getElementById(id); }

  function setError(inputId, errorId, message) {
    const input = byId(inputId);
    const error = byId(errorId);
    if (!input || !error) return;
    input.setAttribute("aria-invalid", message ? "true" : "false");
    error.textContent = message || "";
    error.hidden = !message;
  }

  function status(message, kind) {
    const el = byId("form-status");
    if (!el) return;
    el.textContent = message;
    el.dataset.kind = kind || "info";
    el.hidden = !message;
  }

  function clearErrors(form) {
    form.querySelectorAll(".student-field-error").forEach((el) => {
      el.textContent = "";
      el.hidden = true;
    });
    form.querySelectorAll("input").forEach((el) => el.setAttribute("aria-invalid", "false"));
  }

  function setBusy(form, busy) {
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      button.disabled = busy;
      button.textContent = busy ? "Please wait…" : (form.id === "register-form" ? "Create account" : "Log in");
    }
  }

  function apiErrorMessage(error, fallback) {
    const code = error && error.code;
    const messages = {
      usn_taken: "An account with this USN already exists. Try logging in instead.",
      email_taken: "An account with this email already exists.",
      invalid_credentials: "The USN or password is incorrect.",
      account_inactive: "This account has been deactivated. Contact your college administrator.",
      validation_error: (error && error.message) || "Please check the details and try again."
    };
    return messages[code] || (error && error.message) || fallback;
  }

  function setupPasswordToggles() {
    document.querySelectorAll(".student-password-toggle").forEach((button) => {
      button.addEventListener("click", () => {
        const input = byId(button.dataset.target);
        if (!input) return;
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        button.textContent = show ? "Hide" : "Show";
        button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });
  }

  function initRegister() {
    const form = byId("register-form");
    if (!form) return;

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      status("");
      clearErrors(form);

      const fullName = byId("full-name").value.trim();
      const usn = byId("usn").value.trim().toUpperCase();
      const email = byId("email").value.trim().toLowerCase();
      const password = byId("password").value;
      const confirmation = byId("confirm-password").value;
      let valid = true;

      if (!fullName || fullName.length > 100) {
        setError("full-name", "error-full-name", "Enter your name (up to 100 characters).");
        valid = false;
      }
      if (!USN_PATTERN.test(usn)) {
        setError("usn", "error-usn", "Enter a USN in the format 1BM26CS001.");
        valid = false;
      }
      if (!EMAIL_PATTERN.test(email) || email.length > 254) {
        setError("email", "error-email", "Enter a valid college email address.");
        valid = false;
      }
      if (password.length < 8 || password.length > 128) {
        setError("password", "error-password", "Password must be 8–128 characters.");
        valid = false;
      }
      if (confirmation !== password || !confirmation) {
        setError("confirm-password", "error-confirm-password", "Passwords must match.");
        valid = false;
      }
      if (!valid) return;

      if (typeof window.api !== "function") {
        status("The shared API helper is not ready yet. Please try again after it is implemented.", "error");
        return;
      }

      setBusy(form, true);
      try {
        await window.api("POST", "/api/auth/student/register", {
          usn: usn,
          full_name: fullName,
          email: email,
          password: password
        });
        form.reset();
        status("Your account was created. Please log in with your USN and password.", "success");
        window.setTimeout(() => { window.location.assign("/login?registered=1"); }, 900);
      } catch (error) {
        status(apiErrorMessage(error, "Registration failed. Please try again."), "error");
      } finally {
        setBusy(form, false);
      }
    });
  }

  function initLogin() {
    const form = byId("login-form");
    if (!form) return;

    const params = new URLSearchParams(window.location.search);
    if (params.get("registered") === "1") {
      status("Registration successful. Log in with your USN and password.", "success");
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      status("");
      clearErrors(form);

      const usn = byId("login-usn").value.trim().toUpperCase();
      const password = byId("login-password").value;
      let valid = true;

      if (!USN_PATTERN.test(usn)) {
        setError("login-usn", "error-login-usn", "Enter a USN in the format 1BM26CS001.");
        valid = false;
      }
      if (!password) {
        setError("login-password", "error-login-password", "Password is required.");
        valid = false;
      }
      if (!valid) return;

      if (typeof window.api !== "function") {
        status("The shared API helper is not ready yet. Please try again after it is implemented.", "error");
        return;
      }

      setBusy(form, true);
      try {
        const user = await window.api("POST", "/api/auth/login", {
          role: "student",
          identifier: usn,
          password: password
        });
        if (!user || user.role !== "student") {
          status("The server did not return a student session. Please contact support.", "error");
          return;
        }
        window.location.assign("/student");
      } catch (error) {
        status(apiErrorMessage(error, "Login failed. Please try again."), "error");
      } finally {
        setBusy(form, false);
      }
    });
  }

  function init() {
    setupPasswordToggles();
    initRegister();
    initLogin();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
