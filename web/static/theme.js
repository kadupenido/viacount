(() => {
  const STORAGE_KEY = "viacount-theme";

  function prefersDark() {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  function getStored() {
    try {
      const v = localStorage.getItem(STORAGE_KEY);
      if (v === "light" || v === "dark") return v;
    } catch {
      /* private mode */
    }
    return null;
  }

  function apply(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.style.colorScheme = theme;
    const toggles = document.querySelectorAll("[data-theme-toggle]");
    toggles.forEach((btn) => {
      const next = theme === "dark" ? "light" : "dark";
      btn.setAttribute("aria-label", theme === "dark" ? "Ativar tema claro" : "Ativar tema escuro");
      btn.setAttribute("title", theme === "dark" ? "Tema claro" : "Tema escuro");
      btn.dataset.nextTheme = next;
      const iconSun = btn.querySelector(".icon-theme-sun");
      const iconMoon = btn.querySelector(".icon-theme-moon");
      if (iconSun) iconSun.hidden = theme !== "dark";
      if (iconMoon) iconMoon.hidden = theme !== "light";
    });
    window.dispatchEvent(new CustomEvent("viacount-theme", { detail: { theme } }));
  }

  function setTheme(theme, persist) {
    apply(theme);
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, theme);
      } catch {
        /* ignore */
      }
    }
  }

  const initial = getStored() ?? (prefersDark() ? "dark" : "light");
  apply(initial);

  document.addEventListener("DOMContentLoaded", () => {
    apply(getStored() ?? initial);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const current = document.documentElement.getAttribute("data-theme") || "dark";
        const next = current === "dark" ? "light" : "dark";
        setTheme(next, true);
      });
    });
  });
})();