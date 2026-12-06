import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { API_URL, api } from "../api";
import { useAuth } from "../auth";
import { Button, Card, Empty, ErrorNote, Label, Loading } from "../components/ui";
import { useProject } from "../project";

const HINTS = {
  negative: "Critical, unhappy or dismissive",
  neutral: "Factual, no clear feeling either way",
  positive: "Approving, pleased or enthusiastic",
};
const WHY = {
  least_confidence: "Uncertainty · least confidence",
  margin: "Uncertainty · margin",
  entropy: "Uncertainty · entropy",
  kmeans: "Diversity · k-means",
  coreset: "Diversity · core-set",
  hybrid: "Hybrid · uncertain, spread out",
  random: "Random pick",
};

function isTyping(el) {
  return el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT");
}

export default function Labelling() {
  const { token, me } = useAuth();
  const { project, projects } = useProject();
  const [item, setItem] = useState(undefined); // undefined = loading, null = nothing to label
  const [stats, setStats] = useState(null);
  const [media, setMedia] = useState(null);
  const [picked, setPicked] = useState(null);
  const [flagged, setFlagged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);
  const pid = project?.id;
  const loadSeq = useRef(0);

  const load = useCallback(async () => {
    if (!pid) return;
    // Only the newest load may update the page: an older, slower one would bring back a clip
    // that has just been labelled.
    const seq = ++loadSeq.current;
    const current = () => seq === loadSeq.current;
    setError(null);
    try {
      const [s, q] = await Promise.all([
        api(token, `/projects/${pid}/stats`),
        api(token, `/projects/${pid}/queue?n=1`),
      ]);
      if (!current()) return;
      setStats(s);
      const next = q[0] ?? null;
      setItem(next);
      setPicked(null);
      setFlagged(false);
      setMedia(null);
      if (next) {
        // Not awaited: the clip is ready to label as soon as it is shown, so keys pressed while
        // its preview link is still loading are not dropped.
        api(token, `/projects/${pid}/clips/${next.clip_id}/media`)
          .then((m) => current() && setMedia(m))
          .catch(() => current() && setMedia({ url: null, reason: "preview unavailable" }));
      }
    } catch (e) {
      if (!current()) return;
      setError(e.message);
      setItem(null);
    }
  }, [pid, token]);

  useEffect(() => {
    load();
  }, [load]);

  const submit = useCallback(async () => {
    if (!item || picked === null || busy) return;
    setBusy(true);
    setNotice(null);
    try {
      const res = await api(token, `/projects/${pid}/labels`, {
        method: "POST",
        body: { clip_id: item.clip_id, value: picked, flagged },
      });
      if (res.next_round)
        setNotice(`Batch finished. The model retrained and picked a new batch (round ${res.next_round}).`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [item, picked, flagged, busy, token, pid, load]);

  const skip = useCallback(async () => {
    if (!item || busy) return;
    setBusy(true);
    setNotice(null);
    try {
      const res = await api(token, `/projects/${pid}/queue/${item.queue_item_id}/skip`, { method: "POST" });
      if (res.next_round) setNotice(`Batch finished. Round ${res.next_round} is ready.`);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [item, busy, token, pid, load]);

  // keyboard: 1..n pick a label, Enter submits, S skips
  const keys = useRef({});
  keys.current = { submit, skip, n: project?.label_set.length ?? 0 };
  useEffect(() => {
    function onKey(e) {
      if (isTyping(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      const { n } = keys.current;
      const d = Number(e.key);
      if (Number.isInteger(d) && d >= 1 && d <= n) {
        setPicked(d - 1);
        e.preventDefault();
      } else if (e.key === "Enter") {
        keys.current.submit();
        e.preventDefault();
      } else if (e.key === "s" || e.key === "S") {
        keys.current.skip();
        e.preventDefault();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (projects && !project)
    return <Empty title="No projects yet">An admin needs to create a project and invite you to it.</Empty>;
  if (me?.role === "guest")
    return (
      <Empty title="Guests can view results only" action={<Link className="text-primary-ink" to="/dashboard">Open the dashboard</Link>}>
        Ask an admin to make you an annotator if you should be labelling.
      </Empty>
    );
  if (item === undefined || !project) return <Loading what="Fetching your next clip" />;

  if (!item) {
    if (error) return <ErrorNote>{error}</ErrorNote>;
    if (!stats?.round)
      return (
        <Empty
          title="No batch to label yet"
          action={me?.role === "admin" && <Link className="text-primary-ink" to="/settings">Start the first round in Settings</Link>}
        >
          The model picks clips once an admin starts the first round.
        </Empty>
      );
    if (stats.budget_reached)
      return (
        <Empty title="Label budget reached" action={<Link className="text-primary-ink" to="/dashboard">See the results</Link>}>
          {stats.n_labelled} of the {stats.budget_target} labels in the budget are done. Thank you!
        </Empty>
      );
    return (
      <Empty title="Every clip in this batch is taken" action={<Button onClick={load}>Check again</Button>}>
        Other annotators are labelling the rest of round {stats.round}. A new batch starts when they finish.
      </Empty>
    );
  }

  const done = stats?.batch_done ?? 0;
  const size = stats?.batch_size || 1;
  const position = Math.min(done + 1, size);
  const mediaUrl = media?.url ? (media.url.startsWith("/") ? API_URL + media.url : media.url) : null;

  return (
    <div className="flex flex-wrap gap-6">
      <section className="flex min-w-0 flex-[999_1_560px] flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="m-0 font-display text-2xl" data-testid="clip-heading">
            Round {item.round} · clip {position} of {size}
          </h1>
          <span className="text-sm text-muted">Project: {project.name}</span>
        </div>
        <div
          className="h-1.5 rounded-full bg-border"
          role="progressbar"
          aria-label="Batch progress"
          aria-valuemin={0}
          aria-valuemax={size}
          aria-valuenow={done}
        >
          <div className="h-1.5 rounded-full bg-primary" style={{ width: `${(100 * done) / size}%` }} />
        </div>
        {notice && (
          <p role="status" className="m-0 rounded-[10px] border border-good/40 bg-good/10 px-3 py-2 text-sm" data-testid="notice">
            {notice}
          </p>
        )}
        <div className="relative flex aspect-video items-center justify-center overflow-hidden rounded-[14px] bg-[#05080D]">
          {mediaUrl ? (
            mediaUrl.match(/\.(mp4|webm|mov)(\?|$)/i) ? (
              <video src={mediaUrl} controls className="h-full w-full" aria-label={`Clip ${item.clip_key}`} />
            ) : (
              <img src={mediaUrl} alt={`Clip ${item.clip_key}`} className="h-full w-full object-contain" />
            )
          ) : (
            <div className="flex flex-col items-center gap-2 px-6 text-center text-[#C9D1DB]" data-testid="media-placeholder">
              <span className="text-sm">Clip {item.clip_key}</span>
              <span className="text-[13px] text-muted">{media?.reason ?? "Loading preview…"}</span>
            </div>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={skip} disabled={busy}>
            Skip (S)
          </Button>
          <Button
            onClick={() => setFlagged((f) => !f)}
            aria-pressed={flagged}
            className={flagged ? "border-warn text-warn" : ""}
          >
            {flagged ? "Flagged as unclear" : "Flag as unclear"}
          </Button>
        </div>
      </section>

      <aside className="flex min-w-0 flex-[1_1_320px] flex-col gap-4">
        <Card className="flex flex-col gap-2">
          <Label>Why this clip?</Label>
          <span className="self-start rounded-full bg-soft px-2.5 py-1 text-[13px] font-semibold text-primary-ink">
            {WHY[item.strategy] ?? item.strategy}
          </span>
          <span className="text-sm text-muted">
            {item.score != null
              ? `The model's uncertainty score is ${item.score.toFixed(2)}, among the highest in the pool.`
              : "Picked to cover parts of the data the model has not seen yet."}
          </span>
        </Card>
        <Card className="flex flex-col gap-2.5">
          <Label>What sentiment does the speaker show?</Label>
          <div role="radiogroup" aria-label="Label" className="flex flex-col gap-2.5">
            {project.label_set.map((name, i) => {
              const on = picked === i;
              return (
                <button
                  key={name}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  onClick={() => setPicked(i)}
                  className={`flex min-h-14 items-center gap-3 rounded-[10px] px-3 py-2 text-left ${
                    on ? "border-2 border-primary bg-soft" : "border border-border bg-surface hover:bg-raised"
                  }`}
                >
                  <span
                    className={`flex h-7 w-7 flex-none items-center justify-center rounded-[7px] text-[13px] font-semibold ${
                      on ? "bg-primary text-on-primary" : "bg-bg text-muted"
                    }`}
                  >
                    {i + 1}
                  </span>
                  <span className="flex flex-col">
                    <span className="font-semibold capitalize">{name}</span>
                    {HINTS[name] && <span className="text-[13px] text-muted">{HINTS[name]}</span>}
                  </span>
                </button>
              );
            })}
          </div>
          {error && <ErrorNote>{error}</ErrorNote>}
          <Button variant="primary" className="mt-1.5 min-h-12" onClick={submit} disabled={picked === null || busy}>
            Submit and next (Enter)
          </Button>
        </Card>
        <p className="m-0 text-[13px] text-muted">
          Keys 1–{project.label_set.length} pick a label · Enter submits · S skips
        </p>
      </aside>
    </div>
  );
}
