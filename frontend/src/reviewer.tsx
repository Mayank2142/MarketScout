import "@fontsource-variable/geist/wght.css";
import "./styles/index.css";
import "./styles/projects.css";
import "./styles/hosted.css";
import { useEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes, useNavigate } from "react-router-dom";
import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { z } from "zod/mini";
import { Button } from "./components/ui/button";
import { Notice } from "./components/ui/feedback";
import { scoutJson, errorMessage } from "./lib/api";
import Review from "./pages/Review";

const client = new QueryClient({ defaultOptions: {queries:{ retry:false, gcTime:0 }} });
const session = z.object({user:z.nullable(z.string())});
const rooms = z.object({items:z.array(z.object({id:z.string(),title:z.string(),mine:z.number()}))});

function Desk() {
  const go = useNavigate();
  const list=useQuery({queryKey:["rooms"],queryFn:({signal})=>scoutJson("/rooms", rooms,{signal}),refetchInterval:60000});
  const create=useMutation({
    mutationFn:(title:string)=>scoutJson("/rooms",z.object({id:z.string()}),{body:{title}}),
    onSuccess:({id})=>go("/review/"+id)
  });
  return <div className="projects-page">
    <h1>Decision rooms</h1>
    <p>Write a private memo, then choose who can read or discuss it. Only share cleared conclusions.</p>
    <form className="surface project-panel" onSubmit={e=>{
      e.preventDefault();create.mutate(String(new FormData(e.currentTarget).get("title")));
    }}>
      <label className="field">Private project name<input name="title" className="control" required maxLength={100} /></label>
      <Button disabled={create.isPending} type="submit" variant="primary">New decision room</Button>
      {create.isError && <Notice error>{errorMessage(create.error)}</Notice>}
    </form>
    {list.isError && <Notice error>{errorMessage(list.error)}</Notice>}
    {list.data?.items.map(item=><Link className="surface project-panel room-card" key={item.id} to={"/review/"+item.id}>
      <strong>{item.title}</strong> <span>{item.mine?"Your project":"Shared with you"}</span>
    </Link>)}
    {list.data?.items.length===0 && <p>You have no decision rooms yet.</p>}
  </div>;
}

function Workspace() {
  const auth=useQuery({queryKey:["session"],queryFn:({signal})=>scoutJson("/session",session,{signal})});
  useEffect(()=>{
    const clear=()=>{client.clear();window.location.replace("/")};
    window.addEventListener("scout:session-ended",clear);
    return ()=>window.removeEventListener("scout:session-ended",clear);
  },[]);
  const change=useMutation({
    gcTime:0, mutationFn:(key:string)=>scoutJson(key?"/session":"/logout",session,{body:key?{access_key:key}:{}}),
    onSuccess:result=>{client.clear();client.setQueryData(["session"],result);if(!result.user) window.location.replace("/");}
  });
  const user=auth.data?.user;
  return <div className="hosted">
    <header><div className="shell">
      <Link to="/" className="home"><img alt="" src="/scout.svg"/>MarketScout</Link>
      <a href="/labels/">Evidence review</a>
      {user && <Button onClick={()=>change.mutate("")}>Sign out · {user}</Button>}
    </div></header>
    <main className="shell">
      {auth.isPending ? <p>Checking access…</p> : auth.isError ? <Notice error>Workspace unavailable. Reload to try again.</Notice> :
        user ? <Routes><Route path="/review/:memoId?" element={<Review/>}/><Route path="*" element={<Desk/>}/></Routes> :
        <div className="welcome">
          <div><p className="eyebrow">Market research · Review workspace</p>
            <h1>Review hiring decisions together.</h1>
            <p>Discuss a memo, cite a section and record a decision. Job searches and private research stay in the original workspace.</p>
          </div>
          <form className="surface project-panel" onSubmit={e=>{
            e.preventDefault();const key=String(new FormData(e.currentTarget).get("key")).trim();
            if(key) change.mutate(key);
          }}>
            <h2>Open your workspace</h2>
            <label className="field">Access key<input className="control" type="password" autoComplete="current-password" required name="key" /></label>
            <Button type="submit" variant="primary" disabled={change.isPending}>Sign in</Button>
            <p>Use the key from your workspace owner. Reviewing a question pack? <a className="text-link" href="/labels/">Open evidence review</a> without signing in.</p>
          </form>
        </div>}
      {change.isError && <Notice error>{errorMessage(change.error)}</Notice>}
    </main>
  </div>;
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}><BrowserRouter><Workspace/></BrowserRouter></QueryClientProvider>
);
