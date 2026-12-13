import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { errorMessage, scoutJson } from "../lib/api";
import { normalizeRunId } from "../lib/contracts";
import "../styles/review.css";

const text = z.nullable(z.string());
const memo = { heading: z.string(), sections: z.array(z.string()), status: z.string(), version: z.number() };
const linkView = z.object({ ...memo, expires: z.number() });
const boardSchema = z.object({
  ...memo, revision: z.number(), enabled: z.boolean(), role: z.string(), token: text,
  members: z.array(z.object({ account: z.string(), role: z.string() })),
  links: z.array(z.object({ id: z.string(), account: z.string(), expires: z.number() })),
  events: z.array(z.object({ rev: z.number(), author: z.string(), created: z.number(), event: z.string(),
    version: z.number(), section: z.nullable(z.number()), message: text })),
});
type Board = z.infer<typeof boardSchema>;
type Send = (values: Record<string, unknown>, clear?: () => void) => void;
const date = (time: number) => new Date(time * 1000).toLocaleString();

function Document({ item }: { item: Pick<Board, keyof typeof memo> }) {
  return <article className="surface project-panel memo-paper">
    <span>Decision memo · v{item.version} · {item.status.replaceAll("_", " ")}</span>
    <h1>{item.heading}</h1>
    <ol>{item.sections.map((line, i) => <li key={i}>{line}</li>)}</ol>
  </article>;
}

function Reader({ secret }: { secret: string }) {
  const [requestId] = useState(() => crypto.randomUUID());
  useEffect(() => {
    // Keep the token only for this in-memory review, never in router search params.
    window.history.replaceState(window.history.state, "", window.location.pathname);
  }, [secret]);
  const result = useQuery({
    queryKey: ["account-review", requestId], retry: false, gcTime: 0, refetchInterval: 10000,
    queryFn: ({ signal }) => scoutJson("/reviews/open", linkView, { body: { token: secret }, signal }),
  });
  if (result.isPending) return <Loading label="Checking review access…" />;
  if (result.isError || result.data.expires * 1000 <= Date.now()) {
    return <Notice error>This review has expired, was revoked, or belongs to a different account.</Notice>;
  }
  return <><p>Read only · Expires {date(result.data.expires)}</p><Document item={result.data} /></>;
}

function Composer({ item, send }: { item: Board; send: Send }) {
  const [heading, title] = useState(item.heading);
  const [body, edit] = useState(item.sections.join("\n"));
  const lines = body.split("\n").map(v => v.trim()).filter(Boolean);
  return <details open={!item.version} className="surface project-panel">
    <summary>{item.version ? "Replace memo" : "Write a decision memo"}</summary>
    <form className="project-form" onSubmit={e => {
      e.preventDefault();
      send({ action: "publish", heading, sections: lines, approved: true });
    }}>
      <p className="wide">Write only conclusions you have permission to share. Omit job ads, quotes, personal details and private links.
        Your project, runs and private notes stay separate.</p>
      <label className="field wide">Memo title<input value={heading} required maxLength={100} className="control"
        onChange={e => title(e.target.value)} placeholder="Hiring decision" /></label>
      <label className="field wide">Memo sections · one per line, up to eight
        <textarea className="control" rows={5} required value={body} onChange={e => edit(e.target.value)}
          placeholder="What we decided&#10;What we need to check next" /></label>
      <p className="wide">{lines.length} / 8 sections · 800 characters each.
        {item.version > 0 && " Replacing this version removes all members and expires all links. Reauthorize recipients for the new version."}</p>
      <label className="wide"><input type="checkbox" required /> I reviewed this memo and cleared its contents for sharing.</label>
      <div><Button type="submit" variant="primary" disabled={!heading.trim() || !lines.length || lines.length > 8 ||
        lines.some(v => v.length > 800)}>{item.version ? "Replace and reset access" : "Save private memo"}</Button></div>
    </form>
  </details>;
}

function Audience({ item, send }: { item: Board; send: Send }) {
  const [account, setAccount] = useState("");
  const [role, setRole] = useState("viewer");
  const [hours, expiry] = useState("24");
  function submit(e: FormEvent) {
    e.preventDefault();
    send(role === "link" ? { action: "issue", account, hours: Number(hours) } :
      { action: "member", role, account }, () => setAccount(""));
  }
  return <section className="surface project-panel">
    <h2>Memo access</h2>
    <p>Viewers can read the memo and discussion. Editors can also comment and change the decision.
      A named review link shows the memo alone. Every recipient must sign in.</p>
    <form onSubmit={submit} className="project-form">
      <label className="field">Workspace account<input required className="control" value={account}
        pattern="[a-z][a-z0-9_\-]{2,39}" maxLength={40} onChange={e => setAccount(e.target.value)} /></label>
      <label className="field">Access type<select className="control" value={role} onChange={e => setRole(e.target.value)}>
        <option value="viewer">Viewer</option><option value="editor">Editor</option>
        <option value="link">Read-only link</option></select></label>
      {role === "link" && <label className="field">Expires in hours<input type="number" className="control"
        value={hours} onChange={e => expiry(e.target.value)} required min={1} max={168} /></label>}
      <div className="wide"><Button type="submit" variant="primary">{role === "link" ? "Create review link" : "Set access"}</Button></div>
    </form>
    {item.members.map(m => <div key={m.account} className="board-row"><span>{m.account} · {m.role}</span>
      <Button onClick={() => send({ action: "member", account: m.account, role: "remove" })}>Remove access</Button></div>)}
    {item.links.map(l => <div key={l.id} className="board-row"><span>{l.account} · until {date(l.expires)}</span>
      <Button onClick={() => send({ action: "revoke", link: l.id })}>Revoke link</Button></div>)}
  </section>;
}

