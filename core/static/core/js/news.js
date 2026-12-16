// Подгрузка ленты новостей: показывает skeleton, затем HTML-фрагмент или блок ошибки.
(function () {
  "use strict";

  const root = document.querySelector("[data-news-root]");
  if (!root) return;

  const loading = root.querySelector("[data-news-loading]");
  const error = root.querySelector("[data-news-error]");
  const content = root.querySelector("[data-news-content]");
  const retry = root.querySelector("[data-news-retry]");
  const TIMEOUT_MS = 15000; // запас поверх серверных таймаутов к API

  function setState(state) {
    loading.hidden = state !== "loading";
    error.hidden = state !== "error";
    content.hidden = state !== "ready";
    root.setAttribute("aria-busy", state === "loading" ? "true" : "false");
  }

  async function load() {
    setState("loading");
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const resp = await fetch(root.dataset.src, {
        headers: { "X-Requested-With": "fetch" },
        signal: controller.signal,
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      // Фрагмент рендерит наш же сервер с автоэкранированием Django
      content.innerHTML = await resp.text();
      setState("ready");
    } catch (e) {
      setState("error");
    } finally {
      clearTimeout(timer);
    }
  }

  retry.addEventListener("click", load);
  load();
})();
