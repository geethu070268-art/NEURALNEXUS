(function () {
  "use strict";

  const form = document.getElementById("scan-form");
  const tokenField = document.getElementById("qr-token");
  const mealField = document.getElementById("meal-type");
  const scanButton = document.getElementById("scan-submit");
  const scanMessage = document.getElementById("scan-message");
  const cameraMessage = document.getElementById("camera-message");
  const cameraFrame = document.querySelector(".camera-frame");
  const video = document.getElementById("camera-preview");
  const startButton = document.getElementById("start-camera");
  const stopButton = document.getElementById("stop-camera");
  const placeholder = document.getElementById("camera-placeholder");
  const result = document.getElementById("scan-result");
  let cameraStream = null;
  let barcodeDetector = null;
  let scanTimer = null;
  let cameraActive = false;

  const mealNames = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner" };

  function setMessage(element, text, kind) {
    element.textContent = text || "";
    element.className = "form-message" + (kind ? " is-" + kind : "");
  }

  function friendlyError(error) {
    const details = error && error.details ? error.details : {};
    if (error && error.code === "invalid_token") {
      return "This QR token is not recognized or has been replaced. Ask the student to open their current QR.";
    }
    if (error && error.code === "already_collected") {
      return "This student has already collected this meal" +
        (details.collected_at ? " at " + details.collected_at + " IST." : ".");
    }
    if (error && error.code === "outside_meal_window") {
      return error.message || "That meal's collection window is not open right now.";
    }
    if (error && error.code === "account_inactive") {
      return "This student's account is inactive. Ask an administrator for help.";
    }
    return (error && error.message) || "Could not record this meal. Please try again.";
  }

  async function stopCamera() {
    cameraActive = false;
    if (scanTimer) {
      window.clearTimeout(scanTimer);
      scanTimer = null;
    }
    if (cameraStream) {
      cameraStream.getTracks().forEach(function (track) { track.stop(); });
      cameraStream = null;
    }
    video.srcObject = null;
    cameraFrame.classList.remove("camera-active");
    startButton.disabled = false;
    stopButton.disabled = true;
  }

  async function readCameraFrame() {
    if (!cameraActive || !cameraStream) return;
    try {
      const codes = await barcodeDetector.detect(video);
      if (codes.length && codes[0].rawValue) {
        tokenField.value = codes[0].rawValue.trim();
        await stopCamera();
        await submitScan();
        return;
      }
    } catch (error) {
      await stopCamera();
      setMessage(cameraMessage, "The camera could not read a QR code. You can paste the token below.", "warning");
      return;
    }
    scanTimer = window.setTimeout(readCameraFrame, 180);
  }

  async function startCamera() {
    if (!("BarcodeDetector" in window)) {
      setMessage(cameraMessage, "This browser does not support QR camera scanning. Paste the QR token below instead.", "warning");
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setMessage(cameraMessage, "Camera access is unavailable here. Open this page on localhost or a secure site, or paste the token below.", "warning");
      return;
    }
    startButton.disabled = true;
    setMessage(cameraMessage, "Starting camera…");
    try {
      barcodeDetector = new window.BarcodeDetector({ formats: ["qr_code"] });
      cameraStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false
      });
      video.srcObject = cameraStream;
      await video.play();
      cameraFrame.classList.add("camera-active");
      cameraActive = true;
      stopButton.disabled = false;
      setMessage(cameraMessage, "Camera is ready. Hold the student's QR inside the frame.");
      readCameraFrame();
    } catch (error) {
      await stopCamera();
      setMessage(cameraMessage, "Camera permission was not granted or the camera is unavailable. Paste the QR token below.", "warning");
    }
  }

  async function scanTimestamp(collectionId, mealDate, mealType) {
    const query = "/api/canteen/collections?date=" + encodeURIComponent(mealDate) +
      "&meal_type=" + encodeURIComponent(mealType);
    const response = await api("GET", query);
    const record = (response.collections || []).find(function (item) {
      return Number(item.id) === Number(collectionId);
    });
    return record ? record.collected_at : null;
  }

  async function submitScan() {
    const token = tokenField.value.trim();
    if (!token) {
      setMessage(scanMessage, "Scan a QR code or enter its token first.", "error");
      tokenField.focus();
      return;
    }

    const body = { token: token };
    if (mealField.value) body.meal_type = mealField.value;
    scanButton.disabled = true;
    setMessage(scanMessage, "Checking the QR and recording the meal…");
    result.hidden = true;

    try {
      const scanned = await api("POST", "/api/canteen/scan", body);
      let collectedAt = null;
      try {
        collectedAt = await scanTimestamp(scanned.collection_id, scanned.meal_date, scanned.meal_type);
      } catch (timestampError) {
        if (timestampError.code === "unauthorized" || timestampError.status === 401) {
          window.location.assign("/canteen/login");
          return;
        }
      }

      document.getElementById("result-name").textContent = scanned.student.full_name;
      document.getElementById("result-usn").textContent = scanned.student.usn;
      document.getElementById("result-meal").textContent = mealNames[scanned.meal_type] || scanned.meal_type;
      document.getElementById("result-date").textContent = scanned.meal_date;
      document.getElementById("result-time").textContent =
        collectedAt ? collectedAt + " IST" : "Saved; refresh the dashboard to verify";
      document.getElementById("result-planned").textContent = scanned.had_planned ? "Yes" : "No";
      result.hidden = false;
      setMessage(scanMessage, "Collection recorded successfully.", "success");
      tokenField.value = "";
      tokenField.focus();
    } catch (error) {
      if (error.code === "unauthorized" || error.status === 401) {
        window.location.assign("/canteen/login");
        return;
      }
      setMessage(scanMessage, friendlyError(error), "error");
    } finally {
      scanButton.disabled = false;
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    submitScan();
  });
  startButton.addEventListener("click", startCamera);
  stopButton.addEventListener("click", stopCamera);
  window.addEventListener("pagehide", stopCamera);
})();
