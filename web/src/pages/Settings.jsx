import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, Card, Empty, ErrorNote, Field, Loading, inputClass } from "../components/ui";
import { useProject } from "../project";

const STRATEGIES = [
  { id: "least_confidence", name: "Uncertainty", detail: "least confidence", hint: "Clips the model is least sure about", dot: "bg-uncertainty" },
  { id: "margin", name: "Uncertainty", detail: "margin", hint: "Top two classes closest together", dot: "bg-uncertainty" },
  { id: "entropy", name: "Uncertainty", detail: "entropy", hint: "Prediction spread across classes", dot: "bg-uncertainty" },
  { id: "kmeans", name: "Diversity", detail: "k-means", hint: "Clips that cover the feature space", dot: "bg-diversity" },
  { id: "coreset", name: "Diversity", detail: "core-set", hint: "Clips farthest from anything labelled", dot: "bg-diversity" },
  { id: "hybrid", name: "Hybrid", detail: "uncertain + spread", hint: "Uncertain clips, spread out", dot: "bg-good" },
  { id: "random", name: "Random", detail: "baseline", hint: "Any unlabelled clip", dot: "bg-random" },
];

export default function Settings() {
  const { token, me } = useAuth();
  const { project, projects, reload } = useProject();
  const [form, setForm] = useState(null);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [invite, setInvite] = useState({ email: "", role: "annotator" });
  const admin = me?.role === "admin";

  useEffect(() => {
    if (project)
      setForm({ strategy: project.strategy, batch_size: project.batch_size, budget_pct: project.budget_pct });
  }, [project]);

  if (projects && !project) return <Empty title="No projects yet">Create one through the API (POST /projects).</Empty>;
  if (!form) return <Loading what="Loading settings" />;

  async function run(label, fn) {
    setBusy(label);
    setError(null);
    setStatus(null);
    try {
      setStatus(await fn());
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  const save = () =>
    run("save", async () => {
      await api(token, `/projects/${project.id}`, { method: "PATCH", body: form });
      await reload();
      return "Settings saved. They apply from the next round.";
    });

  const startRound = () =>
    run("round", async () => {
      const r = await api(token, `/projects/${project.id}/rounds`, { method: "POST" });
      return `Round ${r.round} done in ${r.seconds} s: macro-F1 ${r.macro_f1.toFixed(3)}, ${r.queued} clips queued.`;
    });

  const exportCsv = () =>
    run("export", async () => {
      const text = await api(token, `/projects/${project.id}/labels.csv`);
      const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `project-${project.id}-labels.csv`;
      a.click();
      URL.revokeObjectURL(url);
      return `Exported ${text.trim().split("\n").length - 1} labels.`;
    });

  const sendInvite = (e) => {
    e.preventDefault();
    run("invite", async () => {
      const u = await api(token, `/projects/${project.id}/members`, { method: "POST", body: invite });
      setInvite({ email: "", role: "annotator" });
      return `${u.email} can now sign in as ${u.role}.`;
    });
  };

  return (
    <div className="mx-auto flex w-full max-w-[960px] flex-col gap-5">
      <div>
        <h1 className="m-0 font-display text-2xl">Project settings</h1>
        <p className="m-0 mt-0.5 text-muted">
          {admin ? "Changes apply from the next round." : "Only admins can change these settings."}
        </p>
      </div>

      <Card className="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-4">
        <div className="flex flex-col gap-1">
          <span className="text-sm font-semibold">Project</span>
          <span>{project.name}</span>
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-sm font-semibold">Clips</span>
          <span className="text-muted">
            {project.n_pool.toLocaleString()} to label from · {project.n_test.toLocaleString()} held out for scoring
          </span>
        </div>
      </Card>

      <Card className="flex flex-col gap-3">
        <h2 className="m-0 text-base">Query strategy</h2>
        <div role="radiogroup" aria-label="Query strategy" className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-3">
          {STRATEGIES.map((st) => {
            const on = form.strategy === st.id;
            return (
              <button
                key={st.id}
                type="button"
                role="radio"
                aria-checked={on}
                disabled={!admin}
                onClick={() => setForm({ ...form, strategy: st.id })}
                className={`flex min-h-[76px] flex-col items-start gap-1 rounded-[10px] px-3.5 py-3 text-left disabled:cursor-default ${
                  on ? "border-2 border-primary bg-soft" : "border border-border bg-surface enabled:hover:bg-raised"
                }`}
              >
                <span className="font-semibold">
                  <span className={`mr-2 inline-block h-2.5 w-2.5 rounded-full align-middle ${st.dot}`} aria-hidden="true" />
                  {st.name} <span className="font-normal text-muted">· {st.detail}</span>
                </span>
                <span className="text-[13px] text-muted">{st.hint}</span>
              </button>
            );
          })}
        </div>
      </Card>

      <Card className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
        <Field id="budget" label={`Label budget: ${form.budget_pct}% of pool`} hint={`${Math.round((form.budget_pct / 100) * project.n_pool)} clips`}>
          <input
            id="budget"
            type="range"
            min="1"
            max="20"
            step="1"
            disabled={!admin}
            value={form.budget_pct}
            onChange={(e) => setForm({ ...form, budget_pct: Number(e.target.value) })}
            className="h-11 accent-primary"
          />
        </Field>
        <Field id="batch" label="Batch size per round">
          <input
            id="batch"
            type="number"
            min="1"
            max="500"
            disabled={!admin}
            value={form.batch_size}
            onChange={(e) => setForm({ ...form, batch_size: Number(e.target.value) })}
            className={inputClass}
          />
        </Field>
      </Card>

      {error && <ErrorNote>{error}</ErrorNote>}
      {status && (
        <p role="status" className="m-0 rounded-[10px] border border-good/40 bg-good/10 px-3 py-2 text-sm">
          {status}
        </p>
      )}

      {admin && (
        <>
          <div className="flex flex-wrap gap-3">
            <Button variant="primary" onClick={save} disabled={busy !== null}>
              {busy === "save" ? "Saving…" : "Save settings"}
            </Button>
            <Button onClick={startRound} disabled={busy !== null}>
              {busy === "round" ? "Retraining…" : "Start next round"}
            </Button>
            <Button onClick={exportCsv} disabled={busy !== null}>
              Export labels (CSV)
            </Button>
          </div>

          <Card>
            <form onSubmit={sendInvite} className="flex flex-wrap items-end gap-3">
              <div className="min-w-0 flex-[2_1_240px]">
                <Field id="invite-email" label="Invite someone">
                  <input
                    id="invite-email"
                    type="email"
                    required
                    placeholder="friend@example.com"
                    value={invite.email}
                    onChange={(e) => setInvite({ ...invite, email: e.target.value })}
                    className={inputClass}
                  />
                </Field>
              </div>
              <div className="min-w-0 flex-[1_1_160px]">
                <Field id="invite-role" label="Role">
                  <select
                    id="invite-role"
                    value={invite.role}
                    onChange={(e) => setInvite({ ...invite, role: e.target.value })}
                    className={inputClass}
                  >
                    <option value="annotator">Annotator</option>
                    <option value="guest">Guest (view only)</option>
                    <option value="admin">Admin</option>
                  </select>
                </Field>
              </div>
              <Button type="submit" disabled={busy !== null || !invite.email}>
                Send invite
              </Button>
            </form>
          </Card>
        </>
      )}
    </div>
  );
}
