import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth";
import { useProject } from "../project";
import Logo from "./Logo";

const link = ({ isActive }) =>
  `flex min-h-11 items-center rounded-lg px-3.5 text-sm font-semibold no-underline ${
    isActive ? "bg-soft text-primary-ink" : "text-muted hover:text-ink"
  }`;

export default function Shell() {
  const { me, signOut } = useAuth();
  const { projects, project, choose } = useProject();
  return (
    <div className="min-h-screen">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface px-4 py-3 sm:px-8">
        <Logo />
        <nav aria-label="Main" className="flex flex-wrap items-center gap-1">
          {me?.role !== "guest" && (
            <NavLink to="/label" className={link}>
              Label
            </NavLink>
          )}
          <NavLink to="/dashboard" className={link}>
            Dashboard
          </NavLink>
          <NavLink to="/settings" className={link}>
            Settings
          </NavLink>
          <button
            type="button"
            onClick={signOut}
            className="min-h-11 rounded-lg px-3.5 text-sm font-semibold text-muted hover:text-ink"
          >
            Sign out
          </button>
        </nav>
      </header>
      {projects?.length > 1 && (
        <div className="border-b border-border px-4 py-2 sm:px-8">
          <label className="flex items-center gap-2 text-sm text-muted">
            Project
            <select
              className="h-9 rounded-lg border border-border bg-input px-2 text-ink"
              value={project?.id ?? ""}
              onChange={(e) => choose(Number(e.target.value))}
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <main className="mx-auto box-border flex max-w-[1240px] flex-col gap-5 px-4 py-6 sm:px-8">
        <Outlet />
      </main>
      <footer className="px-4 pb-6 text-center text-[13px] text-muted sm:px-8">
        Signed in as {me?.email} · {me?.role}
      </footer>
    </div>
  );
}
