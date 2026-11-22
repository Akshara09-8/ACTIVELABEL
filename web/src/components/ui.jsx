// Small building blocks in the Midnight Focus scheme.
export function Button({ variant = "secondary", className = "", ...props }) {
  const base =
    "inline-flex min-h-11 items-center justify-center gap-2 rounded-[10px] px-4 font-semibold transition disabled:cursor-not-allowed disabled:opacity-50";
  const styles = {
    primary: "bg-primary text-on-primary hover:brightness-110",
    secondary: "border border-border bg-surface text-ink hover:bg-raised",
    ghost: "text-muted hover:bg-soft hover:text-ink",
  };
  return <button type="button" className={`${base} ${styles[variant]} ${className}`} {...props} />;
}

export function Card({ className = "", ...props }) {
  return <section className={`rounded-[14px] border border-border bg-surface p-5 ${className}`} {...props} />;
}

export function Label({ children }) {
  return <span className="text-[13px] font-semibold text-muted">{children}</span>;
}

export function Loading({ what = "Loading" }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 py-16 text-muted">
      <span
        className="h-4 w-4 animate-spin rounded-full border-2 border-border border-t-primary"
        aria-hidden="true"
      />
      {what}…
    </div>
  );
}

export function Empty({ title, children, action }) {
  return (
    <Card className="flex flex-col items-start gap-3 py-10" data-testid="empty-state">
      <h2 className="m-0 font-display text-xl font-bold">{title}</h2>
      <div className="max-w-prose text-muted">{children}</div>
      {action}
    </Card>
  );
}

export function ErrorNote({ children }) {
  return (
    <p role="alert" className="m-0 rounded-[10px] border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-ink">
      {children}
    </p>
  );
}

export function Field({ id, label, hint, children }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      {children}
      {hint && <span className="text-[13px] text-muted">{hint}</span>}
    </div>
  );
}

export const inputClass =
  "h-11 w-full box-border rounded-[10px] border border-border bg-input px-3 text-ink placeholder:text-muted";
