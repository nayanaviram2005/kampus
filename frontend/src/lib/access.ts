// Display settings kept on this device: bigger text, stronger contrast, less motion.
import { useEffect, useState } from "react";

const KEY = "campus.access";
export type Access = { large: boolean; contrast: boolean; still: boolean };
const OFF: Access = { large: false, contrast: false, still: false };

export function readAccess(): Access {
  try {
    return { ...OFF, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return OFF;
  }
}

export function applyAccess(a: Access = readAccess()) {
  const h = document.documentElement;
  h.toggleAttribute("data-large", a.large);
  h.toggleAttribute("data-contrast", a.contrast);
  h.toggleAttribute("data-still", a.still);
}

export function useAccess() {
  const [a, set] = useState(readAccess);
  useEffect(() => applyAccess(a), [a]);
  return [
    a,
    (patch: Partial<Access>) => {
      const next = { ...a, ...patch };
      localStorage.setItem(KEY, JSON.stringify(next));
      set(next);
    },
  ] as const;
}
