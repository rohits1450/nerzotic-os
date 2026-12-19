"use strict";
const el = id => document.getElementById(id);
const show = (id, on) => el(id).hidden = !on;
const text = (id, value) => el(id).textContent = value;
let state, busy = false, lastPrompt, lastFiles, lastRoster;
function login() {
  state = lastPrompt = lastFiles = lastRoster = undefined;
  show("workspace", false);
  show("logout", false);
  show("login", true);
  text("identity", "Private pilot");
  for (const id of ["output","files","roster","prompt","shortcuts"]) text(id,"");
  el("line").value = el("code").value = "";
}
async function request(path, data) {
  if (busy && !data) return;
  while (busy) await new Promise(resolve=>setTimeout(resolve,40));
  busy = true;
  try {
    const signal = AbortSignal.timeout(8000);
    const response = await fetch(path, data ? {signal,method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)} : {signal});
    if (response.status === 401 || path === "/logout" && response.ok) {
      login();
      text("notice", "");
      return;
    }
    if (!response.ok) {
      text("notice", path === "/login" ? "Check the access code and try again." : "Action unavailable. Check the current session and try again.");
      return;
    }
    const result = await response.json();
    if (path === "/login") {
      el("code").value = "";
      state = await (await fetch("/status",{signal})).json();
    } else state = result;
    if (path === "/input") el("line").value = "";
    if (data || el("notice").dataset.network) text("notice", "");
    delete el("notice").dataset.network;
    render();
  } catch {
    el("notice").dataset.network = "1";
    text("notice", "Connection interrupted. Reconnecting automatically. Return within three minutes to retain your workspace.");
  } finally { busy = false; }
}
function action(name, body={}) {
  return request("/"+name, {id:state.job?.id, ...body});
}
function button(label, fn) {
  const b = document.createElement("button");
  b.className = "plain";
  b.textContent = label;
  b.onclick = fn;
  return b;
}
function render() {
  const j = state.job, ta = state.user === "ta";
  show("login",false); show("workspace",true); show("logout",true);
  text("identity", ta ? "Teaching assistant" : state.user);
  const date = s => new Date(s*1000).toLocaleString();
  text("block",date(state.start)+" – "+date(state.end)+" · "+(state.reserved ? "Reserved for class" : "Open to standby"));
  text("capacity",state.occupied+" of 2 seats occupied");
  text("policy", ta ? "Reset ends the selected VM and discards its unsaved work." : "Idle limit 15 minutes. Reconnect within 3 minutes. Only confirmed exports survive the session.");
  const ready = j?.state === "ready";
  const finished = !j || ["failed","ended"].includes(j.state);
  show("downloads",!ta); show("terminal",ready); show("join",!ta && finished);
  show("quit",!ta && !finished && j.state!=="stopping");
  if (!ready) {
    text("prompt",""); text("shortcuts","");
    text("output",""); el("line").value = ""; lastPrompt = undefined;
  }
  if (ta) {
    text("heading","Seat management"); text("badge","TA");
    text("detail","Published course pack · CPU Scheduling");
    const key = JSON.stringify([...state.seats,...state.queue].map(v=>[v.id,v.state]));
    if (key === lastRoster) return;
    lastRoster = key;
    const panel = el("roster"); panel.replaceChildren();
    for (let slot=1;slot<=2;slot++) {
      const vm = state.seats.find(v=>v.slot===slot);
      const row = document.createElement("div"); row.className="row";
      const title = document.createElement("span");
      title.textContent = "Seat "+slot+" · "+(vm ? vm.owner+" · "+vm.state : "Available");
      row.append(title);
      if (vm) row.append(button("Reset "+vm.owner,()=>{
        if (confirm("Reset "+vm.owner+"? Unsaved work will be lost.")) action("reset",{id:vm.id,confirm:true});
      }));
      panel.append(row);
    }
    const q = document.createElement("p");
    q.textContent = "Waiting · "+(state.queue.map(v=>v.owner).join(" → ") || "Nobody waiting");
    panel.append(q);
    return;
  }
  const files = state.files.join(",");
  if (files !== lastFiles) {
    lastFiles=files;
    text("files", files ? "" : "No saved answers yet. Export from the guest to download a JSON file.");
    state.files.forEach(file=>{
      const link = document.createElement("a");
      link.href="/download/"+file;
      link.textContent="Answer and trace · "+file.slice(4,-5);
      el("files").append(link);
    });
  }
  text("heading", finished ? "Round robin" : ready ? "Your lab" : j.state==="queued" ? "Waiting for a seat" : "Preparing your workspace");
  text("badge",finished ? "One exercise" : j.position ? "Queue #"+j.position : "Seat "+j.slot);
  text("detail", finished ? (j?.cause ? j.cause+". " : "")+"Predict task order, inspect real timer switches and export your explanation."
    : ready ? "Guest serial console · Wait "+j.wait+" s · Boot "+j.startup+" s"
    : j.position ? (state.user==="standby" && state.reserved ? "Standby opens after the reservation." : "The next available seat will open automatically.")
    : j.state==="stopping" ? "Closing your private guest…" : "Booting a fresh guest…");
  if (!ready) return;
  show("warning",j.warn!==null);
  text("remaining","Idle session ends in "+j.warn+" seconds.");
  const key = j.id+":"+j.prompt;
  el("send").disabled = !j.accepting;
  if (!j.accepting || key===lastPrompt) return;
  lastPrompt=key;
  const prompt = j.transcript.at(-1);
  text("output",j.transcript.slice(0,-1).join("\n").trim());
  el("output").scrollTop = el("output").scrollHeight;
  text("prompt",prompt);
  el("line").focus({preventScroll:true});
  const actions = prompt.startsWith("Commands") ? ["trace","answer","draft","export"]
    : prompt.startsWith("Type open") ? ["open"] : prompt.startsWith("Type run") ? ["run"] : [];
  el("shortcuts").replaceChildren(...actions.map(line=>button(line,()=>send(line))));
}
function send(line) {
  if (line==="end" && !confirm("End this session and discard unsaved work?")) return;
  if (state.job.accepting) action("input",{line,prompt:state.job.prompt});
}
el("access").onsubmit=e=>{e.preventDefault();request("/login",{code:el("code").value});};
el("command").onsubmit=e=>{e.preventDefault();send(el("line").value);};
el("join").onclick=()=>action("join");
el("keep").onclick=()=>action("keep");
el("quit").onclick=()=>{if(confirm("Leave and discard unsaved work?")) action("quit");};
el("logout").onclick=()=>{if(!state.job || confirm("Sign out and close any active session?")) action("logout");};
request("/status");
setInterval(()=>{if(state) request("/status");},1200);