function Discussion({ item, send }: { item: Board; send: Send }) {
  const [section, cite] = useState("1");
  const [message, write] = useState("");
  return <section className="surface project-panel">
    <h2>Decision history</h2>
    {item.role !== "viewer" && <>
      <div className="board-actions">{["open", "changes_requested", "approved"].map(status =>
        <Button key={status} disabled={status === item.status} onClick={() => send({ action: "decide", status })}>
          {status === "open" ? "Reopen" : status === "approved" ? "Approve" : "Request changes"}</Button>)}</div>
      <form className="project-form" onSubmit={e => {
        e.preventDefault();
        send({ action: "comment", section: Number(section), message }, () => write(""));
      }}>
        <label className="field wide">Cite a section<select className="control" value={section} onChange={e => cite(e.target.value)}>
          {item.sections.map((line, i) => <option key={i} value={i+1}>§{i+1} · {line.slice(0, 54)}</option>)}
        </select></label>
        <label className="field wide">Comment visible to members<textarea required className="control" rows={2}
          value={message} maxLength={800} onChange={e => write(e.target.value)} /></label>
        <div><Button type="submit" disabled={!message.trim()}>Add comment</Button></div>
      </form>
    </>}
    <ol className="memo-events">{item.events.map(event => <li key={event.rev}>
      <small>v{event.version} · {event.author} · {date(event.created)}</small>
      <p><strong>{event.event}{event.section && " · §" + event.section}</strong> {event.message}</p>
    </li>)}</ol>
  </section>;
}

function ReviewBoard({ id }: { id: string }) {
  const endpoint = "/reviews/" + id;
  const queryKey = ["review", id];
  const cache = useQueryClient();
  const [link, show] = useState("");
  const data = useQuery({ queryKey, gcTime: 0, retry: false, refetchInterval: 10000,
    queryFn: ({ signal }) => scoutJson(endpoint, boardSchema, { signal }) });
  const action = useMutation({
    gcTime: 0, mutationFn: (body: object) => scoutJson(endpoint, boardSchema, { body }),
    onSuccess: ({ token, ...updated }) => {
      if (!cache.getQueryState(queryKey)) return;
      cache.setQueryData(queryKey, { ...updated, token: null });
      show(token ? location.origin + "/review#" + token : "");
      void cache.invalidateQueries({ queryKey: ["review-inbox"] });
    },
    onError: () => { void data.refetch(); },
  });
  if (data.isPending) return <Loading label="Opening memo…" />;
  if (data.isError) return <Notice error>Access unavailable. Check membership, project status and the signed-in account.</Notice>;
  const item = data.data;
  const send: Send = (values, clear) => {
    show("");
    action.mutate({ ...values, revision: item.revision }, { onSuccess: () => clear?.() });
  };
  return <>
    <div className="board-row"><strong>Decision room · {item.role}</strong>
      {item.role === "owner" && <Link className="text-link" to={"/projects/" + id}>Back to private project</Link>}</div>
    {item.version > 0 && <Document item={item} />}
    {action.isError && <Notice error>{errorMessage(action.error)}</Notice>}
    <fieldset className="memo-fields" disabled={action.isPending}>
      {item.role === "owner" && <Composer item={item} send={send} key={"memo" + item.version} />}
      {item.role === "owner" && !item.enabled && <p>Private workspace · Team sharing requires an enabled HTTPS account workspace.</p>}
      {item.role === "owner" && item.enabled && item.version > 0 && <Audience item={item} send={send} />}
      {link && <div className="surface project-panel">
        <label className="field">Copy the link now. Only the named account can use it.
          <input readOnly className="control" value={link} onFocus={e => e.target.select()} /></label>
        <Button onClick={() => show("")}>Hide link</Button></div>}
      {item.version > 0 && <Discussion key={item.version} item={item} send={send} />}
    </fieldset>
  </>;
}

export default function Review() {
  const { memoId } = useParams();
  const id = normalizeRunId(memoId ?? "");
  const { hash, key } = useLocation();
  const secret = hash.slice(1);
  return <div className="shell projects-page memo">
    <Link to="/projects" className="project-kicker">← Projects</Link>
    {id ? <ReviewBoard key={id} id={id} /> : !memoId && /^[A-Za-z0-9_-]{43}$/.test(secret) ?
      <Reader key={key} secret={secret} /> : <Notice error>Invalid memo link.</Notice>}
  </div>;
}
