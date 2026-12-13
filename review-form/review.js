"use strict";
const $=id=>document.getElementById(id);
let items=[], answers=[], index=0, stamp="", dirty=false;
const validIds=(s)=>[...new Set(s.split(",").map(v=>v.trim()).filter(Boolean))];
const outcomes=[...$("outcome").options].map(o=>o.value).filter(Boolean);
function el(tag,text){
  const node=document.createElement(tag);
  node.textContent=text;
  return node;
}
function warn(text){
  $("notice").textContent=text;
  if(text) $("notice").scrollIntoView({block:"nearest"});
}
function complete(a,i){
  return outcomes.includes(a.status) && a.rationale.trim().length>=5 &&
    (a.status!=="answered" || a.evidence.length>0) &&
    a.evidence.every(key=>/^[ABCDX]:[\w.+# -]{1,60}$/.test(key) && items[i].scope.includes(key[0]));
}
function count(){
  const n=answers.filter(complete).length;
  $("count").textContent=n+" / "+items.length+" reviewed";
  $("progress").max=items.length;
  $("progress").value=n;
  $("help").textContent=complete(answers[index],index)?"Review recorded in this tab.":"Choose an outcome, cite the selected evidence where applicable and give a reason.";
}
function edit(){
  dirty=true;
  answers[index]={id:items[index].id,status:$("outcome").value,rationale:$("reason").value,evidence:validIds($("ids").value)};
  $("confirm").checked=false;
  count();
}
function view(){
  const key=$("market").value, area=$("evidence");
  const {brief:b,snippets}=items[index].markets[key],s=b.scope;
  area.replaceChildren(el("p",[s.seniority,s.role,s.location,s.work_mode,s.currency,b.run_notes.as_of_utc].filter(Boolean).join(" · ")),
    el("p",b.summary),el("p",b.status+" · "+b.run_notes.accepted_ads+" relevant postings · "+b.run_notes.search_stop_reason));
  for(const f of b.insights){
    const d=el("details","");
    d.append(el("summary",f.statement),el("p",f.support_count+" / "+f.denominator+" · "+f.confidence+" confidence. "+(f.caveat||"")));
    const id=key+":"+f.id;
    const cite=el("button","Cite "+id);
    cite.onclick=()=>{$("ids").value=validIds($("ids").value+","+id).join(", ");edit()};
    d.append(cite);
    for (const [n,p] of f.posting_ids.entries()) if(snippets[p]) d.append(el("p",(n+1)+". "+snippets[p]));
    area.append(d);
  }
}
function select(n) {
  index=n;
  const q=items[n],a=answers[n];
  $("question").textContent=q.question;
  $("where").textContent="Selected markets · "+[...q.scope].map(k=>k+" "+q.markets[k].brief.scope.location).join(", ");
  $("jump").value=String(n);
  $("prev").disabled=!n;$("next").disabled=n===items.length-1;
  $("market").replaceChildren(...[...q.scope].map(k=>new Option(k+" · "+q.markets[k].brief.scope.location,k)));
  $("ids").value=a.evidence.join(", ");$("reason").value=a.rationale;$("outcome").value=a.status;
  warn("");view();count();$("question").focus();
}
$("input").onchange=async e=>{
  try {
    const f=e.target.files[0];if(!f || f.size>5000000)throw Error();
    const bytes=await f.arrayBuffer();
    const pack=JSON.parse(new TextDecoder().decode(bytes));
    if(pack.source!=="Synthetic offline pytest" || pack.split!=="holdout")throw Error();
    items=pack.sets.flatMap(s=>s.questions.map(q=>({...q,markets:s.markets})));
    if(items.length!==120 || new Set(items.map(q=>q.id)).size!==120 ||
       items.some(q=>!q.question || !/^[ABCDX]+$/.test(q.scope) || [...q.scope].some(k=>!q.markets[k]?.brief?.run_notes?.fixture)))throw Error();
    stamp=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes))).map(b=>b.toString(16).padStart(2,"0")).join("");
    answers=items.map(q=>({id:q.id,status:"",rationale:"",evidence:[]}));
    $("jump").replaceChildren(...items.map((q,i)=>new Option(String(i+1),String(i))));
    $("welcome").hidden=true;$("desk").hidden=false;select(0);
  } catch { $("desk").hidden=true;$("welcome").hidden=false;warn("Open the original 120-case unscored review pack."); }
};
$("prev").onclick=()=>select(index-1);
$("next").onclick=()=>select(index+1);
$("jump").onchange=e=>select(Number(e.target.value));
$("market").onchange=view;
$("advance").onclick=()=>{
  for(let i=1;i<=items.length;i++){
    const j=(index+i)%items.length;
    if(!complete(answers[j],j))return select(j);
  }
  $("alias").focus();
};
for(const id of ["ids","reason","outcome"])$(id).oninput=edit;
function save(final){
  const reviewer=$("alias").value.trim();
  if(final && (!reviewer || !$("confirm").checked || !answers.every(complete)))return warn("Finish all cases, enter your alias and confirm independent review.");
  const data={version:1,pack_sha256:stamp,reviewer,final,answers};
  const a=el("a","");
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  a.download=final?"market-labels.json":"market-progress.json";a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);dirty=false;
  warn("");
}
$("finish").onclick=()=>save(true);$("save").onclick=()=>save(false);
$("resume").onclick=()=>$("load").click();
$("load").onchange=async e=>{
  try{
    const file=e.target.files[0];e.target.value="";
    if(!file||file.size>2000000) throw Error();
    const data=JSON.parse(await file.text());
    if(data.version!==1 || data.pack_sha256!==stamp || data.answers.length!==items.length ||
      data.answers.some((a,i)=>a.id!==items[i].id || typeof a.rationale!=="string" || !Array.isArray(a.evidence) ||
        a.evidence.some(s=>typeof s!=="string") || !["",...outcomes].includes(a.status)))throw Error();
    if(dirty && !confirm("Replace unsaved work with this progress file?"))return;
    answers=data.answers;$("alias").value=data.reviewer;$("confirm").checked=false;
    dirty=false;select(Math.max(0,answers.findIndex((a,i)=>!complete(a,i))));
  }catch{warn("This progress file does not match the original pack.");}
};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=true}};
