"use client";
import { forwardRef } from "react";
import clsx from "clsx";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "danger" | "soft";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
}
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { children, variant = "primary", size = "md", loading, className, disabled, ...props }, ref
) {
  return <button ref={ref} disabled={disabled || loading} aria-busy={loading || undefined} className={clsx("desk-button", variant, size, className)} {...props}>
    {loading && <span aria-hidden="true">…</span>}{children}
  </button>;
});
