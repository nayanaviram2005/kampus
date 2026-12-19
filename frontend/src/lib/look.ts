// Light or dark follows the device setting. The dark theme is the "muted" style: near-black
// with charcoal cards and dim ink tints.
export function applyLook() {
  const mq = window.matchMedia("(prefers-color-scheme: dark)");
  const set = () => document.documentElement.setAttribute("data-scheme", mq.matches ? "dark" : "light");
  set();
  mq.addEventListener("change", set);
}
