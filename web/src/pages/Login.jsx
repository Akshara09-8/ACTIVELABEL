import { useState } from "react";
import { DEV_SIGN_IN, useAuth } from "../auth";
import Logo from "../components/Logo";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";

const DOTS = [
  ["bg-uncertainty", "Uncertainty sampling"],
  ["bg-diversity", "Diversity sampling"],
  ["bg-random", "Random baseline"],
];

export default function Login() {
  const { signInDev, sendMagicLink, signInGitHub } = useAuth();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState(null);

  async function submit(e) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (DEV_SIGN_IN) await signInDev(email.trim());
      else {
        await sendMagicLink(email.trim());
        setSent(true);
      }
    } catch (err) {
      setError(err.message || "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-wrap">
      <section className="box-border flex min-w-0 flex-[1_1_480px] flex-col justify-between gap-10 bg-[#141B2B] p-6 sm:p-16">
        <Logo size={32} />
        <div className="flex max-w-[520px] flex-col gap-5">
          <p className="m-0 text-[13px] font-semibold uppercase tracking-[0.08em] text-primary-ink">
            Active learning for behaviour annotation
          </p>
          <h1 className="m-0 font-display text-3xl font-bold leading-tight sm:text-[44px]">
            If an expert can only label 5% of the clips, which 5% should they label?
          </h1>
          <p className="m-0 text-[17px] text-muted">
            The model picks the clips it is least sure about. You label them, it retrains, and the
            dashboard shows how fast accuracy climbs compared with random picking.
          </p>
        </div>
        <ul className="m-0 flex list-none flex-col gap-3 p-0 text-muted">
          {DOTS.map(([c, t]) => (
            <li key={t} className="flex items-center gap-2.5">
              <span className={`h-2 w-2 rounded-full ${c}`} aria-hidden="true" />
              {t}
            </li>
          ))}
        </ul>
      </section>

      <section className="box-border flex min-w-0 flex-[1_1_420px] items-center justify-center px-4 py-12 sm:px-8">
        <form
          onSubmit={submit}
          className="box-border flex w-full max-w-[380px] flex-col gap-5 rounded-2xl border border-border bg-surface p-6 sm:p-8"
        >
          <div>
            <h2 className="m-0 mb-1 font-display text-[26px]">Sign in</h2>
            <p className="m-0 text-muted">
              {DEV_SIGN_IN
                ? "Local development: enter any email to sign in."
                : "We'll email you a one-time link. No password needed."}
            </p>
          </div>
          {sent ? (
            <p role="status" className="m-0 rounded-[10px] bg-soft px-3 py-3 text-ink">
              Check your inbox: a sign-in link is on its way to <strong>{email}</strong>.
            </p>
          ) : (
            <>
              <Field id="email" label="Email">
                <input
                  id="email"
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className={inputClass}
                />
              </Field>
              {error && <ErrorNote>{error}</ErrorNote>}
              <Button type="submit" variant="primary" disabled={busy || !email}>
                {busy ? "Signing in…" : DEV_SIGN_IN ? "Sign in" : "Send magic link"}
              </Button>
              {!DEV_SIGN_IN && (
                <>
                  <div className="flex items-center gap-3 text-[13px] text-muted">
                    <span className="h-px flex-1 bg-border" />
                    or
                    <span className="h-px flex-1 bg-border" />
                  </div>
                  <Button onClick={signInGitHub}>Continue with GitHub</Button>
                </>
              )}
            </>
          )}
          <p className="m-0 text-center text-[13px] text-muted">
            Guests sign in the same way and see the results only.
          </p>
        </form>
      </section>
    </div>
  );
}
