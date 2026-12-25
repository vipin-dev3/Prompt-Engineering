/**
 * Accessible dark/light theme management (dark theme first).
 */

const STORAGE_KEY = "promptstudio_theme";

export function initTheme(toggleBtn) {
  const saved = localStorage.getItem(STORAGE_KEY);
  const isDark = saved ? saved === "dark" : true;
  applyTheme(isDark, toggleBtn);

  toggleBtn.addEventListener("click", () => {
    const currentlyDark = document.documentElement.classList.contains("dark");
    applyTheme(!currentlyDark, toggleBtn);
  });
}

export function toggleTheme(toggleBtn) {
  const currentlyDark = document.documentElement.classList.contains("dark");
  applyTheme(!currentlyDark, toggleBtn);
}

function applyTheme(isDark, toggleBtn) {
  document.documentElement.classList.toggle("dark", isDark);
  localStorage.setItem(STORAGE_KEY, isDark ? "dark" : "light");
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute("content", isDark ? "#0B0D10" : "#F6F7F9");
  }
  const nextLabel = isDark ? "Switch to light mode" : "Switch to dark mode";
  toggleBtn.setAttribute("aria-label", nextLabel);
  toggleBtn.setAttribute("title", nextLabel);
  toggleBtn.setAttribute("aria-pressed", String(isDark));
}
