// Offline outbox. A form submitted with no connection is kept here and replayed later with the
// SAME idempotency key it was given when the person tapped Submit, so if the first attempt did
// reach the server (response lost), the replay returns that result instead of creating a second.
import { useEffect, useState } from "react";
import { ApiError, api, getToken } from "./api";

const KEY = "campus.queue";

export type Queued = { key: string; path: string; body: unknown; label: string; owner: string; at: number };

const read = (): Queued[] => {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
};
const write = (q: Queued[]) => {
  localStorage.setItem(KEY, JSON.stringify(q));
  window.dispatchEvent(new Event("campus-queue"));
};

export const queued = () => read();
export const enqueue = (item: Omit<Queued, "at">) => {
  const q = read();
  if (!q.some((x) => x.key === item.key)) write([...q, { ...item, at: Date.now() }]);
};
export const clearQueue = () => write([]);

export function useQueue() {
  const [items, setItems] = useState<Queued[]>(read);
  useEffect(() => {
    const on = () => setItems(read());
    window.addEventListener("campus-queue", on);
    window.addEventListener("storage", on);
    return () => {
      window.removeEventListener("campus-queue", on);
      window.removeEventListener("storage", on);
    };
  }, []);
  return items;
}

let flushing = false;

/** Try to send everything waiting for this person. Returns what was sent and what was refused. */
export async function flushQueue(owner: string): Promise<{ sent: string[]; refused: { label: string; why: string }[] }> {
  const out = { sent: [] as string[], refused: [] as { label: string; why: string }[] };
  if (flushing || !getToken()) return out;
  flushing = true;
  try {
    for (const item of read().filter((x) => x.owner === owner)) {
      try {
        await api("POST", item.path, item.body, { key: item.key });
        out.sent.push(item.label);
      } catch (e) {
        if (e instanceof ApiError && (e.status === 0 || e.status === 401 || e.status >= 500)) break; // try later
        out.refused.push({ label: item.label, why: e instanceof Error ? e.message : String(e) });
      }
      write(read().filter((x) => x.key !== item.key));
    }
  } finally {
    flushing = false;
  }
  return out;
}
