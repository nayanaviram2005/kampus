import { useState, type ChangeEvent } from "react";
import { ApiError } from "../lib/api";
import { useToast } from "./ui";

export const msg = (e: unknown) => (e instanceof ApiError ? (e.status === 0 ? "You are offline." : e.message) : String(e));

/** Run an action with a busy flag and a toast for success or the server's reason for refusing. */
export function useDo() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function run<T>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(ok);
      return r;
    } catch (e) {
      toast(msg(e), true);
    } finally {
      setBusy(false);
    }
  }
  return { busy, run };
}

export const readFile = (e: ChangeEvent<HTMLInputElement>) =>
  new Promise<string>((res) => {
    const f = e.target.files?.[0];
    if (!f) return res("");
    const r = new FileReader();
    r.onload = () => res(String(r.result));
    r.readAsText(f);
    e.target.value = "";
  });

// Local calendar dates (not UTC): in India the UTC date is still "yesterday" until 5:30 am.
const localIso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const todayIso = () => localIso(new Date());
export const plusDays = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return localIso(d);
};
