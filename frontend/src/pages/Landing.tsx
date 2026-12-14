import { useEffect, useState, type ReactNode } from "react";
import { ArrowDown, ArrowRight, ArrowUpRight, ChartNoAxesCombined, ChevronDown, ChevronLeft, ChevronRight, CircleCheck, Download, Files, Globe2, LockKeyhole, MapPin, Search, SlidersHorizontal } from "lucide-react";
import { MarketGlobe } from "../components/MarketGlobe";
import "../styles/landing.css";

// Only published aggregates are bundled. Never import a private workspace or raw postings.
const markets = [
  { city:"Bengaluru", country:"India", role:"Data Analyst", folder:"clear", count:50, recent:15, disclosed:7,
    skills:[["SQL",4],["Data Modeling",3],["Power BI",2],["Python",2]],
    employers:[["Eurofins GSC IT DC",3],["Euromonitor",2],["HyrHub",2],["IBM",2]] },
  { city:"Austin", country:"United States", role:"Mechanical Engineer", folder:"ambiguous", count:54, recent:17, disclosed:20,
    skills:[["Amazon Web Services",1],["Cleanroom construction",1],["Finite Element Analysis",1],["Gear manufacturing",1]],
    employers:[["Amazon",5],["KRUSH Tech Inc",5],["Acutronic",4],["Apptronik",3]] },
] as const;
type Market = typeof markets[number];
const source = "https://github.com/Mayank2142/MarketScout/tree/4ce7fdc/samples/";
const features = [
  { icon:ChartNoAxesCombined, title:"Hiring demand", text:"See how many relevant openings appeared recently and which employers are hiring." },
  { icon:SlidersHorizontal, title:"Salary evidence", text:"Separate disclosed pay from comparable salaries. See when there’s too little evidence for a range." },
  { icon:Files, title:"Skills and titles", text:"Explore role titles and skills in job ads, with each finding linked to the postings behind it." },
];
const questions = [
  ["What can I do as a guest?", "Explore two published briefs, review their sources and download a summary. You can also draft a search on this device. Guest tools never call a jobs or AI provider."],
  ["Where does the data come from?", "The examples use real Adzuna postings captured on 12 December 2026. They describe the searches shown, not every vacancy in a city. Individual job links can expire."],
  ["Why is there no salary range in these briefs?", "Each search found only one comparable annual salary. Market Scout requires five or more in one currency to show a benchmark."],
  ["How do I research another role?", "Use the search planner, then sign in to a member workspace to run a live search. Live results use the workspace’s provider allowances. Ask your administrator for access."],
];
function download(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], {type:"text/plain;charset=utf-8"}));
  const link = document.createElement("a");
  link.href=url; link.download=name+".txt"; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function summary(m: Market) {
  return [
    m.role+" · "+m.city+", "+m.country, "Market Scout · 12 December 2026 · Adzuna · archived 30-day search",
    m.count+" relevant postings. "+m.recent+" were posted in the last 7 days.",
    m.disclosed+" disclosed pay. Only one comparable salary. Insufficient sample for a salary range.",
    "Selected skill mentions (not confirmed requirements)",...m.skills.map(([name,n])=>name+" — "+n),
    "Selected employers",...m.employers.map(([name,n])=>name+" — "+n),
    "Source and methodology", source+m.folder
  ].join("\n");
}

