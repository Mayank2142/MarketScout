import { AlertCircle, Info, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  const Icon = error ? AlertCircle : Info;
  return <div className={`notice${error ? " notice-error" : ""}`} role={error ? "alert" : "status"}>
    <Icon size={18} aria-hidden="true" />
    <div>{children}</div>
  </div>;
}

export function Loading({ label }: { label: string }) {
  return <div role="status" className="loading">
    <LoaderCircle size={18} className="spinner" aria-hidden="true" />
    <span>{label}</span>
  </div>;
}
