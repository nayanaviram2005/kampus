import { useEffect, useRef, useState } from "react";

type Pending = { question: string; initial: string; resolve: (v: string | null) => void };
let show: ((p: Pending) => void) | null = null;

/** An in-app replacement for window.prompt: resolves with the text, or null if cancelled. */
export function askText(question: string, initial = ""): Promise<string | null> {
  return new Promise((resolve) => {
    if (!show) { resolve(null); return; }
    show({ question, initial, resolve });
  });
}

/** Mount once near the root; it draws the dialog for askText(). */
export function AskHost() {
  const [p, setP] = useState<Pending | null>(null);
  const [text, setText] = useState("");
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    show = (next) => { setText(next.initial); setP(next); };
    return () => { show = null; };
  }, []);
  useEffect(() => { if (p) box.current?.focus(); }, [p]);
  if (!p) return null;
  const done = (v: string | null) => { p.resolve(v); setP(null); };
  return (
    <div className="ask" role="dialog" aria-modal="true" aria-label={p.question} onKeyDown={(e) => e.key === "Escape" && done(null)}>
      <form className="card ask__box" onSubmit={(e) => { e.preventDefault(); done(text); }}>
        <p>{p.question}</p>
        <input ref={box} className="input" aria-label="Your answer" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="row">
          <button type="button" className="btn btn--ghost" onClick={() => done(null)}>Cancel</button>
          <button type="submit" className="btn btn--primary">OK</button>
        </div>
      </form>
    </div>
  );
}
