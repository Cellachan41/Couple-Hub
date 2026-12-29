"use strict";
/* Applies this device's look before the page is drawn. The choices themselves are in app.js and style.css. */
const look = {
  get(k, d) { try { return localStorage[k] || d; } catch { return d; } },   // private browsing has no storage
  set(k, v) { try { localStorage[k] = v; } catch { /* lasts until the page is closed */ } document.documentElement.dataset[k] = v; look.apply(); },
  dark: matchMedia("(prefers-color-scheme: dark)"),
  apply() {
    const d = document.documentElement.dataset;
    d.look = d.theme === "auto" ? (look.dark.matches ? "dark" : "light") : d.theme;
  },
};
document.documentElement.dataset.theme = look.get("theme", "auto");
document.documentElement.dataset.font = look.get("font", "standard");
look.apply();
look.dark.addEventListener("change", look.apply);
