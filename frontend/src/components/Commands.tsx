import { useQuery } from "@tanstack/react-query";
import { Command } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { path, projects } from "../features/projects/api";
import type { Source } from "../lib/contracts";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "./ui/dialog";

export function Commands({ source }: { source: Source }) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const boards = useQuery({ ...projects, enabled: open, subscribed: open });
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setFilter("");
        setOpen(prev => !prev);
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  const entries = [
    ["Search workspace", "/?source=" + source], ["Projects", "/projects?source=" + source],
    ["Saved briefs", "/library?source=" + source], ["Needs input", "/library?view=needs_input&source=" + source],
    ["Watchlists", "/watches?source=" + source], ["Settings", "/settings"],
    ...(boards.data ?? []).filter(p => !p.archived).map(p => ["Project · " + p.name, path(p.id)]),
    ...(boards.data ?? []).filter(p => !p.archived && p.markets.length).map(p => ["Evidence · " + p.name, path(p.id) + "#postings"]),
  ].filter(([label]) => label.toLowerCase().includes(filter.trim().toLowerCase()));
  return <Dialog open={open} onOpenChange={next => { setOpen(next); setFilter(""); }}>
    <DialogTrigger asChild><button className="icon-button" aria-label="Command menu" title="Commands (Ctrl or ⌘ K)"
      aria-keyshortcuts="Control+k Meta+k"><Command size={17} aria-hidden /></button></DialogTrigger>
    <DialogContent>
      <DialogTitle className="dialog-title">Go to</DialogTitle>
      <DialogDescription className="muted dialog-description">Ctrl or ⌘ K · Tab through results, Enter to open.</DialogDescription>
      <div className="stack">
        <input className="control" type="search" aria-label="Filter commands" value={filter}
          placeholder="Search pages and projects" onChange={e => setFilter(e.target.value)} />
        {entries.map(([label, to]) => <Link className="command-link" key={to} to={to}
          onClick={() => setOpen(false)}>{label}</Link>)}
        {!entries.length && <span role="status">No matching commands.</span>}
      </div>
    </DialogContent>
  </Dialog>;
}
