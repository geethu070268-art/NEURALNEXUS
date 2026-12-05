/* Student registration and login. Uses the shared api() helper and Flask session cookie. */
(() => {
  "use strict";

  const form = document.querySelector("#register-form, #login-form");
  if (!form) return;

  const status = document.getElementById("form-status");
  const submit = document.getElementById("submit-button");

  function showMessage(message, isError = true) {
    status.textContent = message;
    status.hidden = false;
    status.classList.toggle("status-error", isError);
    status.classList.toggle("status-success", !isError);
  }

  function errorMessage(error) {
    const messages = {
      usn_taken: "An account with this USN already exists.",
      email_taken: "An account with this email already exists.",
      invalid_credentials: "Incorrect USN or password.",
      account_inactive: "This account has been deactivated."
    };
    return messages[error?.code] || error?.message || "Something went wrong. Please try again.";
  }

  // If a valid student session already exists, go straight to the dashboard.
  api("GET", "/api/auth/me").then((user) => {
    if (user?.role === "student") window.location.replace("/student");
  }).catch(() => {});

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    status.hidden = true;

    if (!form.reportValidity()) return;

    const password = document.getElementById("password").value;
    if (form.id === "register-form") {
      const confirm = document.getElementById("confirm-password").value;
      if (password !== confirm) {
        showMessage("The passwords do not match.");
        return;
      }
      if (password.length < 8) {
        showMessage("Password must contain at least 8 characters.");
        return;
      }
    }

    submit.disabled = true;
    submit.textContent = form.id === "register-form" ? "Creating account…" : "Signing in…";

    try {
      if (form.id === "register-form") {
        const payload = {
          usn: document.getElementById("usn").value.trim().toUpperCase(),
          full_name: document.getElementById("full-name").value.trim(),
          email: document.getElementById("email").value.trim().toLowerCase(),
          password,
          department: document.getElementById("department").value.trim(),
          hostel: document.getElementById("hostel").value.trim()
        };
        await api("POST", "/api/auth/student/register", payload);
        showMessage("Registration successful. You can now log in with your USN.", false);
        form.reset();
        window.setTimeout(() => window.location.assign("/login"), 900);
      } else {
        const payload = {
          role: "student",
          identifier: document.getElementById("identifier").value.trim().toUpperCase(),
          password
        };
        await api("POST", "/api/auth/login", payload);
        window.location.assign("/student");
      }
    } catch (error) {
      showMessage(errorMessage(error));
    } finally {
      submit.disabled = false;
      submit.textContent = form.id === "register-form" ? "Register" : "Log in";
    }
  });
})();
