import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitFork, ScanSearch, Network } from "lucide-react";
import { useState } from "react";
import { z } from "zod/mini";
import { Loading, Notice } from "../../components/ui/feedback";
import { apiRun, errorMessage, scoutJson } from "../../lib/api";
import type { Source } from "../../lib/contracts";
import "../../styles/signals.css";

const text = z.nullable(z.string());
const labels = z.array(z.string());
const card = z.object({
  id: z.string(), title: z.string(), employer: text, url: text, place: text, date: text,
});
const catalog = z.object({
  title: z.string(), skills: labels, roles: z.array(z.object({
    title: z.string(), score: z.number(), shared: labels, extra: labels,
  })),
});
const edges = z.array(z.object({ a: z.string(), b: z.string(), first: z.number(), second: z.number(), ids: labels }));
const skills = z.array(z.object({ name: z.string(), ids: labels }));
const result = z.object({
  catalog: z.nullable(catalog), snippets: z.number(), cards: z.array(card), checks: labels,
  required: edges, mentions: edges, requirements: skills, vocabulary: skills,
  review: z.array(z.object({
    key: z.string(), kind: z.enum(["role", "pair"]), reason: z.string(),
    ads: z.array(card), skills: labels, choice: text,
  })),
});
type Data = z.infer<typeof result>;

function Postings({ ads }: { ads: Data["cards"] }) {
  return <ul className="sig-posts">{ads.map(ad => <li key={ad.id}>
    <strong>{ad.url?.startsWith("https://") ?
      <a href={ad.url} target="_blank" rel="noopener noreferrer">{ad.title} ↗</a> : ad.title}</strong>
    <small>{[ad.employer, ad.place, ad.date?.slice(0, 10), ad.id].filter(Boolean).join(" · ")}</small>
  </li>)}</ul>;
}

function Related({ data }: { data: Data["catalog"] }) {
  const [index, choose] = useState(0);
  const role = data?.roles[index];
  return <section className="sig-roles">
    <h4><GitFork size={18} aria-hidden /> Related roles</h4>
    {data && role ? <>
      <p>India catalog · {data.title} · {data.skills.join(" / ")}</p>
      <div className="sig-list">{data.roles.map((r, i) =>
        <button key={r.title} type="button" onClick={() => choose(i)} aria-pressed={index === i}>
          <span>{r.title}</span><b>{(r.score * 100).toFixed(1)}%</b>
          <i aria-hidden><i style={{ width: r.score * 100 + "%" }} /></i>
        </button>)}</div>
      <div className="sig-detail" aria-live="polite">
        <strong>{role.title}</strong>
        <p>Shared · {role.shared.join(", ")}</p>
        <p>Additional catalog skills · {role.extra.join(", ") || "None"}</p>
      </div>
      <small>Weighted skill overlap gives rarer catalog skills more weight. These suggestions do not measure demand or establish that roles are interchangeable.</small>
    </> : <p>No catalog overlap available for this role.</p>}
  </section>;
}

