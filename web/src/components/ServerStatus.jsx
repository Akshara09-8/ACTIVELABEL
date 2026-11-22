// Free hosting puts the API to sleep when idle; the first request can take up to a minute.
// If /health is slow, say so and keep checking until it answers.
import { useEffect, useState } from "react";
import { API_URL } from "../api";

const SLOW_MS = 3000;
const GIVE_UP_MS = 120_000;

async function healthy(timeoutMs) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return (await fetch(`${API_URL}/health`, { signal: ctrl.signal })).ok;
  } catch {
    return false;
  } finally {
    clearTimeout(t);
  }
}

export default function ServerStatus() {
  const [state, setState] = useState("checking"); // checking | up | waking | down

  useEffect(() => {
    let live = true;
    const started = Date.now();
    const slow = setTimeout(() => live && setState((s) => (s === "checking" ? "waking" : s)), SLOW_MS);
    (async () => {
      while (live && Date.now() - started < GIVE_UP_MS) {
        if (await healthy(15_000)) {
          if (live) setState("up");
          return;
        }
        await new Promise((r) => setTimeout(r, 3000));
      }
      if (live) setState("down");
    })();
    return () => {
      live = false;
      clearTimeout(slow);
    };
  }, []);

  if (state === "waking")
    return (
      <div role="status" data-testid="waking-up" className="border-b border-warn/40 bg-warn/10 px-4 py-2 text-center text-sm text-ink">
        Waking up the server… Free hosting sleeps when nobody is using it, so this can take up to a minute.
      </div>
    );
  if (state === "down")
    return (
      <div role="alert" className="border-b border-danger/40 bg-danger/10 px-4 py-2 text-center text-sm text-ink">
        The server is not answering. Please try again in a few minutes.
      </div>
    );
  return null;
}
