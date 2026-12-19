import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/app.css";
import "./styles/zine.css";
import { applyAccess } from "./lib/access";
import { applyLite } from "./lib/lite";
import { applyLook } from "./lib/look";

applyLite();
applyLook();
applyAccess();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  navigator.serviceWorker.register("/sw.js").catch(() => {
    /* offline support is optional; the app works without it */
  });
}
