"use strict";
const $=id=>document.getElementById(id);
let selected=null, defaults={}, selectedCar=null, busy=false, state=null, img=null, imgKey="", latestRequest=0, challengeRequest=0, lastChallengeResult=null;
let catalog={}, templateCatalog={}, downloadLinks={cars:{},tracks:{}};
const fields=["mode","challenge_title","challenge_days","hotlap_minutes","title","track","layout","cars","slots","game_port","http_port","plugin_port","timing_port","practice","qualify","race_laps","password","admin_password"];
const numeric=new Set(["challenge_days","hotlap_minutes","slots","game_port","http_port","plugin_port","timing_port","practice","qualify","race_laps"]);
function fmt(ms){if(ms==null||!Number.isFinite(ms))return "—";const n=Math.round(ms);return Math.floor(n/60000)+":"+String(Math.floor(n/1000)%60).padStart(2,"0")+"."+String(n%1000).padStart(3,"0")}
function notice(s,error=false){$("notice").textContent=s;$("notice").classList.toggle("error",error)}
function headers(){let h={"Content-Type":"application/json"};try{const token=sessionStorage.getItem("sbx_remote_token");if(token)h["X-HostStick-Token"]=token}catch{}return h}
async function api(path,body){const r=await fetch("/api/assetto"+path,{method:body===undefined?"GET":"POST",headers:headers(),body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});const data=await r.json();if(!r.ok||data.error)throw Error(data.error||"HTTP "+r.status);return data}
function query(name){return "?name="+encodeURIComponent(name)}
function fill(d){const form=$("form");for(const k of fields){const field=form.elements[k];field.value=(k.endsWith("password")?"":d[k]??"")}form.elements.name.value=selected||"";form.elements.name.disabled=!!selected;updateModeFields();$("content-enabled").checked=!!d.content_enabled;$("content-port").value=d.content_port||8050;$("content-host").value=d.content_host||"";downloadLinks=JSON.parse(JSON.stringify(d.content_links||{}));downloadLinks.cars||={};downloadLinks.tracks||={};}
function updateModeFields(){const hot=$("form").elements.mode.value==="hotlap";document.querySelectorAll(".hotlap-field").forEach(e=>e.hidden=!hot);document.querySelectorAll(".weekend-field").forEach(e=>e.hidden=hot)}
$("form").elements.mode.onchange=updateModeFields;
function selectedCars(){return $("form").elements.cars.value.split(";").map(v=>v.trim()).filter(Boolean)}
function fillLists(c){
 catalog=c||{};const opts=catalog.car_details||[];
 for(const [id,items] of [["cars",(catalog.cars||[]).map(x=>[x,opts.find(v=>v.id===x)?.label||x])],["tracks",(catalog.tracks||[]).map(x=>[x.name,x.label||x.name])]]){
   $(id).replaceChildren(...items.map(([id,text])=>{const o=document.createElement("option");o.value=id;o.label=text;return o}))
 }
 renderContentPicker()
}
function renderContentPicker(){
 const form=$("form"),current=selectedCars(), term=$("car-search").value.toLowerCase(), installed=catalog.car_details||((catalog.cars||[]).map(id=>({id,label:id})));
 const rows=installed.filter(x=>(x.id+" "+x.label).toLowerCase().includes(term));
 $("car-picker").replaceChildren(...rows.map(item=>{
   const l=el("label",""),ck=document.createElement("input"),text=el("span",item.label||item.id),id=el("small",item.id);
   ck.type="checkbox";ck.checked=current.includes(item.id);ck.disabled=!!state?.running;
   ck.onchange=()=>{let s=new Set(selectedCars());ck.checked?s.add(item.id):s.delete(item.id);form.elements.cars.value=[...s].join(";");renderDownloadItems()};
   l.className="car-choice";const words=el("span","");words.append(text,id);l.append(ck,words);return l;
 }));
 if(!rows.length)$("car-picker").append(el("p",term?"No matching cars.":"No cars found. Add car folders to runtime/assetto/content/cars/ and refresh."));
 const track=(catalog.tracks||[]).find(x=>x.name===form.elements.track.value);
 $("layouts").replaceChildren(...(track?.layouts||[]).filter(Boolean).map(x=>{const o=document.createElement("option");o.value=x;return o}));
 renderDownloadItems();
}
function renderDownloadItems(){
 const form=$("form"),specs=selectedCars().map(id=>["cars",id,(catalog.car_details||[]).find(x=>x.id===id)]);
 const track=form.elements.track.value.trim();if(track)specs.push(["tracks",track,(catalog.tracks||[]).find(x=>x.name===track)]);
 const rows=specs.map(([kind,id,meta])=>{
   const wrap=el("div","");wrap.className="download-row";
   const name=el("div","");name.append(el("small",kind==="cars"?"CAR":"TRACK"),el("strong",meta?.label||id),el("small",id));
   const u=el("label","Direct HTTPS download URL"),url=document.createElement("input");url.type="url";url.placeholder="https://...";url.maxLength=1800;url.value=downloadLinks[kind][id]?.url||"";u.append(url);
   const v=el("label","Version (optional)"),version=document.createElement("input");version.maxLength=80;version.placeholder=meta?.version||"e.g. 1.0";version.value=downloadLinks[kind][id]?.version||"";v.append(version);
   function update(){downloadLinks[kind][id]={url:url.value.trim(),version:version.value.trim()}}
   url.oninput=update;version.oninput=update;url.disabled=!!state?.running;version.disabled=!!state?.running;
   wrap.append(name,u,v);return wrap
 });
 $("download-items").replaceChildren(...rows)
}
$("car-search").oninput=renderContentPicker;
$("form").elements.cars.onchange=renderContentPicker;
$("form").elements.track.onchange=()=>{$("form").elements.layout.value="";renderContentPicker()};
$("refresh-content").onclick=async()=>{try{const x=await api(selected?"/server"+query(selected):"");fillLists(x.content);notice("Installed car and track folders refreshed.")}catch(e){notice(e.message,true)}};
function renderShareState(s){
 const link=$("open-player-page"),cfg=s?.config;
 $("content-enabled").disabled=!!s?.running;$("content-port").disabled=!!s?.running;$("content-host").disabled=!!s?.running;
 $("download-items").querySelectorAll("input").forEach(i=>i.disabled=!!s?.running);
 $("car-picker").querySelectorAll("input").forEach(i=>i.disabled=!!s?.running);
 link.hidden=!(s?.running&&cfg?.content_enabled);
 if(!link.hidden)link.href="http://"+(cfg.content_host||location.hostname)+":"+cfg.content_port+"/";
}
function label(x){return (x||"").replaceAll("_"," ")}
function el(tag,txt){let e=document.createElement(tag);e.textContent=txt;return e}
function row(values){let tr=el("tr","");values.forEach(v=>tr.append(el("td",v)));return tr}
function tag(id,text,live){$(id).textContent=text;$(id).classList.toggle("on",!!live)}
async function loadOverview(){const x=await api("");defaults=x.defaults;templateCatalog=x.content;const nav=$("instances");nav.replaceChildren(...x.servers.map(s=>{let b=el("button",(s.running?"● ":"○ ")+s.name);b.className="instance"+(s.name===selected?" selected":"");b.onclick=()=>choose(s.name);return b}));if(!selected&&x.servers.length)await choose(x.servers[0].name);else if(!selected){fill(defaults);fillLists(x.content)}
if(!x.runtime_ready&&!selected)notice("Copy the licensed AC dedicated server package into runtime/assetto/ (acServer.exe or native Linux binary, cfg and content).");else if(x.runtime_ready&&!selected)notice("Dedicated server template available. Create a race server to begin.")}
async function choose(name){selected=name;selectedCar=null;$("pacesession").value="";$("challenge-picker").value="";$("challenge-car").value="";lastChallengeResult=null;let s=await api("/server"+query(name));if(selected!==name)return;fill(s.config);state=s;fillLists(s.content);render(s);notice(s.running?"Server process running. Live timing is based on incoming AC UDP telemetry.":"Server configuration loaded. Start it when ready.");await history();await logs();await loadPace();await loadChallenge();$("instances").querySelectorAll(".instance").forEach(b=>b.classList.toggle("selected",b.textContent.slice(2)===name));}
function reset(){selected=null;selectedCar=null;$("pacesession").replaceChildren(new Option("Current session (live)",""));state=null;img=null;imgKey="";lastChallengeResult=null;fill(defaults);fillLists(templateCatalog);render(null);renderChallenge(null);$("instances").querySelectorAll(".instance").forEach(b=>b.classList.remove("selected"))}
$("new").onclick=reset;
async function save(){const f=$("form");if(!f.reportValidity())return;const name=selected||f.elements.name.value.trim();let c={};for(const k of fields){let v=f.elements[k].value;if(k.endsWith("password")&&!v&&selected)continue;c[k]=numeric.has(k)?Number(v):v}c.content_enabled=$("content-enabled").checked;c.content_host=$("content-host").value.trim();c.content_port=Number($("content-port").value);c.content_links=downloadLinks;
if(c.content_enabled&&!$("content-port").reportValidity())return;
busy=true;try{await api(selected?"/save":"/create",{name,config:c});selected=name;notice("Configuration saved.");await loadOverview();await choose(name)}catch(e){notice(e.message,true)}finally{busy=false}}
$("save").onclick=save;$("form").onsubmit=e=>{e.preventDefault();save()};
async function action(action){if(!selected||busy)return;busy=true;try{const s=await api("/"+action,{name:selected});render(s);notice(action==="start"?"Process started; waiting for AC telemetry.":"Server stopped.");await loadOverview();await loadChallenge()}catch(e){notice(e.message,true)}finally{busy=false}}
$("start").onclick=()=>action("start");$("stop").onclick=()=>action("stop");
async function history(){if(!selected)return;try{let rows=await api("/history"+query(selected));$("history").replaceChildren(...rows.reverse().map(d=>row([d.name,label(d.track),d.lap,fmt(d.milliseconds),d.cuts])))}catch(e){notice(e.message,true)}}
async function logs(){if(!selected)return;try{$("log").textContent=(await api("/log"+query(selected))).log||"No output."}catch(e){notice(e.message,true)}}
$("refreshHistory").onclick=history;$("refreshLog").onclick=logs;
function render(s){state=s;renderShareState(s);const t=s?.timing||{}, drivers=t.drivers||[], se=t.session||{}, names={1:"Practice",2:"Qualifying",3:"Race"};
$("subtitle").textContent=s?s.config.title+" • "+s.name+" • "+(s.config.mode==="hotlap"?"Hotlap challenge":"Race weekend"):"Create or select a race server";
$("challenge-card").hidden=!!s&&s.config.mode!=="hotlap"&&!s.challenge;
$("challenge-new").disabled=!s||s.running||s.config.mode!=="hotlap"||s.challenge?.state==="open";
$("challenge-close").disabled=!s||s.running||s.challenge?.state!=="open";
tag("status",s?.running?"SERVER RUNNING":"SERVER STOPPED",s?.running);tag("live",t.live?"LIVE UDP":"OFFLINE",t.live);
$("start").disabled=!s||s.running;$("stop").disabled=!s?.running;
$("save").disabled=!!s?.running;
$("session").textContent=names[se.type]||"—";$("sessiondetail").textContent=se.type?(se.type===3?se.race_laps+" laps":se.minutes+" minutes"):"Waiting for UDP telemetry";
$("conditions").textContent=se.type?se.air+"° / "+se.road+"°":"—";$("conditionsdetail").textContent=label(se.weather)||"Air / track temperature";
$("drivers").textContent=drivers.length;let best=drivers.filter(d=>d.best!=null).sort((a,b)=>a.best-b.best)[0];$("fastest").textContent=fmt(best?.best);$("fastestname").textContent=best?.name||"No valid laps";
$("tracklabel").textContent=s?label(s.track)+(s.layout?" · "+label(s.layout):""):"Awaiting circuit data";
$("timingmode").textContent=se.type===3?"Live progress order · official rank on last lap":se.type?"Sorted by valid best lap":"Waiting for a session";
let tbody=$("rows");tbody.replaceChildren(...(drivers.length?drivers.map(d=>{let tr=row([d.position+(se.type===3&&d.rank?" / "+d.rank:""),d.name,d.laps,fmt(d.last)+(d.last_invalid?" *":""),fmt(d.best),d.gap==null?"—":d.gap===0?"Leader":"+"+(d.gap/1000).toFixed(3),d.fresh?Math.round(d.speed):"—"]);if(best&&d.best===best.best)tr.children[4].classList.add("best");tr.classList.toggle("selected",d.car===selectedCar);tr.onclick=()=>{selectedCar=d.car;render(state)};return tr}):[(()=>{let r=row(["No connected drivers"]);r.firstChild.colSpan=7;return r})()]));
let driver=drivers.find(d=>d.car===selectedCar);$("driverdetail").textContent=driver?driver.name+" • "+label(driver.model)+" • "+(driver.fresh?Math.round(driver.speed)+" km/h · gear "+driver.gear+" · "+driver.rpm+" RPM":"No fresh position"):"Select a driver for details.";
const key=s?.map?s.name+"/"+s.track+"/"+s.layout:"";
if(key!==imgKey){img=null;imgKey=key;if(key){const i=new Image();i.onload=()=>{if(key===imgKey){img=i;draw()}};i.onerror=()=>{if(key===imgKey){img=null;draw()}};i.src="/api/assetto/map"+query(s.name)+"&track="+encodeURIComponent(s.track)+"&layout="+encodeURIComponent(s.layout)}}
if(!$("pacesession").value)renderPace(drivers);draw()}
function draw(){const canvas=$("map"),ctx=canvas.getContext("2d"),W=canvas.width,H=canvas.height;ctx.clearRect(0,0,W,H);const t=state?.timing||{},cars=(t.drivers||[]).filter(d=>d.fresh&&Number.isFinite(d.x)&&Number.isFinite(d.z)),trace=t.trace||[];
ctx.strokeStyle="#26343a";ctx.lineWidth=1;for(let i=40;i<W;i+=60){ctx.beginPath();ctx.moveTo(i,0);ctx.lineTo(i,H);ctx.stroke()}for(let j=40;j<H;j+=60){ctx.beginPath();ctx.moveTo(0,j);ctx.lineTo(W,j);ctx.stroke()}
let transform=null,mode="NO MAP";
if(img&&state.map){const m=state.map,k=Math.min((W-70)/m.width,(H-70)/m.height),ox=(W-m.width*k)/2,oy=(H-m.height*k)/2;ctx.drawImage(img,ox,oy,m.width*k,m.height*k);transform=(x,z)=>[ox+(x+m.x)/m.scale*k,oy+(z+m.z)/m.scale*k];mode="CIRCUIT MAP"}
else if(cars.length||trace.length){const points=trace.map(p=>[p[1],p[2]]).concat(cars.map(d=>[d.x,d.z]));const xx=points.map(p=>p[0]),zz=points.map(p=>p[1]),cx=(Math.min(...xx)+Math.max(...xx))/2,cz=(Math.min(...zz)+Math.max(...zz))/2,k=Math.min((W-100)/Math.max(20,Math.max(...xx)-Math.min(...xx)),(H-100)/Math.max(20,Math.max(...zz)-Math.min(...zz)));transform=(x,z)=>[W/2+(x-cx)*k,H/2+(z-cz)*k];ctx.strokeStyle="#698489";ctx.lineWidth=6;ctx.lineCap="round";for(let i=1;i<trace.length;i++){if(trace[i][0]-trace[i-1][0]>4)continue;const a=transform(trace[i-1][1],trace[i-1][2]),b=transform(trace[i][1],trace[i][2]);ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke()}mode="MEASURED TRACE"}
$("mapempty").style.display=transform?"none":"grid";tag("mapmode",mode,!!transform);
if(transform){for(const d of cars){const [x,y]=transform(d.x,d.z);if(x<0||x>W||y<0||y>H)continue;ctx.beginPath();ctx.arc(x,y,d.car===selectedCar?18:14,0,Math.PI*2);ctx.fillStyle=d.car===selectedCar?"#f2cd72":"#50da91";ctx.fill();ctx.strokeStyle="#13231c";ctx.lineWidth=3;ctx.stroke();ctx.fillStyle="#092415";ctx.font="bold 13px system-ui";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(String(d.position),x,y);if(d.car===selectedCar){ctx.fillStyle="#fff";ctx.font="bold 13px system-ui";ctx.fillText(d.name,x,y-28)}}}}
function seconds(ms){return ms==null?"—":(ms/1000).toFixed(3)+" s"}
function renderPace(drivers){let rows=drivers.filter(d=>d.pace&&(d.pace.valid||d.pace.invalid)).slice().sort((a,b)=>(a.pace.avg??Infinity)-(b.pace.avg??Infinity));let body=$("pacerows");body.replaceChildren(...(rows.length?rows.map(d=>{let p=d.pace,tr=row([d.name,p.valid,fmt(p.avg),fmt(p.best),seconds(p.delta),seconds(p.stddev),seconds(p.spread),p.invalid]);tr.children[2].classList.add("pace-avg");return tr}):[(()=>{let tr=row(["No completed laps yet"]);tr.firstChild.colSpan=8;return tr})()]))}
async function loadPace(){if(!selected)return;const name=selected,choice=$("pacesession").value;try{const data=await api("/pace"+query(name)+(choice?"&session="+encodeURIComponent(choice):""));if(name!==selected)return;const picker=$("pacesession");picker.replaceChildren(new Option("Current session (live)",""),...data.sessions.map(d=>new Option((d.name||"Session")+" · "+label(d.track)+" · "+new Date(d.started*1000).toLocaleString(),d.id)));picker.value=data.sessions.some(d=>d.id===choice)?choice:"";if(picker.value)renderPace(data.rows);else renderPace(state?.timing?.drivers||[])}catch(e){notice(e.message,true)}}
$("pacesession").onchange=loadPace;$("refreshPace").onclick=loadPace;
function countdown(seconds){const n=Math.max(0,Math.floor(seconds||0)),d=Math.floor(n/86400),h=Math.floor(n/3600)%24,m=Math.floor(n/60)%60;return d+"d "+String(h).padStart(2,"0")+"h "+String(m).padStart(2,"0")+"m"}
function renderChallenge(result){
 lastChallengeResult=result;const e=result?.event,rows=result?.rows||[];
 $("challenge-title").textContent=e?.title||state?.config?.challenge_title||"Hotlap challenge";
 $("challenge-period").textContent=e?label(e.track)+(e.layout?" · "+label(e.layout):"")+" • "+new Date(e.start*1000).toLocaleString()+" → "+new Date(e.end*1000).toLocaleString():state?.config?.mode==="hotlap"?state.config.challenge_days+" day challenge · starts when the server is started":"Choose hotlap mode to begin a hotlap challenge.";
 tag("challenge-state",e?.state==="open"?"OPEN":e?.state==="closed"?"CLOSED":"NOT STARTED",e?.state==="open");
 $("challenge-time").textContent=e?e.state==="open"?countdown((e.end-Date.now()/1000)):"Finished":"—";
 let ranked=rows.filter(r=>r.pace.best!=null);$("challenge-drivers").textContent=ranked.length;$("challenge-laps").textContent=rows.reduce((n,r)=>n+r.pace.valid,0);$("challenge-fastest").textContent=fmt(ranked[0]?.pace.best);
 $("challenge-rows").replaceChildren(...(rows.length?rows.map(r=>row([r.rank??"—",r.name,label(r.model),fmt(r.pace.best),fmt(r.pace.avg),r.pace_rank??"—",fmt(r.top3_average),seconds(r.pace.stddev),r.pace.valid,r.pace.invalid])):[(()=>{let tr=row(["No scored laps yet"]);tr.firstChild.colSpan=10;return tr})()]));
}
async function loadChallenge(){if(!selected)return;const name=selected,req=++challengeRequest,choice=$("challenge-picker").value,car=$("challenge-car").value;
 try{const x=await api("/challenge"+query(name)+(choice?"&event="+encodeURIComponent(choice):"")+(car?"&car="+encodeURIComponent(car):""));if(name!==selected||req!==challengeRequest)return;
 let picker=$("challenge-picker");picker.replaceChildren(new Option("Current challenge",""),...x.events.map(e=>new Option(e.title+" · "+new Date(e.start*1000).toLocaleDateString()+" · "+e.state,e.id)));picker.value=x.events.some(e=>e.id===choice)?choice:"";
 let cars=(x.event?.cars||"").split(";").filter(Boolean);let c=$("challenge-car");c.replaceChildren(new Option("All cars",""),...cars.map(v=>new Option(label(v),v)));c.value=cars.includes(car)?car:"";
 renderChallenge(x);
 }catch(e){if(req===challengeRequest)notice(e.message,true)}
}
$("challenge-picker").onchange=()=>{$("challenge-car").value="";loadChallenge()};$("challenge-car").onchange=loadChallenge;$("challenge-refresh").onclick=loadChallenge;
async function challengeAction(action){if(!selected||busy)return;
 if(action==="challenge-close"&&!window.confirm("Close this challenge? Results are archived and no more laps will score."))return;
 if(action==="challenge-new"&&!window.confirm("Start a new time-limited challenge now? Existing results will stay archived."))return;
 busy=true;try{await api("/"+action,{name:selected});$("challenge-picker").value="";$("challenge-car").value="";await choose(selected);notice(action==="challenge-new"?"New challenge opened.":"Challenge closed and archived.")}catch(e){notice(e.message,true)}finally{busy=false}
}
$("challenge-new").onclick=()=>challengeAction("challenge-new");$("challenge-close").onclick=()=>challengeAction("challenge-close");
async function poll(){if(!selected||busy)return;const name=selected,n=++latestRequest;try{let s=await api("/server"+query(name)+"&lite=1");if(n===latestRequest&&name===selected)render(s)}catch(e){if(n===latestRequest)notice(e.message,true)}}
loadOverview().catch(e=>notice(e.message,true));setInterval(poll,650);setInterval(()=>{if(selected&&!busy&&!$("challenge-card").hidden)loadChallenge()},10000);
