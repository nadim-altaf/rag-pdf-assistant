(() => {
  const key = "folio.theme";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  let preference = "system";

  function apply() {
    const dark = preference === "system" ? system.matches : preference === "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }

  function restore(value) {
    preference = value === "dark" || value === "light" ? value : "system";
    apply();
  }

  // Set the palette before the first paint, even when storage is blocked.
  try {
    restore(localStorage.getItem(key));
  } catch {
    apply();
  }
  system.addEventListener("change", apply);

  document.addEventListener("DOMContentLoaded", () => {
    const selector = document.getElementById("theme");
    selector.value = preference;
    selector.addEventListener("change", () => {
      restore(selector.value);
      try {
        if (preference === "system") localStorage.removeItem(key);
        else localStorage.setItem(key, preference);
      } catch {
        // Private browsing can limit this choice to the current tab.
      }
    });
    window.addEventListener("storage", event => {
      if (event.key !== key && event.key !== null) return;
      restore(event.newValue);
      selector.value = preference;
    });
  });
})();
