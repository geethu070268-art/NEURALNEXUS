(() => {
  const image = document.getElementById("student-qr-image");
  const status = document.getElementById("qr-status");
  const issued = document.getElementById("qr-issued");
  const button = document.getElementById("qr-regenerate");
  async function load(regenerate = false) {
    button.disabled = true;
    status.hidden = false;
    status.textContent = regenerate ? "Creating a new QR code…" : "Loading your QR code…";
    try {
      const info = regenerate ? await api("POST", "/api/student/qr/regenerate") : await api("GET", "/api/student/qr");
      image.src = `${info.image_url}?v=${encodeURIComponent(info.token_id)}`;
      image.hidden = false;
      issued.textContent = `Issued: ${info.issued_at}`;
      status.textContent = "QR code ready.";
    } catch (error) {
      image.hidden = true;
      status.textContent = error?.message || "Could not load your QR code.";
    } finally { button.disabled = false; }
  }
  button.addEventListener("click", () => load(true));
  load();
})();
