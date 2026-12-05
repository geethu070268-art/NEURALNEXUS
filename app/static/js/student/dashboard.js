/* Student dashboard session check, personal QR display and logout. */
(() => {
  "use strict";
  const name = document.getElementById("student-name");
  const status = document.getElementById("dashboard-status");
  const logout = document.getElementById("logout-button");
  const qrImage = document.getElementById("student-qr-image");
  const qrLoading = document.getElementById("qr-loading");
  const qrDownload = document.getElementById("qr-download");
  const qrRegenerate = document.getElementById("qr-regenerate");
  const qrStatus = document.getElementById("qr-status");

  function showQrError(message) {
    qrLoading.textContent = message;
    qrLoading.hidden = false;
    qrImage.hidden = true;
    qrDownload.hidden = true;
    qrRegenerate.hidden = true;
  }

  async function loadQr() {
    qrLoading.textContent = "Loading your QR code…";
    qrLoading.hidden = false;
    qrStatus.textContent = "";
    try {
      const metadata = await api("GET", "/api/student/qr");
      const imageUrl = metadata.image_url || "/api/student/qr.png";
      qrImage.onload = () => {
        qrImage.hidden = false;
        qrLoading.hidden = true;
        qrDownload.href = imageUrl;
        qrDownload.hidden = false;
        qrRegenerate.hidden = false;
      };
      qrImage.onerror = () => showQrError("We couldn't load your QR code. Please try again.");
      qrImage.src = imageUrl;
    } catch (error) {
      showQrError(error?.message || "Your QR code is not available right now.");
    }
  }

  api("GET", "/api/auth/me").then((user) => {
    if (user.role !== "student") {
      window.location.replace("/login");
      return;
    }
    name.textContent = user.name || "student";
    loadQr();
  }).catch(() => window.location.replace("/login"));

  qrRegenerate.addEventListener("click", async () => {
    const confirmed = window.confirm("Generate a new QR code? Your current QR code will stop working.");
    if (!confirmed) return;
    qrRegenerate.disabled = true;
    qrRegenerate.textContent = "Generating…";
    try {
      await api("POST", "/api/student/qr/regenerate");
      qrStatus.textContent = "A new QR code has been generated. Your old code is no longer valid.";
      await loadQr();
    } catch (error) {
      qrStatus.textContent = error?.message || "Could not generate a new QR code.";
    } finally {
      qrRegenerate.disabled = false;
      qrRegenerate.textContent = "Generate a new QR";
    }
  });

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
