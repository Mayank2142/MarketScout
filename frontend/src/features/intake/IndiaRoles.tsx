import { useDraft } from "../../lib/drafts";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, MapPin } from "lucide-react";
import { useState } from "react";
import { z } from "zod/mini";
import { scoutJson } from "../../lib/api";

const schema = z.object({
  groups: z.record(z.string(), z.array(z.string())),
  titles: z.record(z.string(), z.string()),
  locations: z.array(z.string()),
  states: z.record(z.string(), z.string()),
  metros: z.record(z.string(), z.array(z.string())),
  skills: z.record(z.string(), z.array(z.string())),
});

type Props = { disabled: boolean; onSelect: (request: string) => void };

export function IndiaRoles({ disabled, onSelect }: Props) {
  const [open, setOpen] = useState(false);
  const [city, setCity] = useDraft("india-city", "Bengaluru");
  const [shortlist, setShortlist] = useDraft<string[]>("india-list", []);
  const [recent, setRecent] = useDraft<string[]>("india-recent", []);
  const [mode, setMode] = useDraft("india-mode", "");
  const [level, setLevel] = useDraft("india-level", "");
  const [days, setDays] = useDraft("india-days", "");
  const [useInr, setUseInr] = useDraft("india-inr", true);
  const [category, setCategory] = useDraft("india-category", "");
  const [filter, setFilter] = useDraft("india-filter", "");
  const catalog = useQuery({
    queryKey: ["india-catalog"],
    queryFn: ({ signal }) => scoutJson("/india-catalog", schema, { signal }),
    enabled: open,
    staleTime: Infinity,
  });
  const groups = catalog.data?.groups ?? {};
  const keyword = filter.trim().toLowerCase().replace(/[-\s]+/g, " ");
  const matching = new Set(Object.entries(catalog.data?.titles ?? {})
    .filter(([alias]) => alias.includes(keyword)).map(([, title]) => title));
  const roles = (category ? groups[category] ?? [] : Object.values(groups).flat())
    .filter((role) => matching.has(role) ||
      catalog.data?.skills[role]?.some(skill => skill.toLowerCase().includes(keyword)));

  function choose(role: string) {
    const market = city === "India" ? "India" : city + ", India";
    const request = [[level, role].filter(Boolean).join(" "), market, mode,
      days && "past " + days + " days", useInr && "INR"].filter(Boolean).join(", ");
    setRecent([request, ...recent.filter(value => value !== request)].slice(0, 3));
    onSelect(request);
    setOpen(false);
  }

  return <div className="india-picker">
    <button type="button" className="india-toggle" disabled={disabled}
      aria-expanded={open} aria-controls="india-catalog" onClick={() => setOpen(!open)}>
      <MapPin size={16} aria-hidden="true" /> Browse India roles
      <ChevronDown size={16} aria-hidden="true" />
    </button>
    <div id="india-catalog" hidden={!open}>
      {catalog.isPending && <span role="status">Loading roles…</span>}
      {catalog.isError && <button type="button" className="text-link" onClick={() => catalog.refetch()}>
        Couldn’t load roles. Try again
      </button>}
      {catalog.data && <fieldset className="india-options" disabled={disabled}>
        <legend className="sr-only">India search options</legend>
        <div className="india-fields">
          <label className="field">Location in India
            <select className="control" value={city} onChange={(e) => { setCity(e.target.value); if (e.target.value === "India") setShortlist([]); }}>
              {catalog.data.locations.map((location) => <option key={location} value={location}>
                {location === "India" ? "All India" : location}
              </option>)}
            </select>
          </label>
          <label className="field">Category
            <select className="control" value={category} onChange={(e) => {
              setCategory(e.target.value);
              setFilter("");
            }}>
              <option value="">All categories</option>
              {Object.keys(groups).map((group) => <option key={group}>{group}</option>)}
            </select>
          </label>
        </div>
        {catalog.data.metros[city] && <p>Metro coverage · {catalog.data.metros[city].join(", ")}. Choose a single city for a narrower search.</p>}
        {catalog.data.states[city] && <small>{city} · {catalog.data.states[city]}</small>}
        {city === "India" && mode === "remote only" && <p>Requires explicit nationwide remote eligibility.</p>}
        <div className="shortlist">
          {city === "India" ? "Nationwide search · city shortlist cleared." : <>
            <button type="button" className="example-button" disabled={shortlist.includes(city) || shortlist.length >= 3}
              onClick={() => setShortlist([...shortlist, city])}>Shortlist city ({shortlist.length}/3)</button>
            {shortlist.map(value => <span key={value}>
              <button type="button" className="skill-chip" aria-pressed={value === city} onClick={() => setCity(value)}>{value}</button>
              <button type="button" aria-label={"Remove " + value} onClick={() => setShortlist(shortlist.filter(v => v !== value))}>×</button>
            </span>)}
            <small>One city per search. Choose a shortlisted city before picking a role.</small>
          </>}
        </div>
        <div className="india-fields">
          <label className="field">Work mode<select className="control" value={mode} onChange={e => setMode(e.target.value)}>
            <option value="">Any</option>{["remote only", "hybrid", "onsite"].map(v => <option key={v}>{v}</option>)}
          </select></label>
          <label className="field">Seniority<select className="control" value={level} onChange={e => setLevel(e.target.value)}>
            <option value="">Any</option>{["Junior", "Mid", "Senior", "Lead", "Staff", "Principal"].map(v => <option key={v}>{v}</option>)}
          </select></label>
          <label className="field">Search window<select className="control" value={days} onChange={e => setDays(e.target.value)}>
            <option value="">Default</option>{[7, 14, 30, 60, 90].map(v => <option key={v} value={v}>{v} days</option>)}
          </select></label>
        </div>
        {recent.length > 0 && <div className="shortlist">Recent selections
          {recent.map(value => <button className="example-button" type="button" key={value}
            onClick={() => { onSelect(value); setOpen(false); }}>{value}</button>)}
        </div>}
        <label className="field">Filter roles
          <input type="search" className="control" placeholder="Try developer, finance or SQL"
            list="india-roles" autoComplete="off" value={filter} onChange={(e) => setFilter(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (roles.length === 1) choose(roles[0]); } }} />
        </label>
        <datalist id="india-roles">
          {roles.slice(0, 12).map(role => <option key={role} value={role} />)}
        </datalist>
        <label className="checkbox-row">
          <input type="checkbox" checked={useInr} onChange={(e) => setUseInr(e.target.checked)} />
          Use INR for this search instead of my default currency
        </label>
        <span role="status">{roles.length
          ? "Select a title to fill your hiring request (" + roles.length + ")"
          : "No matching titles. Try another category or a shorter keyword."}</span>
        <div className="india-results" key={category + filter}>
          {roles.map((role) => <button key={role} type="button" className="example-button"
            onClick={() => choose(role)}>{role}</button>)}
        </div>
      </fieldset>}
    </div>
  </div>;
}
