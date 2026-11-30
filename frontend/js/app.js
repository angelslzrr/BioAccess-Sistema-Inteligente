"use strict";

(() => {
  const { API_BASE_URL, REFRESH_INTERVAL_MS } = window.BIOACCESS_CONFIG;
  const $ = (id) => document.getElementById(id);

  const STATUS_LABEL = {
    granted: "Asistencia registrada",
    denied: "Acceso denegado",
    spoof: "Intento de fraude",
  };
  const ALLOWED_TYPES = ["image/jpeg", "image/png"];

  const state = { photoBlob: null, stream: null, timer: null,
    avgLatency: null, online: false };

  // ---------------------------------------------------------------
  // HTTP
  // ---------------------------------------------------------------
  async function api(path, options = {}) {
    const response = await fetch(`${API_BASE_URL}${path}`, options);
    if (!response.ok) {
      let detail = `Error ${response.status}`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") {
          detail = body.detail;
        } else if (Array.isArray(body.detail)) {
          detail = body.detail.map((d) => d.msg).join("; ");
        }
      } catch (_) { /* cuerpo vacío */ }
      throw new Error(detail);
    }
    return response.status === 204 ? null : response.json();
  }

  // ---------------------------------------------------------------
  // Helpers de UI (siempre textContent: sin riesgo de XSS)
  // ---------------------------------------------------------------
  function toast(message, kind = "ok") {
    const el = $("toast");
    el.textContent = message;
    el.className = `toast toast--${kind}`;
    el.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { el.hidden = true; }, 4000);
  }

  function cell(row, text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    row.appendChild(td);
    return td;
  }

  function emptyRow(body, cols, text) {
    const tr = document.createElement("tr");
    const td = cell(tr, text, "empty");
    td.colSpan = cols;
    body.replaceChildren(tr);
  }

  function formatDate(iso) {
    if (!iso) return "-";
    // Mongo devuelve UTC; si falta la zona se asume UTC.
    const value = /[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`;
    return new Date(value).toLocaleString("es-PE", { hour12: false });
  }

  function confirmDialog(title, message, okLabel) {
    return new Promise((resolve) => {
      const dialog = $("confirm-modal");
      $("confirm-title").textContent = title;
      $("confirm-text").textContent = message;
      $("confirm-ok").textContent = okLabel;
      dialog.addEventListener("close", () => {
        resolve(dialog.returnValue === "ok");
      }, { once: true });
      dialog.returnValue = "cancel";
      dialog.showModal();
    });
  }

  // ---------------------------------------------------------------
  // Estado del sistema (header)
  // ---------------------------------------------------------------
  function renderStatus() {
    const box = $("api-status");
    const latency = state.avgLatency == null
      ? "\u2014" : `${Math.round(state.avgLatency)} ms`;
    box.className = `status ${state.online ? "status--ok" : "status--error"}`;
    $("status-title").textContent = state.online
      ? "Sistema en línea" : "Sistema sin conexión";
    $("status-detail").textContent = state.online
      ? `Conexión activa · Latencia promedio: ${latency}`
      : "No se puede contactar con el servidor o MongoDB";
  }

  async function checkHealth() {
    try {
      const health = await api("/api/health");
      state.online = health.status === "ok";
    } catch (_) {
      state.online = false;
    }
    renderStatus();
  }

  // ---------------------------------------------------------------
  // Pestañas
  // ---------------------------------------------------------------
  function selectMainTab(name) {
    const audit = name === "audit";
    $("tab-audit").classList.toggle("tab--active", audit);
    $("tab-students").classList.toggle("tab--active", !audit);
    $("tab-audit").setAttribute("aria-selected", String(audit));
    $("tab-students").setAttribute("aria-selected", String(!audit));
    $("panel-audit").hidden = !audit;
    $("panel-students").hidden = audit;
  }

  // ---------------------------------------------------------------
  // Estudiantes
  // ---------------------------------------------------------------
  async function loadStudents() {
    const body = $("students-body");
    try {
      const users = await api("/api/users?limit=200");
      $("students-count").textContent = String(users.length);
      if (users.length === 0) {
        emptyRow(body, 4, "Aún no hay estudiantes matriculados");
        return;
      }
      body.replaceChildren(...users.map(studentRow));
    } catch (error) {
      emptyRow(body, 4, `No se pudo cargar: ${error.message}`);
    }
  }

  function studentRow(user) {
    const tr = document.createElement("tr");
    cell(tr, user.full_name);
    cell(tr, user.student_code);
    const samples = user.embeddings_count ?? 0;
    const face = cell(tr, "");
    const pill = document.createElement("span");
    pill.className = `pill pill--${samples > 0 ? "active" : "none"}`;
    pill.textContent = samples > 0
      ? `Activo (${samples} ${samples === 1 ? "muestra" : "muestras"})`
      : "Sin registro";
    face.appendChild(pill);
    const td = document.createElement("td");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn--row-danger";
    button.textContent = "Eliminar";
    button.addEventListener("click", () => removeStudent(user));
    td.appendChild(button);
    tr.appendChild(td);
    return tr;
  }

  async function removeStudent(user) {
    const ok = await confirmDialog(
      "Eliminar estudiante",
      `Se eliminará a ${user.full_name} y su registro facial. ` +
      "Esta acción no se puede deshacer.",
      "Eliminar",
    );
    if (!ok) return;
    try {
      await api(`/api/users/${encodeURIComponent(user.id)}`,
        { method: "DELETE" });
      toast(`${user.full_name} eliminado`);
      await loadStudents();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  // ---------------------------------------------------------------
  // Modal de matrícula: foto por arrastre, archivo o cámara
  // ---------------------------------------------------------------
  function setPhoto(blob) {
    state.photoBlob = blob;
    const preview = $("photo-preview");
    if (preview.src) URL.revokeObjectURL(preview.src);
    if (blob) {
      preview.src = URL.createObjectURL(blob);
      preview.hidden = false;
    } else {
      preview.removeAttribute("src");
      preview.hidden = true;
    }
    $("photo-clear").hidden = !blob;
  }

  function acceptFile(file) {
    if (!file) return;
    if (!ALLOWED_TYPES.includes(file.type)) {
      enrollMessage("Use una imagen JPG o PNG.", "error");
      return;
    }
    enrollMessage("", "ok");
    stopCamera();
    setPhoto(file);
  }

  async function startCamera() {
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      $("cam-video").srcObject = state.stream;
      $("cam-capture").disabled = false;
    } catch (error) {
      $("cam-pane").hidden = true;
      toast(`No se pudo abrir la cámara: ${error.message}`, "error");
    }
  }

  function stopCamera() {
    if (state.stream) {
      state.stream.getTracks().forEach((track) => track.stop());
      state.stream = null;
    }
    $("cam-video").srcObject = null;
    $("cam-capture").disabled = true;
    $("cam-pane").hidden = true;
    $("cam-toggle").textContent = "Usar cámara";
  }

  async function toggleCamera() {
    if (state.stream) {
      stopCamera();
      return;
    }
    $("cam-pane").hidden = false;
    $("cam-toggle").textContent = "Apagar cámara";
    await startCamera();
    if (!state.stream) $("cam-toggle").textContent = "Usar cámara";
  }

  function capturePhoto() {
    const video = $("cam-video");
    if (!video.videoWidth) {
      toast("La cámara aún no está lista", "error");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    // Sin espejo: el motor de cámara tampoco espeja.
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      setPhoto(blob);
      stopCamera();
    }, "image/jpeg", 0.92);
  }

  function enrollMessage(text, kind) {
    const el = $("enroll-msg");
    el.textContent = text;
    el.className = `msg msg--${kind}`;
  }

  function openEnrollModal() {
    resetEnrollForm();
    $("enroll-modal").showModal();
    $("full-name").focus();
  }

  function closeEnrollModal() {
    stopCamera();
    $("enroll-modal").close();
  }

  function resetEnrollForm() {
    $("enroll-form").reset();
    $("photo-file").value = "";
    setPhoto(null);
    stopCamera();
    enrollMessage("", "ok");
  }

  async function submitEnrollment(event) {
    event.preventDefault();
    const fullName = $("full-name").value.trim();
    const code = $("student-code").value.trim();
    if (fullName.length < 3 || code.length < 3) {
      enrollMessage("Complete nombre y código (mínimo 3 caracteres).",
        "error");
      return;
    }
    if (!state.photoBlob) {
      enrollMessage("Agregue una fotografía (archivo o cámara).",
        "error");
      return;
    }
    const form = new FormData();
    form.append("full_name", fullName);
    form.append("student_code", code);
    form.append("photo", state.photoBlob, "photo.jpg");

    const button = $("enroll-submit");
    button.disabled = true;
    enrollMessage("Procesando rostro…", "ok");
    try {
      await api("/api/users/enroll", { method: "POST", body: form });
      toast(`${fullName} matriculado correctamente`);
      closeEnrollModal();
      await loadStudents();
    } catch (error) {
      enrollMessage(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  function setupDropzone() {
    const zone = $("dropzone");
    ["dragenter", "dragover"].forEach((name) => {
      zone.addEventListener(name, (e) => {
        e.preventDefault();
        zone.classList.add("dropzone--over");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      zone.addEventListener(name, (e) => {
        e.preventDefault();
        zone.classList.remove("dropzone--over");
      });
    });
    zone.addEventListener("drop", (e) => {
      acceptFile(e.dataTransfer.files[0]);
    });
    $("photo-file").addEventListener("change", (e) => {
      acceptFile(e.target.files[0]);
    });
  }

  // ---------------------------------------------------------------
  // Historial de asistencia
  // ---------------------------------------------------------------
  async function loadStats() {
    try {
      const stats = await api("/api/access-logs/stats");
      $("m-total").textContent = String(stats.total);
      $("m-granted").textContent = String(stats.granted);
      $("m-denied").textContent = String(stats.denied);
      $("m-alerts").textContent = String(stats.alerts);
      state.avgLatency = stats.avg_latency_ms;
      renderStatus();
    } catch (_) { /* el indicador de salud ya informa */ }
  }

  function matchCell(row, similarity) {
    const td = document.createElement("td");
    if (similarity == null) {
      td.textContent = "-";
    } else {
      const percent = Math.round(similarity * 100);
      const wrap = document.createElement("div");
      wrap.className = "match";
      const label = document.createElement("span");
      label.textContent = `${percent}%`;
      const bar = document.createElement("div");
      bar.className = "match__bar";
      const fill = document.createElement("i");
      fill.style.width = `${Math.min(Math.max(percent, 0), 100)}%`;
      bar.appendChild(fill);
      wrap.append(label, bar);
      td.appendChild(wrap);
    }
    row.appendChild(td);
  }

  function auditRow(log) {
    const tr = document.createElement("tr");
    if (log.is_alert) tr.className = "row--alert";
    cell(tr, formatDate(log.timestamp));
    const status = cell(tr, "");
    const pill = document.createElement("span");
    pill.className = `pill pill--${log.status}`;
    pill.textContent = STATUS_LABEL[log.status] || log.status;
    status.appendChild(pill);
    cell(tr, log.full_name || "Desconocido");
    matchCell(tr, log.similarity);
    cell(tr, log.latency_ms == null
      ? "-" : `${Math.round(log.latency_ms)} ms`);
    cell(tr, log.reason || "-");
    return tr;
  }

  async function loadAudit() {
    const body = $("audit-body");
    const filter = $("audit-filter").value;
    const query = new URLSearchParams({ limit: "100" });
    if (filter) query.set("status", filter);
    try {
      const logs = await api(`/api/access-logs?${query}`);
      if (logs.length === 0) {
        emptyRow(body, 6, "Cuando la cámara detecte un ingreso, el registro aparecerá aquí automáticamente");
      } else {
        body.replaceChildren(...logs.map(auditRow));
      }
      $("audit-updated").textContent =
        `Actualizado: ${new Date().toLocaleTimeString("es-PE")}`;
    } catch (error) {
      emptyRow(body, 6, `No se pudo cargar: ${error.message}`);
    }
  }

  async function refreshAll() {
    await Promise.all([checkHealth(), loadStats(), loadAudit()]);
  }

  async function clearHistory() {
    const ok = await confirmDialog(
      "Limpiar historial",
      "Se borrarán todos los registros de asistencia y los contadores " +
      "volverán a cero. Esta acción no se puede deshacer.",
      "Sí, limpiar historial",
    );
    if (!ok) return;
    try {
      const result = await api("/api/access-logs", { method: "DELETE" });
      toast(`Historial limpiado (${result.deleted} registros)`);
      await refreshAll();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function applyAutoRefresh() {
    clearInterval(state.timer);
    if ($("auto-refresh").checked) {
      state.timer = setInterval(refreshAll, REFRESH_INTERVAL_MS);
    }
  }

  // ---------------------------------------------------------------
  // Arranque
  // ---------------------------------------------------------------
  function init() {
    $("tab-audit").addEventListener("click", () => selectMainTab("audit"));
    $("tab-students").addEventListener("click",
      () => selectMainTab("students"));

    $("open-enroll").addEventListener("click", openEnrollModal);
    $("enroll-close").addEventListener("click", closeEnrollModal);
    $("enroll-cancel").addEventListener("click", closeEnrollModal);
    $("enroll-modal").addEventListener("close", resetEnrollForm);
    $("enroll-form").addEventListener("submit", submitEnrollment);
    $("cam-toggle").addEventListener("click", toggleCamera);
    $("cam-capture").addEventListener("click", capturePhoto);
    $("photo-clear").addEventListener("click", () => {
      $("photo-file").value = "";
      setPhoto(null);
    });
    setupDropzone();

    $("refresh-btn").addEventListener("click", () => {
      refreshAll();
      loadStudents();
    });
    $("audit-filter").addEventListener("change", loadAudit);
    $("clear-btn").addEventListener("click", clearHistory);
    $("auto-refresh").addEventListener("change", applyAutoRefresh);
    window.addEventListener("beforeunload", stopCamera);

    refreshAll();
    loadStudents();
    applyAutoRefresh();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