function GuestBrief({market, choose}: { market: Market; choose: (index: number)=>void }) {
  const [skills,showSkills]=useState(true);
  const [compare,toggle]=useState(false);
  return <section id="briefs" tabIndex={-1} className="ms-section" aria-labelledby="guest-heading">
    <div className="ms-section-head">
      <div><div className="ms-kicker">Guest access</div><h2 id="guest-heading">Explore a market brief</h2></div>
      <p>Two published searches from 12 December 2026. Explore as a guest without opening a live search.</p>
    </div>
    <div className="ms-switch" role="group" aria-label="Published search">
      {markets.map((m,i)=><button key={m.city} aria-pressed={m===market} onClick={()=>choose(i)}>
        <MapPin size={16} aria-hidden="true"/>{m.city}<span> · {m.role}</span></button>)}
    </div>
    <div className="ms-brief">
      <div className="ms-brief-title">
        <div><h3 aria-live="polite">{market.role}</h3><p>{market.city}, {market.country} · 30-day sample</p></div>
        <button className="ms-secondary" onClick={()=>download("MarketScout-"+market.city,summary(market))}>
          <Download size={16} aria-hidden="true"/> Download summary
        </button>
      </div>
      <div className="ms-numbers">
        {[[market.count,"Relevant postings"],[market.recent,"Posted in the last 7 days"],[market.disclosed,"Ads disclosing pay"],["1","Comparable salary"]].map(([n,label])=>
          <div key={label}><strong>{n}</strong><span>{label}</span></div>)}
      </div>
      <div className="ms-details">
        <div>
          <div className="ms-toggle" role="group" aria-label="Evidence breakdown">
            <button aria-pressed={skills} onClick={()=>showSkills(true)}>Skill mentions</button>
            <button aria-pressed={!skills} onClick={()=>showSkills(false)}>Employers</button>
          </div>
          {(skills?market.skills:market.employers).map(([label,count])=>
            <div key={label} className="ms-bar"><span>{label}</span><div><i style={{width: count*20+"%"}}/></div><b>{count}</b></div>)}
          <small>{skills?"Mentions in available snippets may include optional skills.":"Selected employers by posting count."}</small>
        </div>
        <div className="ms-readout">
          <div className="ms-kicker">Salary range</div><h4>Insufficient sample</h4>
          <p>Only one of {market.count} ads had comparable annual base pay. At least five in one currency are needed for a range.</p>
          <a href={source+market.folder} target="_blank" rel="noreferrer">View source and evidence <ArrowUpRight size={16} aria-hidden="true"/></a>
        </div>
      </div>
      <div className="ms-compare">
        <button aria-expanded={compare} onClick={()=>toggle(!compare)}>Compare sample coverage <ChevronDown size={17} aria-hidden="true"/></button>
        {compare&&<><table><thead><tr><th>Evidence</th>{markets.map(m=><th key={m.city}>{m.city}</th>)}</tr></thead>
          <tbody>{(["count","recent","disclosed"] as const).map((key,i)=><tr key={key}><th>{["Relevant ads","Recent ads","Pay disclosed"][i]}</th>
            {markets.map(m=><td key={m.city}>{m[key]}</td>)}</tr>)}</tbody></table>
          <p>The roles differ, so these counts cannot establish which city has stronger demand.</p></>}
      </div>
    </div>
  </section>;
}

function Planner({onSignIn}:{onSignIn:(request?:string)=>void}) {
  const [role,setRole]=useState("");
  const [location,setLocation]=useState("");
  const [days,setDays]=useState("30");
  const [draft,setDraft]=useState("");
  return <section id="plan" className="ms-section ms-plan" aria-labelledby="plan-title">
    <div><div className="ms-kicker">Search planner</div><h2 id="plan-title">Plan your own search</h2>
      <p>Prepare a hiring request on this device. Sign in only when you’re ready to run a live search.</p></div>
    <div><form onChange={()=>setDraft("")} onSubmit={e=>{
      e.preventDefault();
      if(role.trim() && location.trim()) setDraft(role.trim()+" in "+location.trim()+" in the last "+days+" days");
    }}>
      <label>Job title<input required maxLength={120} placeholder="e.g. Product Manager" value={role} onChange={e=>setRole(e.target.value)}/></label>
      <label>Location<input required maxLength={120} placeholder="e.g. Pune, India" value={location} onChange={e=>setLocation(e.target.value)}/></label>
      <label>Search window<select value={days} onChange={e=>setDays(e.target.value)}>{[7,14,30,60,90].map(n=><option key={n} value={n}>Last {n} days</option>)}</select></label>
      <button className="ms-primary" disabled={!role.trim()||!location.trim()}>Create request <ArrowRight size={17} aria-hidden="true"/></button>
    </form>
    {draft&&<div className="ms-draft"><p role="status">{draft}</p><button onClick={()=>download("MarketScout-request",draft)}>Download request</button><button onClick={()=>onSignIn(draft)}>Sign in with this request</button></div>}</div>
  </section>;
}

