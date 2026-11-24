// Configuracion del dashboard. Si el frontend se sirve desde FastAPI
// (/dashboard), la API vive en el mismo origen.
window.BIOACCESS_CONFIG = Object.freeze({
  API_BASE_URL: window.location.origin.startsWith("http")
    ? window.location.origin
    : "http://127.0.0.1:8000",
  REFRESH_INTERVAL_MS: 5000,
});
