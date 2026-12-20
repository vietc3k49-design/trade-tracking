// Run from check_local.py. No Chrome or external network. Only a temporary local server.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const sample = require("./markers-2026-12-19.json");
const folder = path.resolve(__dirname, "../chrome-extension-tau");
const source = f => fs.readFileSync(path.join(folder, f), "utf8");
const port = Number(process.argv[2]);
assert(port > 0 && port < 65536 && port !== 8770);
const base = "http://127.0.0.1:" + port;
const events = {addListener(){}, removeListener(){}};
const tabs = new Map();
const storage = {ingestToken:"test-only"};
let posted = null;
const progress = [];
const chrome = {
  storage: {local:{get: async () => storage, set: async x => Object.assign(storage,x)}},
  alarms: {onAlarm:events},
  runtime: {onInstalled:events, onStartup:events, onMessage:events},
  tabs: {
    onUpdated:events, onRemoved:events,
    create:async ({url,active})=>{
      assert.equal(active,false);
      const id = Number(url.match(/shipid:(\d+)$/)[1]);
      tabs.set(id, sample.find(t=>t.shipid===id));
      return {id};
    },
    get:async id=>({id, status:"complete"}),
    remove:async id=>{assert(tabs.delete(id))},
  },
  scripting: {executeScript:async ({target,args,func})=>{
    const row=tabs.get(target.tabId);
    assert.equal(row.shipid,args[0]);
    // Coordinates are recorded; this public-details response is simulated.
    if (func.name === "readPublicVesselDetails") {
      return [{result:{mmsi:row.mmsi,ageLabel:"6 minutes ago"}}];
    }
    return [{result:{shipid:row.shipid,lat:row.lat,lon:row.lon,mmsi:null}}];
  }},
  downloads: {download:async()=>{throw Error("Unexpected download in replay")}},
};
async function localFetch(url, init){
  const route = new URL(url).pathname;
  assert.equal(new URL(url).origin,"http://127.0.0.1:8770");
  assert(["/api/danh-sach","/api/ingest","/api/jobs/progress"].includes(route));
  if (route==="/api/jobs/progress") {
    assert.equal(posted,null);
    progress.push(JSON.parse(init.body));
  }
  if (route==="/api/ingest") posted=JSON.parse(init.body);
  return fetch(base+route,init);
}
const ctx=vm.createContext({
  chrome, console, clearTimeout, setTimeout, clearInterval, setInterval, AbortSignal, fetch:localFetch,
  importScripts:(...scripts)=>scripts.forEach(f=>vm.runInContext(source(f),ctx)),
});
vm.runInContext(source("background.js"),ctx);
async function check(){
  const {vessels} = await (await fetch(base+"/api/danh-sach")).json();
  const backup = JSON.parse(vm.runInContext("JSON.stringify(FALLBACK_VESSELS)",ctx));
  assert.deepEqual(vessels.map(({mmsi,name,shipid})=>({mmsi,name,shipid:shipid?Number(shipid):null})),backup);
  console.log("List matches fallback:", vessels.length, "vessels");
  await ctx.runCycle(4);
  assert.equal(tabs.size,0);
  assert.equal(storage.state.delivered,"server");
  assert.equal(posted.vessels.length,4);
  assert.equal(storage.state.ok,4);
  assert.deepEqual(progress[0],{done:0,total:4,ok:0,errors:0});
  assert.deepEqual(progress.at(-1),{done:4,total:4,ok:4,errors:0});
  for (const [index, row] of posted.vessels.entries()){
    const ref=sample[index];
    for(const k of ["mmsi","name","shipid"]) assert.equal(row[k],ref[k]);
    assert.equal(row.status,"ok");
    assert.equal(row.ais_received_at,posted.collected_at);
    assert.equal(row.lat,Math.round(ref.lat*1e4)/1e4);
    assert.equal(row.lon,Math.round(ref.lon*1e4)/1e4);
    console.log(row.mmsi, row.shipid, row.name, row.lat, row.lon);
  }
  const duplicate = await fetch(base+"/api/ingest",{
    method:"POST",headers:{"Content-Type":"application/json","X-Ingest-Token":"test-only"},
    body:JSON.stringify(posted)
  });
  assert.equal(duplicate.status,200);
  const latest=await (await fetch(base+"/api/runs/latest")).json();
  assert.equal(latest.ok_count,4);
  assert.equal(latest.run_id,posted.run_id);
  const api=await (await fetch(base+"/api/vessels")).json();
  for (const expected of posted.vessels) {
    const row=api.find(r=>r.mmsi===expected.mmsi);
    assert.equal(row.lat,expected.lat);
    assert.equal(row.lon,expected.lon);
    assert.equal(row.shipid,String(expected.shipid));
    assert.equal(row.name,expected.name);
    assert.equal(expected.ais_age_seconds_at_read,360);
    assert.equal(row.ais_position_epoch_ms,Date.parse(expected.ais_age_read_at)-360000);
  }
}
check().catch(e=>{console.error(e); process.exitCode=1;});
