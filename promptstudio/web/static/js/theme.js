/**
 * Accessible dark/light theme management.
 */

const STORAGE_KEY = "promptstudio_theme";

export function initTheme(toggleBtn) {
  const saved = localStorage.getItem(STORAGE_KEY);
  const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const isDark = saved ? saved === "dark" : prefersDark || true;
  applyTheme(isDark, toggleBtn);

  toggleBtn.addEventListener("click", () => {
    const currentlyDark = document.documentElement.classList.contains("dark");
    applyTheme(!currentlyDark, toggleBtn);
  });
}

function applyTheme(isDark, toggleBtn) {
  document.documentElement.classList.toggle("dark", isDark);
  localStorage.setItem(STORAGE_KEY, isDark ? "dark" : "light");
  toggleBtn.textContent = isDark ? "Light Mode" : "Dark Mode";
  toggleBtn.setAttribute("aria-pressed", String(isDark));
}
