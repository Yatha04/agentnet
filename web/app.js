"use strict";
const $ = selector => document.querySelector(selector);
const host = $("#main"), dialog = $("#dialog"), search = $(".search input");
const token = location.hash.slice(1) || sessionStorage.getItem("access") || "";
if (location.hash) {
  history.replaceState(null, "", location.pathname);
  sessionStorage.setItem("access", token);
}
const headers = {Authorization: "Bearer " + token};
let rows = [], selected = "", task = null, filter = "All", view = "map", verbose = false;
let etag = "", timer, pending, toastTimer;
const shapes = {
  search:"M21 21l-5-5 M18 10a8 8 0 1 1-16 0a8 8 0 1 1 16 0",
  plus:"M12 5v14M5 12h14", close:"M6 6l12 12M6 18L18 6",
  pause:"M8 5v14M16 5v14", play:"M6 4v16l13-8z",
  back:"M20 12H4m7-7-7 7 7 7", arrow:"M4 12h16m-7-7 7 7-7 7",
  archive:"M3 4h18v5H3z M5 9v11h14V9m-9 4h4",
  folder:"M2 6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z",
  copy:"M9 9h11v12H9zM5 15H3V3h11v2",
  sun:"M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1M18 18l1 1M5 19l1-1M18 6l1-1M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0",
  moon:"M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z",
  help:"M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M9.5 9a2.5 2.5 0 1 1 4 2c-1 .7-1.5 1-1.5 2.4M12 17h.01",
  code:"M5 6l6 6-6 6M13 18h6", review:"M4 4h16v16H4zM8 12l3 3 5-6",
  cycle:"M20 10a8 8 0 0 0-14-3L4 9m0-5v5h5M4 14a8 8 0 0 0 14 3l2-2m0 5v-5h-5",
  nodes:"M9 3h6v6H9zM2 16h6v6H2zM16 16h6v6h-6zM12 9v3M5 16v-4h14v4",
  pulse:"M2 12h5l3-9 4 18 3-9h5", check:"M4 12l5 5L20 6",
  info:"M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 11v5M12 7.5h.01",
  sliders:"M4 7h8m4 0h4M4 17h3m4 0h9M12 5h4v4h-4zM7 15h4v4H7z",
  alert:"M12 3 1.5 21h21ZM12 10v4m0 3h.01",
  cube:"M12 2 21 7v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10",
  task:"M3 4h18v14H7l-4 3ZM12 8v6m-3-3h6",
  end:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M8 12l3 3 5-6",
  hand:"M7 13V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v7a7 7 0 0 1-7 7c-3 0-4-1-6-4l-3-5a1.5 1.5 0 0 1 2-2l2 2z",
  map:"M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3zM9 2v17M15 5v17",
  source:"M6 8l-4 4 4 4M18 8l4 4-4 4M15 3 9 21",
  down:"M6 9l6 6 6-6",right:"M9 6l6 6-6 6",minus:"M4 12h16",
  menu:"M3 5h18M3 12h18M3 19h18",dots:"M4 12h.5M12 12h.5M20 12h.5",
  branch:"M8 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm0 14a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM20 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM6 7v10m12-10v2a4 4 0 0 1-4 4h-4a4 4 0 0 0-4 4"
};
function el(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children);
  return node;
}
function icon(id) {
  const box = el("span","");
  box.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+shapes[id]+'"/></svg>';
  return box.firstChild;
}
function button(label, symbol, click, cls="") {
  const b = el("button",cls);
  b.dataset.action = label;
  if (symbol) b.append(icon(symbol));
  if (cls === "icon") {
    b.setAttribute("aria-label",label);
    b.title = label;
  } else b.append(label);
  b.onclick = click;
  return b;
}
function toast(message) {
  $("#toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>$("#toast").textContent="",2400);
}
function copy(text) {
  return button("Copy to clipboard","copy",async()=>{
    try { await navigator.clipboard.writeText(text); toast("Copied to clipboard"); }
    catch {window.prompt("Copy this text",text);}
  },"icon");
}
function modal(title, ...children) {
  delete dialog.dataset.live;
  $("#dialog-title").textContent = title;
  $("#body").replaceChildren(...children);
  $("#buttons").replaceChildren();
  $("#error").textContent = "";
  if (!dialog.open) dialog.showModal();
}
const example = 'agentnet run login "Add tests for the login form"';
function quickstart() {
  return [el("p","","From the root of your Git worktree, run a task with Codex as builder and Claude Fable as reviewer."),
    el("div","command",example,copy(example)),
    el("p","","Or ask one agent to start a network and another to join it by name in the same Git folder.")];
}
function setTheme(light) {
  document.documentElement.classList.toggle("dark",!light);
  $("#theme").replaceChildren(icon(light?"moon":"sun"));
  $("#theme").title = "Switch to " + (light?"dark":"light") + " mode";
}
setTheme(localStorage.theme!=="dark");
$("#theme").onclick = ()=>{
  const light = document.documentElement.classList.contains("dark");
  setTheme(light);
  localStorage.theme = light?"light":"dark";
};
$("#help").append(icon("help"));
$("#help").onclick = ()=>modal("Dashboard help",
  el("p","","Live means the dashboard is connected to your local AgentNet store. It refreshes every two seconds. Agent status reflects recorded handoffs, not a direct view of model execution."),
  el("p","","Press / to switch networks. Drag the map, use + or − to zoom and 0 to fit. Select a stage to inspect its runs. Open the network menu for controls."),
  el("p","","Closing this tab leaves agents running. Stop the dashboard server with Ctrl-C in its terminal. Keep its private link to yourself."));
$("#new").append(icon("plus"));
$("#new").onclick = ()=>modal("Start a network",...quickstart());
$("#close").append(icon("close"));
$("#close").onclick = ()=>dialog.close();
$("#glass").append(icon("search"));

function picker(open=true) {
  $("#picker").hidden=!open;
  $("#tree").hidden=open;
  $("#switch").setAttribute("aria-expanded",open);
  document.body.classList.toggle("sidebar",open);
  if (open) {search.focus();search.select();} else {$("#switch").focus();}
}
$("#switch").append(icon("down"));
$("#switch").onclick=()=>picker($("#picker").hidden);
$("#lookup").append(icon("search"));
$("#lookup").onclick=()=>picker();
$("#scrim").onclick=()=>picker(false);
document.addEventListener("keydown",e=>{
  if (dialog.open || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key==="Escape") {picker(false);return;}
  if (e.target===search) {
    if (e.key==="Enter") $("#list button")?.click();
    return;
  }
  if (e.key==="/") {e.preventDefault();picker();}
  if (e.key==="0") zoom(0);
  if (e.key==="+" || e.key==="=") zoom(.1);
  if (e.key==="-") zoom(-.1);
});
function state(n) {
  const labels = {completed:"Completed",archived:"Archived",suspended:"Paused",cancelled:"Cancelled",
    blocked:"Blocked",legacy:"Legacy",waiting:"Waiting",queued:"Queued"};
  if (labels[n.state]) return labels[n.state];
  if (n.assignment==="stalled" || n.delivery==="stalled") return "Stalled";
  if (n.health==="needs attention" || n.delivery==="session changed") return "Needs attention";
  return "Active";
}
function color(n) {
  const name = state(n);
  if (["Waiting","Blocked","Legacy","Stalled","Needs attention"].includes(name)) return "attention";
  if (name==="Active") return "running";
  if (name==="Completed") return "finished";
  return "neutral";
}
function relative(t) {
  if (!t) return "";
  const s = Math.max(0,Date.now()/1000-t);
  return s<60?"now":s<3600?Math.floor(s/60)+"m":s<86400?Math.floor(s/3600)+"h":Math.floor(s/86400)+"d";
}
function time(t,short=false) {
  const date = new Date(t*1000);
  const node = el("time","",short?relative(t):date.toLocaleTimeString([], {hourCycle:"h23",hour:"2-digit",minute:"2-digit",second:"2-digit"}));
  if (t) node.title = date.toLocaleString();
  if (short && t) node.dataset.time = t;
  return node;
}
const groups = {All:n=>n.state!=="archived",Active:n=>color(n)==="running",
  Attention:n=>color(n)==="attention",Archived:n=>n.state==="archived"};
function choose(name) {
  picker(false);
  if (selected===name && task) return;
  selected=name; task=null; view="map"; camera=null;
  drawList();
  host.replaceChildren(el("p","blank","Loading network…"));
  refresh(true);
}
function listFilter(value) {
  filter=value;
  drawList();
}
search.oninput = ()=>listFilter(filter);
function drawList() {
  const focus = document.activeElement;
  const key = focus.dataset.name || focus.dataset.action;
  const counts = Object.fromEntries(Object.entries(groups).map(([k,test])=>[k,rows.filter(test).length]));
  $("#total").textContent = counts.All;
  $("#filters").replaceChildren(...["All","Active","Attention"].map(key=>{
    const b = button(key,null,()=>listFilter(key),key.toLowerCase());
    if (key!=="All") b.append(el("b","",counts[key]));
    b.setAttribute("aria-pressed",filter===key);
    return b;
  }));
  const archive = $("#archive");
  archive.replaceChildren(icon("archive"),"Archived",el("div","spacer"),counts.Archived);
  archive.onclick = ()=>listFilter(filter==="Archived"?"All":"Archived");
  archive.setAttribute("aria-pressed",filter==="Archived");
  const query = search.value.trim().toLowerCase();
  const matches = rows.filter(n=>groups[filter](n) && (n.name+" "+n.folder).toLowerCase().includes(query));
  const list = $("#list");
  list.replaceChildren(...matches.map(n=>{
    const dot = el("span","dot "+color(n));
    dot.title = state(n);
    const b = el("button","network",dot,el("span","name",n.name),time(n.updated,true),
      el("span","path",icon("folder"),el("span","ellipsis",n.folder.split("/").pop()),el("span","","·"),state(n)));
    b.dataset.name = n.name;
    b.title = n.folder;
    if (n.name===selected) b.setAttribute("aria-current","true");
    b.onclick = ()=>choose(n.name);
    return b;
  }));
  if (key && !focus.isConnected) {
    const target = [...document.querySelectorAll("aside button")].find(b=>
      focus.dataset.name ? b.dataset.name===key : b.dataset.action===key);
    target?.focus({preventScroll:true});
  }
  if (!matches.length) list.append(el("div","blank",rows.length?"No matching networks":"No networks yet"));
}
const actionNames={suspend:"Pause",resume:"Resume",archive:"Archive",cancel:"Cancel"};
function controls(n) {
  const box = el("div","actions row");
  const actions = {active:["suspend","cancel"],queued:["suspend","cancel"],waiting:["suspend","cancel"],
    blocked:["resume","cancel"],suspended:["resume","cancel"],completed:["archive"],cancelled:["archive"]};
  for (const action of actions[n.state]||[]) {
    box.append(button(actionNames[action],{suspend:"pause",resume:"play",archive:"archive",cancel:"close"}[action],
      ()=>confirmAction(n,action),action==="cancel"?"danger":""));
  }
  return box;
}
function confirmAction(n,action) {
  const name = actionNames[action];
  const description = {suspend:"Stops new handoffs until resumed. It will not stop an existing process.",
    cancel:"Ends this network and preserves its history. This cannot be undone. It will not terminate a running process.",
    resume:"Requests a new assignment. This may launch a provider and incur usage charges.",
    archive:"Moves this network to Archived. Its history stays available."};
  modal(name+" "+n.name+"?",el("p","","Step "+n.step+" · "+description[action]));
  const ack = el("input","");
  ack.type = "checkbox";
  if (n.writer && n.stage==="build" && n.socket && n.assignment==="working") {
    $("#body").append(el("p","","The managed writer may still be editing. Stop it in tmux first. Check the socket in the network menu before interrupting it."));
  }
  if (n.writer) $("#body").append(el("p","","Releasing this worktree may start another builder immediately."),
    el("label","",ack," I verified that the writer and its subprocesses have stopped editing."));
  const submit = button(name+" network",null,async()=>{
    submit.disabled = true;
    try {
      const res = await fetch("/control",{method:"POST",headers:{...headers,"Content-Type":"application/json"},
        body:JSON.stringify({name:n.name,action,step:n.step,released:n.writer && ack.checked})});
      const reply = await res.json();
      if (!res.ok) throw Error(reply.error || "Action unavailable. Refresh the dashboard.");
      dialog.close();
      toast(n.name+" · "+({resume:"Resume requested",suspend:"Paused",cancel:"Cancelled",archive:"Archived"}[action]));
      if (action==="archive") filter="Archived";
      else if (filter!=="All") filter="All";
    } catch (err) { $("#error").textContent = err.message; }
    finally { refresh(true); }
  },"primary"+(action==="cancel"?" danger":""));
  submit.disabled = Boolean(n.writer);
  ack.onchange = ()=>submit.disabled=!ack.checked;
  $("#buttons").append(button("Go back",null,()=>dialog.close()),submit);
}
const activity = {
  created:["plus","blue","Network created"],submit:["arrow","blue","Builder submitted for review"],
  changes:["cycle","purple","Reviewer requested changes"],approve:["check","green","Reviewer approved"],
  block:["alert","warn","Agent reported a blocker"],"writer granted":["play","green","Worktree granted"],
  cancel:["close","dim","Network cancelled"],joined:["plus","green","Reviewer joined"],
  "confirmed idle":["pause","warn","Paused after confirmed inactivity"],suspend:["pause","warn","Network paused"],
  resumed:["play","green","Network resumed"],archived:["archive","dim","Network archived"],
  "delivery received":["check","green","Handoff received"],"delivery stalled":["alert","warn","Delivery stalled"],
  "delivery session changed":["alert","warn","Session changed"],"needs attention":["alert","warn","Needs attention"]
};
function timeline(n) {
  const box = el("div","");
  let day = "";
  let shown = false;
  const events = n.events.filter(e=>verbose || Object.hasOwn(activity,e.event));
  for (const e of events) {
    const date = new Date(e.time*1000).toLocaleDateString();
    if (day!==date && date!==new Date().toLocaleDateString()) box.append(el("div","day",date));
    day=date;
    const [symbol,tone,title] = activity[e.event] || ["pulse","dim",e.event];
    const titleText = e.event==="delivery received" ?
      (e.stage==="review"||e.stage==="review_plan"?"Reviewer received the handoff":"Builder received the handoff"):title;
    const text = el("div","eventText",el("strong","",titleText));
    if (!shown && n.note && ["approve","block","changes","submit"].includes(e.event)) {
      text.append(el("p","note",n.note));
      shown = true;
    }
    const line = el("div","event",el("span","eventIcon "+tone,icon(symbol)),text,time(e.time));
    line.title="Step "+e.step+" · "+new Date(e.time*1000).toLocaleString();
    box.append(line);
  }
  if (n.note && !shown) box.prepend(el("p","note",n.note));
  if (!box.childElementCount) box.append(el("div","blank","No recorded activity yet"));
  if (n.events.length===200) box.append(el("p","plain","Showing the most recent 200 events."));
  return box;
}
function details(n) {
  const values = {"Worktree":n.folder,"Mode":n.mode==="write"?"Implementation":"Read only",
    "Current stage":n.stage.replaceAll("_"," "),"Assignment":n.assignment,"Writer reservation":n.writer?"Held":"None",
    "Last check-in":n.last_active?new Date(n.last_active*1000).toLocaleString():null,
    "Delivery":n.delivery,"Waiting for":n.waiting_for,"Plan":n.plan_path,"tmux socket":n.socket};
  return el("dl","",...Object.entries(values).filter(([,v])=>v).map(([k,v])=>el("div","",el("dt","",k),el("dd","",v))));
}
const titles = {plan:"Plan",review_plan:"Plan review",build:"Implement",review:"Review",done:"End",blocked:"Blocked"};
const names = {fable:"Claude Fable",opus:"Claude Opus",claude:"Claude",sol:"Codex Sol",codex:"Codex",
  chat:"Chat",terminal:"Terminal",mcp:"MCP session"};
const worker = (n,role)=>names[n.agents[role]]||"Unassigned";
const stepEvents = new Set(["created","submit","approve","changes","resumed","writer granted","joined"]);
function runs(n) {
  const result=[];
  for (const e of [...n.events].reverse()) {
    if (e.state!=="active" || !stepEvents.has(e.event) || result.at(-1)?.step===e.step) continue;
    result.push(e);
  }
  return result;
}
function stages(n) {
  const planned = n.plan_path || n.events.some(e=>e.stage.includes("plan")) || n.stage.includes("plan");
  return planned?["plan","review_plan","build","review"]:["build","review"];
}
function label(n,stage) {
  if(n.mode==="review" && stage==="build") return "Inspect";
  return titles[stage] || stage;
}
function cube(stage) {
  const svg=icon("cube");
  svg.setAttribute("class","cube "+stage);
  svg.setAttribute("stroke-dasharray","3 3");
  return svg;
}
function present(n,action) {
  if(action==="activity") {
    const toggle=button(verbose?"Show key events":"Show all events","sliders",()=>{
      verbose=!verbose;present(n,"activity");
    },"outline");
    modal("Activity",toggle,timeline(n));
  } else if (action==="network") {
    modal(n.name,el("p","",n.goal),details(n));
    $("#buttons").append(controls(n));
  } else if (action==="task") {
    modal("New task",el("p","",n.goal),el("div","command",n.folder,copy(n.folder)));
  } else if (action==="end") {
    modal("End",el("p","",n.state==="completed"?"The reviewer approved this network.":state(n)+" · "+(n.reason||"The workflow ends on approval, cancellation or a blocker.")));
  } else {
    const all=runs(n);
    const events=action==="flow"?all:all.filter(r=>r.stage===action);
    const list=el("div","");
    for (const item of [...events].reverse()) {
      const role=item.stage.startsWith("review")?"reviewer":"builder";
      list.append(el("div","run row",cube(item.stage),el("span","","Step "+item.step+" · "+label(n,item.stage)),
        el("div","spacer"),el("span","muted",worker(n,role)),time(item.time)));
    }
    if(!events.length) list.append(el("p","","No recorded runs for this stage."));
    modal(action==="flow"?"Delivery":label(n,action),list);
    if (n.note) $("#body").append(el("div","last","Latest network note"),el("p","note",n.note));
  }
  dialog.dataset.live=action;
}
let expanded = "Stages";
function tree(n) {
  const menu=$("#tree");
  const scroll=menu.querySelector(".items")?.scrollTop;
  const focused=menu.contains(document.activeElement) && document.activeElement.dataset.action;
  const all=runs(n);
  const items=stages(n);
  const links=all.slice(1);
  const sections={Stages:items.length+3,Transitions:links.length,Workers:Object.values(n.agents).filter(Boolean).length};
  const parts=[];
  for(const [key,count] of Object.entries(sections)) {
    const open=expanded===key;
    const section=el("section",open?"open":"");
    const heading=button(key,null,()=>{expanded=open?"":key;tree(n);},"section");
    heading.append(el("span","spacer"),count,icon(open?"down":"right"));
    heading.setAttribute("aria-expanded",open);
    section.append(heading);
    if(open) {
      const body=el("div","items");
      const add=(title,symbol,id,cls="")=>{
        const b=button("",null,()=>{if(document.body.classList.contains("sidebar")) picker(false);present(n,id);},"treeitem "+cls);
        b.dataset.action=title;
        b.append(symbol,el("span","",title));
        if(n.stage===id && n.state==="active") b.append(el("span","spacer"),el("span","dot "+id));
        body.append(b);
      };
      if(key==="Stages") {
        add("New task",icon("task"),"task");
        add("Delivery",icon("cube"),"flow");
        for (const stage of items) add(label(n,stage),cube(stage),stage,"nested");
        add("End",icon("end"),"end");
      } else if(key==="Transitions") {
        if(!links.length) body.append(el("p","empty","No handoffs yet"));
        links.forEach((to,i)=>add(label(n,all[i].stage)+" → "+label(n,to.stage),icon("branch"),"activity","small"));
      } else {
        for(const r of ["builder","reviewer"]) if(n.agents[r]) {
          add(worker(n,r),icon(r==="builder"?"code":"review"),"network","worker");
          body.append(el("p","role",r+(n.owner===r && n.state==="active"?" · Assigned":"")));
        }
      }
      section.append(body);
    }
    parts.push(section);
  }
  const activity=button("Activity","pulse",()=>{picker(false);present(n,"activity");},"section");
  activity.append(el("span","spacer"),icon("right"));
  menu.replaceChildren(...parts,activity);
  if(scroll && menu.querySelector(".items")) menu.querySelector(".items").scrollTop=scroll;
  if(focused) [...menu.querySelectorAll("button")].find(b=>b.dataset.action===focused)?.focus({preventScroll:true});
}
let camera=null;
function transform() {
  const graph=$("#graph");
  if(!graph||!camera) return;
  graph.style.transform="translate("+camera.x+"px,"+camera.y+"px) scale("+camera.scale+")";
  $("#fit").textContent=Math.round(camera.scale*100)+"%";
}
function zoom(delta) {
  const viewport=$("#canvas");
  if(!viewport) return;
  const w=viewport.clientWidth, h=viewport.clientHeight, height=$("#graph").offsetHeight;
  if(!w||!h) return;
  if(!camera||delta===0) {
    const narrow=w<570;
    const scale=Math.max(.45,Math.min(1.23,(w-24)/(narrow?472:780),(h-62)/height));
    camera={scale,x:w/2-(narrow?506:390)*scale,y:Math.max(6,(h-52-height*scale)/2)};
  } else {
    const scale=Math.min(2.2,Math.max(.3,camera.scale+delta));
    const ratio=scale/camera.scale;
    camera={x:w/2+(camera.x-w/2)*ratio,y:h/2+(camera.y-h/2)*ratio,scale};
  }
  transform();
}
window.addEventListener("resize",()=>zoom(0));
function diagram(n) {
  const items=stages(n),all=runs(n);
  const canvas=el("div","");
  canvas.id="canvas";
  const graph=el("div","");
  graph.id="graph";
  const groupH=79+items.length*112;
  const graphH=groupH+279;
  graph.style.height=graphH+"px";
  const start=button("",null,()=>present(n,"task"),"node task");
  start.append(el("div","row",icon("task"),el("b","","New task"),el("span","spacer"),el("span","muted","Step 1")),
    el("span","summary",n.goal));
  start.title=n.goal;
  const repo=button("",null,()=>present(n,"task"),"repo");
  repo.append(icon("branch"),el("span","ellipsis",n.folder.split("/").pop()));
  repo.title=n.folder;
  const group=el("section","delivery");
  group.style.height=groupH+"px";
  const heading=button("",null,()=>present(n,"flow"),"groupHead");
  heading.append(icon("cube"),el("b","","Delivery"),el("span","spacer"),el("span","muted",items.length+" nested stages"));
  group.append(heading);
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 780 "+graphH);
  svg.setAttribute("aria-hidden","true");
  const line=(path,dashed=false)=>{
    const p=document.createElementNS(svg.namespaceURI,"path");
    p.setAttribute("d",path);
    if(dashed) p.setAttribute("stroke-dasharray","5 5");
    svg.append(p);
  };
  line("M129 65 H162",true);
  line("M320 106 V129 Q320 141 332 141 H494 Q506 141 506 153 V178");
  svg.lastChild.classList.add("wide");
  line("M506 106 V178");
  svg.lastChild.classList.add("narrow");
  line("M506 220 V238");
  graph.append(group,svg,repo,start);
  items.forEach((stage,i)=>{
    const matches=all.filter(r=>r.stage===stage);
    const active=n.stage===stage && n.state==="active";
    const y=238+i*112;
    const node=button("",null,()=>present(n,stage),"node stage "+stage+(active?" current":""));
    node.style.top=y+"px";
    const markers=el("div","markers");
    for(const r of matches.slice(-8)) {
      const marker=el("span","square "+stage);
      marker.title="Step "+r.step+" · "+new Date(r.time*1000).toLocaleString();
      markers.append(marker);
    }
    if(active) markers.append(el("span","now",state(n)==="Active"?(n.assignment==="working"?"In progress":"Assigned"):state(n)));
    const role=stage.startsWith("review")?"reviewer":"builder";
    const line2=el("div","row",markers,el("div","spacer"),el("span","muted",worker(n,role)));
    node.append(el("div","row",cube(stage),el("b","",label(n,stage)),el("span","spacer"),
      el("span","muted",matches.length+(matches.length===1?" run":" runs"))),line2);
    graph.append(node);
    if(i<items.length-1) line("M506 "+(y+82)+"v30");
    if(stage.startsWith("review")) {
      const revisions=all.filter((e,j)=>j && all[j-1].stage===stage && e.stage===items[i-1]).length;
      for(let k=0;k<Math.min(3,revisions);k++) {
        const x=689+k*13;
        line("M660 "+(y+39+k*10)+"H"+(x-10)+"q10 0 10 -10V"+(y-67+k*10)+"q0 -10 -10 -10H660");
      }
    }
  });
  const bottom=groupH+178;
  line("M506 "+(bottom-49)+"v13");
  line("M506 "+bottom+"v23q0 11 -11 11H331q-11 0 -11 11v8");
  svg.lastChild.classList.add("wide");
  line("M506 "+bottom+"v53");
  svg.lastChild.classList.add("narrow");
  const footer=el("div","groupFoot",n.revisions+" revision"+(n.revisions===1?"":"s")+" · Step "+n.step);
  group.append(footer);
  const end=button("",null,()=>present(n,"end"),"node end");
  end.style.top=(bottom+53)+"px";
  end.append(icon("end"),el("b","","End"),el("span","spacer"),el("span","muted",n.state==="active"?"Pending":state(n)));
  graph.append(end);
  const fit=button("100%",null,()=>zoom(0));
  fit.id="fit";fit.title="Fit workflow (0)";
  const tools=el("div","tools",button("Zoom out","minus",()=>zoom(-.1),"icon"),fit,
    button("Zoom in","plus",()=>zoom(.1),"icon"));
  canvas.append(graph,el("div","hint",icon("hand"),"Drag to explore"),tools);
  let drag;
  canvas.onpointerdown=e=>{
    if(e.target.closest("button") || e.button!==0) return;
    canvas.setPointerCapture(e.pointerId);
    drag=[e.clientX-camera.x,e.clientY-camera.y];
    canvas.classList.add("drag");
  };
  canvas.onpointermove=e=>{
    if(!drag) return;
    camera.x=e.clientX-drag[0];camera.y=e.clientY-drag[1];
    transform();
  };
  canvas.onlostpointercapture=()=>{drag=null;canvas.classList.remove("drag");};
  canvas.onwheel=e=>{
    if(e.ctrlKey||e.metaKey) {e.preventDefault();zoom(e.deltaY<0 ? .06 : -.06);}
  };
  return canvas;
}
function drawTask() {
  const n=task;
  if(!n) {
    $("#tree").replaceChildren();
    const mark=el("img","");mark.src="mark.svg";mark.alt="";
    host.replaceChildren(el("div","welcome",mark,el("h1","","Start your first network"),...quickstart()));
    return;
  }
  tree(n);
  const title=button("",null,()=>picker(),"title");
  title.append(el("span","project ellipsis",n.folder.split("/").pop()),el("span","slash","/"),el("span","ellipsis",n.name),icon("down"));
  const menu=button("Open sidebar","menu",()=>document.body.classList.add("sidebar"),"icon");
  menu.id="mobile";
  const status=button(state(n),null,()=>present(n,"network"),"status "+color(n));
  status.title=state(n)+" · Network controls";
  status.prepend(el("span","dot"));
  const bar=el("header","row",menu,title,el("div","spacer"),status,
    button("Network details and controls","dots",()=>present(n,"network"),"icon"),el("span","divider"));
  for(const id of ["map","source"]) {
    const btn=button(id==="map"?"Workflow map":"View data",id,()=>{view=id;drawTask();},"icon");
    btn.setAttribute("aria-pressed",view===id);
    bar.append(btn);
  }
  const parts=[bar];
  if(color(n)==="attention" || n.state==="queued") {
    const message=n.state==="queued"?"Waiting for "+n.waiting_for+" to release this worktree":
      n.state==="waiting"?"Waiting for the "+n.waiting_for+" to join":
      n.reason || n.note || "Check the current assignment.";
    parts.push(button(message,"alert",()=>present(n,"network"),"notice"));
  }
  if(view==="map") parts.push(diagram(n));
  else parts.push(el("pre","",JSON.stringify(n,null,2)));
  const scroll=host.querySelector("pre")?.scrollTop;
  const oldFocus=document.activeElement.dataset.action;
  host.replaceChildren(...parts);
  if(scroll && view==="source") host.querySelector("pre").scrollTop=scroll;
  if(oldFocus) [...host.querySelectorAll("button")].find(b=>b.dataset.action===oldFocus)?.focus({preventScroll:true});
  if(view==="map") camera?transform():zoom(0);
}
function connection(message,live=false) {
  $("#connection").textContent=live?"Live":"Offline";
  $("#connection").classList.toggle("live",live);
  $("#banner").textContent=message;
  $("#banner").hidden=!message;
}
async function refresh(force=false) {
  clearTimeout(timer);
  pending?.abort();
  const req = pending = new AbortController();
  const timeout = setTimeout(()=>req.abort(),8000);
  try {
    const res = await fetch("/api?name="+encodeURIComponent(selected),{signal:req.signal,
      headers:!force&&etag?{...headers,"If-None-Match":etag}:headers});
    if (req!==pending) return;
    if (res.status===403) { connection("Open the private link printed by agentnet dashboard.");return; }
    if (!res.ok && res.status!==304) throw Error();
    connection("",true);
    if (res.status===304) {
      document.querySelectorAll("time[data-time]").forEach(t=>t.textContent=relative(t.dataset.time));
      return;
    }
    const data = await res.json();
    if (req!==pending) return;
    etag=res.headers.get("etag");
    const rank={running:0,attention:1,neutral:2,finished:3};
    rows=data.rows.sort((a,b)=>rank[color(a)]-rank[color(b)] || b.updated-a.updated);
    if (rows.length && rows.every(n=>n.state==="archived")) filter="Archived";
    drawList();
    if (!data.detail && rows.length) {
      selected=(rows.find(n=>n.state!=="archived")||rows[0]).name;
      refresh(true);return;
    }
    if (force || JSON.stringify(task)!==JSON.stringify(data.detail) || !host.childElementCount) {
      task=data.detail;
      drawTask();
      if (dialog.open && dialog.dataset.live && task) {
        const scroll=dialog.scrollTop;
        present(task,dialog.dataset.live);
        dialog.scrollTop=scroll;
      }
    }
  } catch {
    if (req===pending) connection("Connection interrupted. Showing the last snapshot and retrying…");
  } finally {
    clearTimeout(timeout);
    if (req===pending) timer=setTimeout(refresh,document.hidden?15000:2000);
  }
}
document.addEventListener("visibilitychange",()=>{ if (!document.hidden) refresh(); });
refresh();
