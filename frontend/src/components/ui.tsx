// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

import type { ReactNode, ButtonHTMLAttributes } from "react";

export function Button({
  variant = "primary",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" }) {
  const styles = {
    primary: "bg-brand text-surface hover:bg-identity-gold",
    secondary: "bg-functional-gold text-surface hover:bg-identity-gold",
    danger: "bg-danger text-white hover:opacity-90",
  }[variant];
  return (
    <button
      className={`rounded px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}
      {...props}
    />
  );
}

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="rounded border border-rule bg-panel p-4">
      {title ? <h2 className="mb-2 text-lg font-semibold">{title}</h2> : null}
      {children}
    </section>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-2 text-sm">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-functional-gold border-t-identity-gold" />
      {label}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded border border-danger bg-danger/15 p-3 text-sm text-danger">
      {message}
    </div>
  );
}

export function EmptyState({ message }: { message: string }) {
  return <p className="py-6 text-center text-sm text-gold-text">{message}</p>;
}

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: string }) {
  const tones: Record<string, string> = {
    slate: "bg-functional-gold text-surface",
    green: "bg-success text-surface",
    amber: "bg-gold-text text-surface",
    red: "bg-danger text-white",
    blue: "bg-info text-white",
  };
  return (
    <span className={`rounded px-1.5 py-0.5 text-xs ${tones[tone] ?? tones.slate}`}>
      {children}
    </span>
  );
}
