(() => {
  const cameraBtn = document.getElementById("camera-btn");
  const cameraModal = document.getElementById("camera-modal");
  const cameraUrlInput = document.getElementById("camera-url");
  const cameraMaskedEl = document.getElementById("camera-masked");
  const cameraSaveBtn = document.getElementById("camera-save");
  const cameraCancelBtn = document.getElementById("camera-cancel");
  const cameraConfigError = document.getElementById("camera-config-error");
  const cameraConfigOk = document.getElementById("camera-config-ok");

  const SOURCE_LABELS = {
    panel: "salva na configuração",
    yaml: "config/default.yaml",
    env: "variável RTSP_URL",
  };

  function hideCameraFeedback() {
    if (cameraConfigError) cameraConfigError.hidden = true;
    if (cameraConfigOk) cameraConfigOk.hidden = true;
  }

  function showCameraError(message) {
    if (!cameraConfigError) return;
    cameraConfigError.textContent = message;
    cameraConfigError.hidden = false;
    if (cameraConfigOk) cameraConfigOk.hidden = true;
  }

  function showCameraOk(message) {
    if (!cameraConfigOk) return;
    cameraConfigOk.textContent = message;
    cameraConfigOk.hidden = false;
    if (cameraConfigError) cameraConfigError.hidden = true;
  }

  function setCameraModalOpen(open) {
    if (!cameraModal) return;
    cameraModal.classList.toggle("is-open", open);
    cameraModal.hidden = !open;
    cameraModal.setAttribute("aria-hidden", open ? "false" : "true");
    const liveVideo = document.getElementById("video");
    liveVideo?.classList.toggle("dimmed", open);
    if (open) {
      hideCameraFeedback();
      loadCameraConfig();
    }
  }

  async function loadCameraConfig() {
    try {
      const res = await fetch("/api/camera");
      if (!res.ok) return;
      const data = await res.json();
      if (cameraMaskedEl) {
        if (data.configured && data.rtsp_url_masked) {
          const src = SOURCE_LABELS[data.source] || data.source || "";
          cameraMaskedEl.textContent = src
            ? `Em uso: ${data.rtsp_url_masked} (${src})`
            : `Em uso: ${data.rtsp_url_masked}`;
          cameraMaskedEl.hidden = false;
          if (cameraUrlInput) {
            cameraUrlInput.placeholder = "Cole uma nova URL para trocar a câmera";
          }
        } else {
          cameraMaskedEl.hidden = true;
          if (cameraUrlInput) {
            cameraUrlInput.placeholder =
              "rtsp://usuario:senha@IP:554/cam/realmonitor?channel=1&subtype=1";
          }
        }
      }
    } catch {
      /* ignore */
    }
  }

  async function saveCameraUrl() {
    if (!cameraUrlInput || !cameraSaveBtn) return;
    const url = cameraUrlInput.value.trim();
    hideCameraFeedback();
    if (!url) {
      showCameraError("Informe a URL RTSP.");
      return;
    }
    cameraSaveBtn.disabled = true;
    try {
      const res = await fetch("/api/camera", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rtsp_url: url }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = data.detail;
        let message = "Não foi possível salvar a URL.";
        if (typeof detail === "string") message = detail;
        else if (Array.isArray(detail) && detail[0]?.msg) message = detail[0].msg;
        showCameraError(message);
        return;
      }
      cameraUrlInput.value = "";
      if (cameraMaskedEl && data.rtsp_url_masked) {
        cameraMaskedEl.textContent = `Em uso: ${data.rtsp_url_masked} (salva na configuração)`;
        cameraMaskedEl.hidden = false;
        cameraUrlInput.placeholder = "Cole uma nova URL para trocar a câmera";
      }
      showCameraOk("Conectando à câmera…");
      const liveVideo = document.getElementById("video");
      if (liveVideo) {
        liveVideo.src = `/stream?t=${Date.now()}`;
      }
    } catch {
      showCameraError("Falha de rede ao salvar.");
    } finally {
      cameraSaveBtn.disabled = false;
    }
  }

  cameraSaveBtn?.addEventListener("click", () => {
    saveCameraUrl();
  });

  cameraUrlInput?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      saveCameraUrl();
    }
  });

  cameraBtn?.addEventListener("click", () => {
    setCameraModalOpen(true);
  });

  cameraCancelBtn?.addEventListener("click", () => {
    setCameraModalOpen(false);
  });

  cameraModal?.addEventListener("click", (event) => {
    if (event.target === cameraModal) {
      setCameraModalOpen(false);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && cameraModal && !cameraModal.hidden) {
      setCameraModalOpen(false);
    }
  });
})();