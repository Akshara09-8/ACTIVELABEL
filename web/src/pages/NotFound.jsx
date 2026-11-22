import { Link } from "react-router-dom";
import Logo from "../components/Logo";

export default function NotFound() {
  return (
    <main className="mx-auto box-border flex min-h-screen max-w-[640px] flex-col justify-center gap-5 px-4 py-12">
      <Logo />
      <p className="m-0 text-[13px] font-semibold uppercase tracking-[0.08em] text-primary-ink">Error 404</p>
      <h1 className="m-0 font-display text-3xl font-bold">This page does not exist</h1>
      <p className="m-0 text-muted">
        The link may be old or mistyped. Everything in ActiveLabel lives on four pages.
      </p>
      <nav aria-label="Pages" className="flex flex-wrap gap-3">
        <Link to="/label" className="flex min-h-11 items-center rounded-[10px] bg-primary px-4 font-semibold text-on-primary no-underline">
          Label clips
        </Link>
        <Link to="/dashboard" className="flex min-h-11 items-center rounded-[10px] border border-border px-4 font-semibold text-ink no-underline">
          Dashboard
        </Link>
        <Link to="/login" className="flex min-h-11 items-center rounded-[10px] border border-border px-4 font-semibold text-ink no-underline">
          Sign in
        </Link>
      </nav>
    </main>
  );
}
