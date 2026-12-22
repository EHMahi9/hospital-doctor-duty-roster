/* global document, localStorage */
try { document.documentElement.classList.toggle("dark", localStorage.getItem("duty-theme") === "dark"); } catch { /* Storage may be unavailable. */ }
