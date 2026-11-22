import { Suspense, lazy, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, Empty, ErrorNote, Label, Loading } from "../components/ui";
import { useProject } from "../project";

const CurveChart = lazy(() => import("../components/CurveChart"));

function Stat({ label, value, sub, testid }) {
  return (
    <Card className="flex min-w-0 flex-[1_1_200px] flex-col gap-1 p-4">
      <Label>{label}</Label>
      <span className="font-display text-[28px] font-bold tabular-nums" data-testid={testid}>
        {value}
      </span>
      {sub && <span className="text-[13px] text-muted">{sub}</span>}
    </Card>
  );
}

export default function Dashboard() {
  const { token } = useAuth();
  const { project, projects } = useProject();
  const [rows, setRows] = useState(null);
  const [stats, setStats] = useState(null);
  const [error, setError] = useState(null);
  const pid = project?.id;

  useEffect(() => {
    if (!pid) return;
    let live = true;
    Promise.all([api(token, `/projects/${pid}/metrics`), api(token, `/projects/${pid}/stats`)])
      .then(([m, s]) => {
        if (!live) return;
        setRows(m);
        setStats(s);
      })
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [pid, token]);

  if (projects && !project) return <Empty title="No projects yet">An admin needs to create a project first.</Empty>;
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!rows || !stats) return <Loading what="Loading results" />;

  const latest = rows[rows.length - 1];
  const prev = rows[rows.length - 2];
  const delta = latest && prev ? latest.macro_f1 - prev.macro_f1 : null;
  const maxCount = Math.max(1, ...Object.values(stats.label_counts));

  return (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="m-0 font-display text-2xl">Results · {project.name}</h1>
        <span className="text-sm text-muted">Strategy: {project.strategy.replace("_", " ")}</span>
      </div>

      <div className="flex flex-wrap gap-4">
        <Stat
          label="Clips labelled"
          value={stats.n_labelled}
          sub={`of a ${stats.budget_target}-clip budget (${project.budget_pct}% of the pool)`}
          testid="stat-labelled"
        />
        <Stat
          label="Macro-F1 now"
          value={latest ? latest.macro_f1.toFixed(3) : "—"}
          sub={delta == null ? "after the first round" : `${delta >= 0 ? "+" : ""}${delta.toFixed(3)} since last round`}
          testid="stat-f1"
        />
        <Stat label="Rounds" value={rows.length} sub="one retrain each" testid="stat-rounds" />
        <Stat
          label="This batch"
          value={stats.round ? `${stats.batch_done} / ${stats.batch_size}` : "—"}
          sub={stats.round ? `round ${stats.round}` : "not started"}
        />
      </div>

      {rows.length === 0 ? (
        <Empty
          title="No rounds yet"
          action={<Link className="text-primary-ink" to="/settings">Start the first round in Settings</Link>}
        >
          The learning curve appears after the model trains for the first time.
        </Empty>
      ) : (
        <div className="flex flex-wrap gap-5">
          <Card className="flex min-w-0 flex-[999_1_560px] flex-col gap-3">
            <div>
              <h2 className="m-0 text-base">Learning curve</h2>
              <p className="m-0 text-[13px] text-muted">
                Scored on a fixed test set after every round. Higher is better.
              </p>
            </div>
            <Suspense fallback={<Loading what="Drawing the chart" />}>
              <CurveChart rows={rows} />
            </Suspense>
            <details>
              <summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-primary-ink">
                Show the numbers
              </summary>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-sm tabular-nums" data-testid="metrics-table">
                  <thead>
                    <tr className="text-left text-muted">
                      <th className="border-b border-border py-2 pr-4 font-semibold">Round</th>
                      <th className="border-b border-border py-2 pr-4 font-semibold">Labelled</th>
                      <th className="border-b border-border py-2 pr-4 font-semibold">Macro-F1</th>
                      <th className="border-b border-border py-2 font-semibold">Accuracy</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.round}>
                        <td className="border-b border-border py-2 pr-4">{r.round}</td>
                        <td className="border-b border-border py-2 pr-4">{r.n_labelled}</td>
                        <td className="border-b border-border py-2 pr-4">{r.macro_f1.toFixed(3)}</td>
                        <td className="border-b border-border py-2">{r.accuracy.toFixed(3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </Card>

          <Card className="flex min-w-0 flex-[1_1_300px] flex-col gap-3">
            <h2 className="m-0 text-base">Labels per class</h2>
            {Object.entries(stats.label_counts).map(([name, n]) => (
              <div key={name} className="flex flex-col gap-1">
                <div className="flex justify-between text-sm">
                  <span className="capitalize">{name}</span>
                  <span className="tabular-nums text-muted">{n}</span>
                </div>
                <div className="h-2 rounded bg-bg">
                  <div className="h-2 rounded bg-primary" style={{ width: `${(100 * n) / maxCount}%` }} />
                </div>
              </div>
            ))}
            <p className="m-0 text-[13px] text-muted">
              Includes the starting seed set. Rare classes are where picking the right clips matters most.
            </p>
            <Link
              to="/label"
              className="mt-auto flex min-h-11 items-center justify-center rounded-[10px] bg-primary font-semibold text-on-primary no-underline"
            >
              Label the next batch
            </Link>
          </Card>
        </div>
      )}
    </>
  );
}
