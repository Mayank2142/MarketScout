import { useQuery } from "@tanstack/react-query";
import { ChevronDown, MapPin } from "lucide-react";
import { useState } from "react";
import { z } from "zod/mini";
import { scoutJson } from "../../lib/api";

const schema = z.object({
  groups: z.record(z.string(), z.array(z.string())),
  titles: z.record(z.string(), z.string()),
  locations: z.array(z.string()),
});

type Props = { disabled: boolean; onSelect: (request: string) => void };

export function IndiaRoles({ disabled, onSelect }: Props) {
  const [open, setOpen] = useState(false);
  const [city, setCity] = useState("Bengaluru");
  const [useInr, setUseInr] = useState(true);
  const [category, setCategory] = useState("");
  const [filter, setFilter] = useState("");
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
    .filter((role) => matching.has(role));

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
            <select className="control" value={city} onChange={(e) => setCity(e.target.value)}>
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
        <label className="field">Filter roles
          <input type="search" className="control" placeholder="Try developer, finance or product"
            value={filter} onChange={(e) => setFilter(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} />
        </label>
        <label className="checkbox-row">
          <input type="checkbox" checked={useInr} onChange={(e) => setUseInr(e.target.checked)} />
          Use INR for this search instead of my default currency
        </label>
        <span role="status">{roles.length
          ? "Select a title to fill your hiring request (" + roles.length + ")"
          : "No matching titles. Try another category or a shorter keyword."}</span>
        <div className="india-results" key={category + filter}>
          {roles.map((role) => <button key={role} type="button" className="example-button"
            onClick={() => {
              const market = city === "India" ? "India" : city + ", India";
              onSelect(role + ", " + market + (useInr ? ", INR" : ""));
              setOpen(false);
            }}>{role}</button>)}
        </div>
      </fieldset>}
    </div>
  </div>;
}
