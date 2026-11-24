// Punto de entrada del dashboard (esqueleto).
(() => {
  "use strict";

  const { API_BASE_URL } = window.BIOACCESS_CONFIG;

  async function checkHealth() {
    const badge = document.getElementById("api-status");
    try {
      const response = await fetch(`${API_BASE_URL}/api/health`);
      const data = await response.json();
      const ok = data.status === "ok";
      badge.textContent = ok ? "API: OK" : "API: degradada (MongoDB)";
      badge.className = `badge ${ok ? "badge--ok" : "badge--error"}`;
    } catch (error) {
      badge.textContent = "API: sin conexion";
      badge.className = "badge badge--error";
    }
  }

  // TODO(iteracion-3): renderizar /api/access-logs y formulario /enroll.
  document.addEventListener("DOMContentLoaded", checkHealth);
})();
