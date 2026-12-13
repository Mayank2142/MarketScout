// Only the credential-free decision-room subset of the API is public here.
const now = () => Math.floor(Date.now()/1000);
const random = () => btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))))
  .replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
async function hash(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2,"0")).join("");
}
const json = (data, headers={}) => Response.json(data, {headers: {
  "Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff", ...headers
}});
function fail(status=422, code="invalid_input") {
  throw Response.json({error:{code}}, {status,headers:{"Cache-Control":"no-store"}});
}
const missing = () => fail(404,"project_not_found");
function line(value, max=800) {
  if (typeof value!=="string" || !value.trim() || value.length>max || /[\u0000-\u001f]/.test(value)) fail();
  return value.trim();
}
const cookie = (value,ttl) => ({"Set-Cookie":"__Host-ms="+value+"; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age="+ttl});

async function handle(request, env) {
  const url = new URL(request.url);
  const route = url.pathname.slice("/api/v1".length);
  const post = request.method==="POST";
  let body = {};
  if (post) {
    if (request.headers.get("Origin")!==url.origin || request.headers.get("X-Scout-Request")!=="1" ||
        request.headers.get("Content-Type")?.split(";")[0]!=="application/json") fail(403);
    if (!request.headers.has("Content-Length") || Number(request.headers.get("Content-Length"))>32000) fail(413);
    try {body = await request.json();} catch {fail();}
    if (!body || typeof body!=="object" || Array.isArray(body)) fail();
  } else if (request.method!=="GET") fail(405);
  const sql=(q,...args)=>args.length?env.DB.prepare(q).bind(...args):env.DB.prepare(q);
  if (!post && route==="/health") return json({ok:true});
  if (!post && route==="/ready") {
    await sql("SELECT revision FROM rooms LIMIT 1").first();
    return json({ok:true});
  }
  const sid = request.headers.get("Cookie")?.match(/(?:^|;\s*)__Host-ms=([A-Za-z0-9_-]{43})(?:;|$)/)?.[1];
  const digest = sid && await hash(sid);
  if (post && route==="/session") {
    if (!/^[\w-]{43}$/.test(body.access_key)) fail(401,"invalid_access_key");
    const account=await sql("SELECT account,stamp FROM accounts WHERE keyhash=?",await hash(body.access_key)).first();
    if (!account) fail(401,"invalid_access_key");
    const token=random();
    await env.DB.batch([
      sql("DELETE FROM sessions WHERE expires<=? OR digest=?",now(),digest||""),
      sql("INSERT INTO sessions VALUES(?,?,?,?)",await hash(token),account.account,account.stamp,now()+14400)
    ]);
    return json({user:account.account},cookie(token,14400));
  }
  if (post && route==="/logout") {
    if (digest) await sql("DELETE FROM sessions WHERE digest=?",digest).run();
    return json({user:null},cookie("",0));
  }
  const user=digest && await sql("SELECT a.account,a.stamp FROM accounts a JOIN sessions s ON s.account=a.account AND s.stamp=a.stamp WHERE s.digest=? AND s.expires>?",digest,now()).first();
  if (!post && route==="/session") return json({user:user?.account||null});
  if (!user) fail(401,"signin_required");
  const name=user.account;
  if (route==="/rooms" && post) {
    const id=crypto.randomUUID();
    const empty={version:0,heading:"",sections:[],status:"open",members:[],links:[],events:[]};
    const r=await sql("INSERT INTO rooms SELECT ?,?,0,?,? WHERE (SELECT count(*) FROM rooms WHERE owner=?)<20",
      id,name,line(body.title,100),JSON.stringify(empty),name).run();
    if (!r.meta.changes) fail(409,"project_limit");
    return json({id});
  }
  if (route==="/rooms") {
    const {results}=await sql("SELECT id, CASE WHEN owner=? THEN title ELSE json_extract(body,'$.heading') END title, owner=? mine FROM rooms WHERE owner=? OR EXISTS (SELECT 1 FROM json_each(rooms.body,'$.members') m WHERE m.value->>'account'=? AND m.value->>'stamp'=?) ORDER BY rowid DESC",name,name,name,name,user.stamp).all();
    return json({items:results});
  }
  if (route==="/reviews/open" && post) {
    if (!/^[\w-]{43}$/.test(body.token)) missing();
    const found=await sql("SELECT body FROM rooms WHERE EXISTS (SELECT 1 FROM json_each(rooms.body,'$.links') l WHERE l.value->>'account'=? AND l.value->>'stamp'=? AND l.value->>'expires'>? AND l.value->>'digest'=?)", name,user.stamp,now(),await hash(body.token)).first();
    if (!found) missing();
    const m=JSON.parse(found.body);
    const key=await hash(body.token);
    return json({heading:m.heading,sections:m.sections,status:m.status,version:m.version,expires:m.links.find(l=>l.digest===key).expires});
  }
  const id=route.match(/^\/reviews\/([a-f0-9-]{36})$/)?.[1];
  if (!id) missing();
  const room=await sql("SELECT * FROM rooms WHERE id=?",id).first();
  if (!room) missing();
  const m=JSON.parse(room.body);
  const owner=room.owner===name;
  const role=owner?"owner":m.members.find(a=>a.account===name && a.stamp===user.stamp)?.role;
  if (!role) missing();
  let token=null;
  m.links=m.links.filter(l=>l.expires>now());
  if (post) {
    const {action,account}=body;
    if (!owner && !(role==="editor" && ["decide","comment"].includes(action))) fail(403,"review_read_only");
    if (room.revision!==body.revision) fail(409,"project_changed");
    if (action!=="publish" && !m.version) fail(409,"memo_required");
    const event={rev:room.revision+1,author:name,created:now(),event:action,section:null,message:null};
    if (action==="publish") {
      if (body.approved!==true || !Array.isArray(body.sections) || !body.sections.length || body.sections.length>8) fail();
      Object.assign(m,{version:m.version+1,heading:line(body.heading,100),sections:body.sections.map(s=>line(s)),
        status:"open",members:[],links:[],events:[]});
    } else if (action==="member" || action==="issue") {
      if (account===name || typeof account!=="string" || !/^[a-z][a-z0-9_-]{2,39}$/.test(account)) fail();
      const dest=await sql("SELECT stamp FROM accounts WHERE account=?",account).first();
      if (!dest && !(action==="member" && body.role==="remove")) fail();
      if (action==="member") {
        if (!["editor","viewer","remove"].includes(body.role)) fail();
        m.members=m.members.filter(a=>a.account!==account);
        m.links=m.links.filter(a=>a.account!==account);
        if (body.role!=="remove") m.members.push({account,role:body.role,stamp:dest.stamp});
      } else {
        if (!Number.isInteger(body.hours) || body.hours<1 || body.hours>168) fail();
        token=random();
        m.links.push({id:crypto.randomUUID(),digest:await hash(token),expires:now()+3600*body.hours,account,stamp:dest.stamp});
      }
      if (m.links.length>20 || m.members.length>20) fail(409,"review_limit");
    } else if (action==="revoke") {
      if (!m.links.some(l=>l.id===body.link)) missing();
      m.links=m.links.filter(l=>l.id!==body.link);
    } else if (action==="decide") {
      if (!["open","changes_requested","approved"].includes(body.status)) fail();
      event.message=m.status=body.status;
    } else if (action==="comment") {
      if (!Number.isInteger(body.section) || body.section<1 || body.section>m.sections.length) fail();
      event.message=line(body.message);
      event.section=body.section;
    } else fail();
    m.events.push({...event,version:m.version});
    if (m.events.length>160 && ["comment","decide"].includes(action)) fail(409,"review_limit");
    const changed=await sql("UPDATE rooms SET body=?,revision=revision+1 WHERE id=? AND revision=? AND EXISTS(SELECT 1 FROM sessions s JOIN accounts a ON a.account=s.account AND a.stamp=s.stamp WHERE s.digest=? AND s.expires>?)",JSON.stringify(m),id,room.revision,digest,now()).run();
    if (!changed.meta.changes) fail(409,"project_changed");
    room.revision++;
  }
  return json({...m,revision:room.revision,role,token,enabled:true,
    members:owner?m.members.map(({account,role})=>({account,role})):[],
    links:owner?m.links.map(({id,account,expires})=>({id,account,expires})):[]});
}
export default {
  async fetch(request,env) {
    try { return await handle(request,env); }
    catch(error) {return error instanceof Response?error:Response.json({error:{code:"storage_unavailable"}},{status:503,headers:{"Cache-Control":"no-store"}});}
  }
};
