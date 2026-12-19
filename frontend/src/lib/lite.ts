// Lite mode: flat, light pages for slow connections and cheap phones. On by itself when the
// browser reports data-saver or a 2G link; the person can switch it either way.
import { useEffect, useState } from "react";

const KEY = "campus.lite";

function auto(): boolean {
  const c = (navigator as unknown as { connection?: { saveData?: boolean; effectiveType?: string } }).connection;
  return !!c && (c.saveData === true || ["slow-2g", "2g"].includes(c.effectiveType ?? ""));
}

export const isLite = () => {
  const v = localStorage.getItem(KEY);
  return v === null ? auto() : v === "1";
};

export function applyLite() {
  document.documentElement.toggleAttribute("data-lite", isLite());
}

export function useLite() {
  const [lite, set] = useState(isLite);
  useEffect(applyLite, [lite]);
  return [
    lite,
    (v: boolean) => {
      localStorage.setItem(KEY, v ? "1" : "0");
      set(v);
    },
  ] as const;
}