export default function Landing({onSignIn,dialog}:{onSignIn:(request?:string)=>void; dialog:ReactNode}) {
  const [selected,choose]=useState(0);
  const market=markets[selected];
  useEffect(()=>{
    const id=window.location.hash.slice(1);
    if(["briefs","plan","faq","product"].includes(id)) document.getElementById(id)?.scrollIntoView();
  },[]);
  return <div className="ms-public" id="top">
    <a className="skip-link" href="#briefs">Skip to sample briefs</a>
    <header><div className="ms-wrap ms-nav">
      <a className="brand" href="/"><img src="/scout.svg" alt="" width="36" height="36"/>Market Scout</a>
      <nav aria-label="Explore"><a href="#product">Overview</a><a href="#briefs">Sample briefs</a><a href="#plan">Search planner</a><a href="#faq">FAQ</a></nav>
      <button className="ms-secondary" onClick={()=>onSignIn()}>Sign in <ArrowUpRight size={17} aria-hidden="true"/></button>
    </div></header>
    <main>
      <section className="ms-wrap ms-hero" aria-labelledby="ms-title">
        <div className="ms-copy">
          <div className="ms-kicker"><span/>Talent market intelligence</div>
          <h1 id="ms-title">Know the market<br/><em>before you hire.</em></h1>
          <p>Explore hiring demand, advertised pay and skills in real job postings. Trace each finding back to the evidence.</p>
          <div className="ms-actions">
            <a href="#briefs" className="ms-primary">Continue as guest <ArrowRight size={18} aria-hidden="true"/></a>
            <a href="#plan" className="ms-secondary"><Search size={17} aria-hidden="true"/>Plan a search</a>
          </div>
          <div className="ms-caption"><CircleCheck size={15} aria-hidden="true"/> No account needed to explore published briefs</div>
        </div>
        <div className="ms-orbit">
          <MarketGlobe india={selected===0}/>
          <div className="ms-crosses" aria-hidden="true"><i/><i/><i/><i/></div>
          <div className="ms-locator" data-city={market.city}>
            <a href="#briefs" aria-label={"Explore "+market.city+" sample brief"}>
              <span>{market.city} <ArrowUpRight size={15} aria-hidden="true"/></span>
              <small>{market.count} postings · {market.role}</small>
            </a>
          </div>
          <div className="ms-orbit-foot">
            <span><Globe2 size={15} aria-hidden="true"/> Sample markets</span>
            <div><button aria-label="Previous sample market" onClick={()=>choose(1-selected)}><ChevronLeft size={17}/></button>
              <span aria-live="polite">{selected+1} / 2</span>
              <button aria-label="Next sample market" onClick={()=>choose(1-selected)}><ChevronRight size={17}/></button></div>
          </div>
        </div>
      </section>
      <section className="ms-wrap ms-features" id="product" aria-label="Research features">
        {features.map(({icon:Icon,title,text})=><article key={title}><Icon size={23} aria-hidden="true"/><div><h2>{title}</h2><p>{text}</p></div></article>)}
      </section>
      <div className="ms-wrap">
        <GuestBrief market={market} choose={choose}/>
        <Planner onSignIn={onSignIn}/>
        <section className="ms-section ms-faq" id="faq" aria-labelledby="faq-heading">
          <div><div className="ms-kicker">FAQ</div><h2 id="faq-heading">Common questions</h2></div>
          <div>{questions.map(([q,a])=><details key={q}><summary>{q}<ChevronDown size={18} aria-hidden="true"/></summary><p>{a}</p></details>)}</div>
        </section>
      </div>
    </main>
    <footer className="ms-wrap"><a href="#top" className="brand"><img src="/scout.svg" alt=""/>Market Scout</a>
      <a href="https://www.adzuna.co.uk/" rel="noreferrer" target="_blank">Data from the Adzuna API <ArrowUpRight size={14} aria-hidden="true"/></a>
      <button onClick={()=>onSignIn()}><LockKeyhole size={15} aria-hidden="true"/> Member sign-in</button>
      <a href="#top">Back to top <ArrowDown size={14} style={{transform:"rotate(180deg)"}} aria-hidden="true"/></a>
    </footer>{dialog}
  </div>;
}