function Connections({ data }: { data: Data }) {
  const [required, toggle] = useState(data.requirements.length > 0);
  const [focus, select] = useState("");
  const pairs = required ? data.required : data.mentions;
  const list = required ? data.requirements : data.vocabulary;
  const entry = list.find(item => item.name === focus);
  const shown = pairs.filter(pair => !entry || pair.a === focus || pair.b === focus);
  const action = required ? "require" : "mention";
  return <section>
    <h4><Network size={18} aria-hidden /> Skill connections</h4>
    <p>{data.snippets} postings with text · one count per skill per posting</p>
    <div className="sig-switch">{[true, false].map(mode =>
      <button type="button" key={String(mode)} aria-pressed={mode === required}
        onClick={() => { toggle(mode); select(""); }}>{mode ? "Required" : "All mentions"}</button>)}</div>
    {!required && <p>{!data.requirements.length && "No explicit requirements verified. "}
      Mentions include optional skills and incidental references. They do not establish a requirement.</p>}
    {list.length > 0 && <label className="field">Explore a skill
      <select className="control" value={focus} onChange={e => select(e.target.value)}>
        <option value="">All skills ({list.length})</option>
        {list.map(s => <option key={s.name} value={s.name}>{s.name} · {s.ids.length}</option>)}
      </select></label>}
    {!focus && !pairs.length && list.length > 0 && <div className="sig-singles">
      {list.slice(0, 5).map(item => <button key={item.name} type="button" onClick={() => select(item.name)}>
        <span>{item.name}</span>
        <span className="sig-wire" aria-hidden><i style={{width: item.ids.length * 100 / data.snippets + "%"}} /></span>
        <b>{item.ids.length} / {data.snippets}</b>
      </button>)}
    </div>}
    {entry && <details open={!shown.length} key={entry.name}>
      <summary>{entry.ids.length} postings · {entry.name}</summary>
      <Postings ads={data.cards.filter(ad => entry.ids.includes(ad.id))} />
    </details>}
    {!shown.length && <p className="sig-empty">{!list.length ?
      (required ? "No explicit requirements verified. Check All mentions for individual skills." : "No verified skill mentions.") :
      "No supported connections in this selection."}</p>}
    {shown.map(pair => {
      const flip = pair.b === focus;
      const [a, b, base] = flip ? [pair.b, pair.a, pair.second] : [pair.a, pair.b, pair.first];
      const rate = pair.ids.length / base;
      return <details key={JSON.stringify([a, b])}>
        <summary>{a} + {b} · {pair.ids.length} together
          <span className="sig-rate">{(rate * 100).toFixed(0)}%</span>
          <span className="sig-wire" aria-hidden><i style={{width: rate * 100 + "%"}} /></span>
          <small>{pair.ids.length} of {base} postings that {action} {a} also {action} {b}.</small>
        </summary>
        <Postings ads={data.cards.filter(ad => pair.ids.includes(ad.id))} />
      </details>;
    })}
    <small>Up to 24 strongest pairs, with at least 3 supporting postings and 15 snippets in the sample. Association alone cannot explain hiring decisions.</small>
  </section>;
}

export default function Signals({ source, id }: { source: Source; id: string }) {
  const client = useQueryClient();
  const path = apiRun(source, id) + "/signals";
  const queryKey = ["signals", source, id];
  const query = useQuery({ queryKey, gcTime: 0, queryFn: ({ signal }) => scoutJson(path, result, { signal }) });
  const mark = useMutation({
    mutationFn: (body: { key: string; choice: string }) => scoutJson(path + "/review", result, { body }),
    onSuccess: data => {
      if (client.getQueryState(queryKey)) client.setQueryData(queryKey, data);
    }, retry: false,
  });
  if (query.isPending) return <Loading label="Checking saved evidence…" />;
  if (query.isError) return <Notice error>{errorMessage(query.error)}</Notice>;
  const data = query.data;
  return <div className="sig">
    <header><span>Experimental · Local analysis</span><h3>Signal lab</h3>
      {data.checks.map(check => <p key={check}>{check}</p>)}</header>
    <div className="sig-grid"><Related data={data.catalog} /><Connections data={data} /></div>
    <section>
      <h4><ScanSearch size={19} aria-hidden /> Review queue</h4>
      <p aria-live="polite">{data.review.filter(row => row.choice).length} of {data.review.length} reviewed · Up to 12 possible reposts and 12 title matches.
        Your private labels can be changed or cleared. They never alter this brief or train a model.</p>
      {mark.isError && <Notice error>{errorMessage(mark.error)}</Notice>}
      {data.review.map(row => <details key={row.key}>
        <summary>{row.reason} · {row.ads[0].title}{row.choice && <strong> · {row.choice}</strong>}</summary>
        <Postings ads={row.ads} />
        {!!row.skills.length && <p>Catalog skills mentioned · {row.skills.join(", ")}</p>}
        <div className="sig-switch">{[...(row.kind === "pair" ? ["same", "distinct"] : ["relevant", "unrelated"]), "clear"].map(choice =>
          <button type="button" key={choice} aria-pressed={choice === row.choice}
            disabled={mark.isPending || (choice === "clear" && !row.choice)}
            onClick={() => mark.mutate({ key: row.key, choice })}>{choice === "clear" ? "Clear label" : choice}</button>)}</div>
      </details>)}
      {!data.review.length && <p>No borderline matches or possible reposts to review.</p>}
    </section>
  </div>;
}
