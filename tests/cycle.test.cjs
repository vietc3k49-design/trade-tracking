const fs = require('node:fs'), path=require('node:path'), vm=require('node:vm'), assert=require('node:assert/strict'),test=require('node:test');
const base=process.argv[2]||path.join(__dirname,"..","chrome-extension-tau");
const src=f=>fs.readFileSync(path.join(base,f),'utf8');
const tick=ms=>new Promise(r=>setTimeout(r,ms));
const event=()=>{const listeners=new Set();return {listeners,addListener(f){listeners.add(f)}, removeListener(f){listeners.delete(f)},emit(...a){for(let f of listeners)f(...a)}}};
function fixture(o={}) {
 const st={active:new Set(),storage:{},created:0,peak:0,probes:0,closed:0,posts:0,downloads:0,claims:0,waits:0,progress:[],finished:[],openedAfterClosed:[]};
 const onMessage=event(),onUpdated=event(),onRemoved=event();
 const alarms=new Map(),intervals=new Map();
 let nextInterval=0;
 const chrome={
   runtime:{onInstalled:event(),onStartup:event(),onMessage},alarms:{onAlarm:event(),
     get:async name=>alarms.get(name),create:async(name,options)=>alarms.set(name,options),clear:async name=>alarms.delete(name)},
   storage:{local:{get:async()=>({...st.storage}),set:async d=>{
     if(o.failWorkerState && d.state?.current_vessel && !st.failedWorkerState){
       st.failedWorkerState=true;
       if(o.failWorkerState==='hang') return new Promise(()=>{});
       throw Error('popup state storage unavailable');
     }
     Object.assign(st.storage,d);
   }}},
   tabs:{onUpdated,onRemoved,create:async({url,active})=>{
     assert.equal(active,false);assert.match(url,/\/shipid:\d+$/);const id=++st.created;
     st.openedAfterClosed.push(st.closed);
     if(o.late)await tick(85);
     if(o.onCreate)await o.onCreate(id,url);
     st.active.add(id);st.peak=Math.max(st.peak,st.active.size);return {id};
   },remove:async id=>{
     if(o.retry&&!st.retried){st.retried=true;throw Error('busy')}
     assert.ok(st.active.delete(id));st.closed++;onRemoved.emit(id);
     o.onClose?.(st.closed,id);
   },get:async id=>{
     if(o.onGet) await o.onGet(id);
     if(id===1 && o.firstLoad) await o.firstLoad;
     return {id,status:o.loading?'loading':'complete'};
   }},
   scripting:{executeScript:async({target,func,world,args})=>{
     st.probes++;
     assert.equal(func.name,'readVisibleMarker');assert.equal(world,"MAIN");assert.ok(st.active.has(target.tabId));
     assert.ok(args.every(arg=>arg !== undefined));
     const result={shipid:args[0],lat:17.84251,lon:106.47191,ageLabel:"6 minutes ago"};
     return [{result:o.sample?await o.sample(result,st):result}];
   }},
   downloads:{download:async ({url,filename})=>{
     if(o.downloadHang) return new Promise(()=>{});
     assert.match(filename,/^run-.*\.json$/);st.downloads++;assert.deepEqual(JSON.parse(decodeURIComponent(url.split(',')[1])),st.payload);
   }}
 };
 async function fetch(url,opts){
   if(url.endsWith('/api/danh-sach')) return {ok:false};
   if(url.includes('api.github.com'))return {ok:true,json:async()=>({run_id:'trusted-trigger-1',limit:4})};
   if(url.endsWith('/api/jobs/claim')){
     st.claims++;
     st.claim=JSON.parse(opts.body);
     const claimed=o.onClaim ? await o.onClaim(st.claims,st.claim) : undefined;
     return {ok:true,json:async()=>({jobs:Array.isArray(claimed) ? claimed : (o.jobs || [])})};
   }
   if(url.endsWith('/api/jobs/progress')){
     st.progress.push(JSON.parse(opts.body));
     o.onProgress?.(st.progress.length);
     if(o.progressOffline) throw Error('server disconnected');
     return {ok:true,json:async()=>({ok:true})};
   }
   if(url.endsWith('/api/jobs/wait')){
     st.waits++;
     st.wait=JSON.parse(opts.body);
     if(o.onWait) return await o.onWait(st.waits,opts);
     return {ok:true,json:async()=>({wake:false})};
   }
   if(url.endsWith('/api/jobs/finish')){
     const body=JSON.parse(opts.body);
     st.finished.push(body);
     o.onFinish?.(body);
     return {ok:true,json:async()=>({ok:true})};
   }
   assert.equal(url,'http://127.0.0.1:8770/api/ingest'); assert.equal(opts.method,'POST');st.posts++;st.payload=JSON.parse(opts.body);return {ok:!o.offline}
 }
 const ctx=vm.createContext({chrome,fetch,console:{log(){},warn:console.warn},AbortController,AbortSignal,clearTimeout,
   setTimeout:(f,ms)=>setTimeout(f,(o.firstLoad||o.onGet)&&ms===30000?1000:ms>4000?50:1),
   setInterval:f=>{const id=++nextInterval;intervals.set(id,f);return id;},clearInterval:id=>intervals.delete(id),
   importScripts:(...names)=>names.forEach(n=>vm.runInContext(src(n),ctx))});
 vm.runInContext(src("background.js").replace("SCRIPT_TIMEOUT_MS = 10000","SCRIPT_TIMEOUT_MS = 50")
   .replace("MAP_MARKER_TIMEOUT_MS = 15000","MAP_MARKER_TIMEOUT_MS = 150").replace("PANEL_WAIT_MS = 5000","PANEL_WAIT_MS = "+(o.panelWait??0)),ctx);
 // Tra shipid công khai (tầng 2): mặc định không tìm thấy; test tự đặt o.lookup để giả lập.
 st.lookups=[];st.realLookup=ctx.lookupByNameAndMmsi;
 ctx.lookupByNameAndMmsi=async(name,mmsi,opts)=>{st.lookups.push({name,mmsi,lane:opts?.lane,budget:opts?.deadline-Date.now()});
   return o.lookup?await o.lookup(name,mmsi,opts,st):{error:'Chưa tìm thấy hồ sơ công khai khớp cả tên và MMSI.'};};
 st.run=async limit=>{await ctx.runCycle(limit);assert.equal(onUpdated.listeners.size+onRemoved.listeners.size,0);assert.equal(st.active.size,0);assert.equal(intervals.size,0);assert.equal(st.storage.state.running,false);return st.payload.vessels};
 st.stop=()=>onMessage.emit({type:"stop"},null,()=>{});
 st.status=()=>new Promise(resolve=>onMessage.emit({type:"status"},null,resolve));
 st.sendMessage=(msg,sender=null)=>new Promise(resolve=>onMessage.emit(msg,sender,resolve));
 st.fireAlarm=name=>chrome.alarms.onAlarm.emit({name});
 st.fireHeartbeat=()=>{for(const heartbeat of intervals.values()) heartbeat();};
 st.alarms=alarms;
 st.ctx=ctx;
 return st;
}
const RECORD_KEYS=['mmsi','name','shipid','status','ais_received_at','lat','lon','coordinate_source','speed_kn','course_deg','heading_deg','nav_status','draught_m','origin_port','atd','destination_port','eta','imo','callsign','flag','origin_locode','destination_locode','ais_source'];
test("100 vessels, missing ship ID, 3 parallel tabs, ordered schema and timestamp",async()=>{
 const s=fixture(),vs=await s.run(0);assert.equal(vs.length,100);assert.equal(s.peak,3);assert.equal(s.created,99);assert.equal(s.closed,99);
 assert.equal(vs.filter(v=>v.status==="ok").length,99);
 for(const v of vs){
   if(!v.shipid){assert.equal(v.ais_received_at,null);assert.equal(v.lat,null);continue;}
   assert.equal(v.ais_received_at,s.payload.collected_at);assert.equal(v.lat,17.8425);assert.equal(v.lon,106.4719);
   assert.deepEqual(Object.keys(v),['mmsi','name','shipid','status','ais_received_at','lat','lon','coordinate_source','speed_kn','course_deg','heading_deg','nav_status','draught_m','origin_port','atd','destination_port','eta','imo','callsign','flag','origin_locode','destination_locode','ais_source','position_read_at','ais_age_seconds_at_read']);
 }
 const vifish=vs.find(v=>!v.shipid);
 assert.deepEqual(Object.keys(vifish),[...RECORD_KEYS,'error']);
 assert.equal(vifish.shipid,null);assert.equal(vifish.error,'khong tra duoc shipid: chua tim thay ho so cong khai khop ca ten va MMSI');
 assert.deepEqual(s.lookups.map(l=>[l.name,l.mmsi,l.lane]),[['VIFISH 24','574952599','scheduled']]);
 assert.equal(vs[0].shipid,6659092);assert.equal(s.posts,1);assert.equal(s.downloads,0);
 assert.deepEqual(s.progress[0],{done:0,total:100,ok:0,errors:0});
 assert.ok(s.progress.some(update=>update.done>0 && update.done<100));
 const finalProgress=s.progress.at(-1);
 assert.equal(finalProgress.done,100);
 assert.equal(finalProgress.total,100);
 assert.equal(finalProgress.ok,99);
 assert.equal(finalProgress.errors,1);
 assert.match(finalProgress.last_error,/khong tra duoc shipid/);
 assert.ok(s.progress.every((update,index)=>update.ok+update.errors===update.done &&
   (index===0 || update.done>s.progress[index-1].done)));
});
test("each batch waits for all three vessels before opening the next batch", {timeout:3000}, async()=>{
 let releaseFirst;
 const firstLoad=new Promise(resolve=>{releaseFirst=resolve;});
 let peersFinished;
 const firstPeersClosed=new Promise(resolve=>{peersFinished=resolve;});
 const s=fixture({firstLoad,onClose:count=>{if(count===2) peersFinished();}});
 const run=s.run(11);
 try {
   await firstPeersClosed;
   await tick(20);
   assert.equal(s.created,3,"the unfinished vessel still owns the first batch");
   assert.equal(s.active.size,1);
 } finally {
   releaseFirst();
 }
 const vessels=await run;
 assert.equal(vessels.length,11);
 assert.equal(s.created,11);
 assert.equal(s.closed,11);
 assert.deepEqual(s.openedAfterClosed,[0,0,0,3,3,3,6,6,6,9,9]);
});
for(const mode of ['reject','hang']){
 test(`a popup progress write can ${mode} without interrupting collection or tab cleanup`, {timeout:3000}, async()=>{
   const s=fixture({failWorkerState:mode});
   await s.ctx.runCycle(6);
   assert.equal(s.failedWorkerState,true);
   assert.equal(s.payload.vessels.length,6);
   assert.ok(s.payload.vessels.every(vessel=>vessel.status==='ok'));
   assert.equal(s.created,6);
   assert.equal(s.closed,6);
   assert.equal(s.active.size,0);
   const status=await s.status();
   assert.equal(status.running,false);
   assert.equal(status.done,6);
   assert.deepEqual(s.progress.at(-1),{done:6,total:6,ok:6,errors:0});
 });
}
test("progress heartbeat reports unchanged counts while a batch is waiting", {timeout:3000}, async()=>{
 let releaseFirst;
 const firstLoad=new Promise(resolve=>{releaseFirst=resolve;});
 let reportStarted;
 const startReported=new Promise(resolve=>{reportStarted=resolve;});
 const s=fixture({firstLoad,onProgress:count=>{if(count===1) reportStarted();}});
 const run=s.run(1);
 try {
   await startReported;
   await tick(0);
   s.fireHeartbeat();
   await tick(0);
   assert.equal(s.progress.length,2);
   assert.deepEqual(s.progress[0],{done:0,total:1,ok:0,errors:0});
   assert.equal(s.progress[1].done,0);
   assert.equal(s.progress[1].total,1);
   assert.equal(s.progress[1].ok,0);
   assert.equal(s.progress[1].errors,0);
   assert.match(s.progress[1].current_vessel,/574710294/);
 } finally {
   releaseFirst();
 }
 await run;
 assert.deepEqual(s.progress.at(-1),{done:1,total:1,ok:1,errors:0});
});
test("4-vessel cap + failed POST falls back to same JSON",async()=>{
 const s=fixture({offline:true,progressOffline:true});await s.run(4);assert.equal(s.created,4);assert.equal(s.downloads,1);assert.equal(s.storage.state.samples.length,4);
});
test("trigger limit and deduplication",async()=>{
 const s=fixture();Object.assign(s.storage,{github_token:'dummy',muse_trigger_mode:true});
 await s.ctx.pollTrigger();await tick(35);await s.ctx.pollTrigger();
 // Chờ lượt chạy xong theo điều kiện thay vì một mốc cố định (tránh lỗi ngẫu nhiên khi máy bận).
 for(let i=0;i<100&&(s.posts<1||s.storage.state?.running);i++)await tick(10);
 assert.equal(s.created,4);assert.equal(s.posts,1);
});
test("upgrade clears Chrome's old timer and polls the server for new work",async()=>{
 const s=fixture();
 Object.assign(s.storage,{mvp_initialized:true,auto15:true,muse_trigger_mode:false});
 s.alarms.set('crawl-tau-moi-gio',{periodInMinutes:15});
 await s.ctx.initialize();
 assert.equal(s.claim.scheduled,true);
 assert.equal(s.alarms.get('poll-local-jobs').periodInMinutes,0.5);
 assert.equal(s.alarms.has('crawl-tau-moi-gio'),false);
 assert.equal(s.alarms.has('poll-github-trigger'),false);
 s.fireAlarm('crawl-tau-moi-gio');
 assert.equal(s.created,0);
 s.storage.muse_trigger_mode=true;
 await s.ctx.pollLocalJobs();
 assert.equal(s.claim.scheduled,false);
});
test("a reload checks the queue immediately and a fallback file preserves its scheduled claim",async()=>{
 const job={id:10,kind:'scheduled',claimed_at:1234.5,vessels:[
   {mmsi:'574710294',name:'P1',shipid:'6659092'}, {mmsi:'574952599',name:'VIFISH 24',shipid:null},
 ]};
 const s=fixture({offline:true,jobs:[job]});
 const interrupted={id:10,claimed_at:1233};
 s.storage.active_scheduled_claim=interrupted;
 await s.ctx.initialize();
 assert.deepEqual(s.claim.interrupted,interrupted);
 assert.equal(s.created,1);
 assert.equal(s.closed,1);
 assert.equal(s.payload.vessels[1].shipid,null);
 assert.equal(s.payload.scheduled_job_id,job.id);
 assert.equal(s.payload.scheduled_claimed_at,job.claimed_at);
 assert.equal(s.downloads,1);
 assert.equal(s.storage.active_scheduled_claim,null);
});
test("block stops queue and closes all tabs, no sparse records",async()=>{
 const s=fixture({sample:()=>({error:'blocked'})});const vs=await s.run(25);assert(s.created>=1&&s.created<=5);assert.equal(s.closed,s.created);assert(s.storage.state.blocked);assert(s.storage.source_blocked);assert.equal(vs.length,25);assert(vs.every(v=>v.status==='error'&&v.lat===null&&v.ais_received_at===null));
});
test("stop during load",async()=>{
 const s=fixture({loading:true});let p=s.run(17);await tick(3);s.stop();const vs=await p;assert.equal(s.closed,3);assert.equal(vs.length,17);assert(vs.every(v=>v.error==='da dung boi nguoi dung'));assert(s.storage.state.cancelled);
 const stopProgress=s.progress.at(-1);
 assert.equal(stopProgress.done,3);
 assert.equal(stopProgress.total,17);
 assert.equal(stopProgress.ok,0);
 assert.equal(stopProgress.errors,3);
 assert.equal(stopProgress.reason,'cancelled');
 assert.match(stopProgress.last_error,/da dung boi nguoi dung/);
});
test('late tab creation closes even after create timeout',async()=>{
 const s=fixture({late:true});const [v]=await s.run(1);assert.match(v.error,/timeout create/);await tick(48);assert.equal(s.closed,1);assert.equal(s.active.size,0);
});
for(const [name,opts] of Object.entries({
 'load timeout':{loading:true},'script timeout':{sample:()=>new Promise(()=>{})},
 'wrong MMSI':{sample:v=>({...v,mmsi:"900000000"})},'wrong ship ID':{sample:v=>({...v,shipid:1})},
 'outside valid lat/lon range':{sample:v=>({...v,lat:91})},
 'NaN':{sample:v=>({...v,lon:NaN})}, 'changing anchor':{sample:(v,s)=>({...v,lon:s.probes/1000})},
 'missing marker':{sample:()=>({error:"marker missing"})}, 'script error':{sample:()=>{throw Error("removed")}}
})){
 test(name,async()=>{const s=fixture(opts);const [v]=await s.run(1);assert.equal(s.closed,1);assert.equal(v.status,'error');assert.equal(v.lat,null);assert.equal(v.lon,null);assert.equal(v.ais_received_at,null);});
}
test('stablePosition preserves explicit no-marker/duplicate errors without timeout prefix and prefixes unstable marker',async()=>{
 const sMissing=fixture({sample:()=>({error:'khong co dau tau tren ban do'})});
 const [vMissing]=await sMissing.run(1);
 assert.equal(vMissing.status,'error');
 assert.equal(vMissing.error,'khong co dau tau tren ban do');

 const sDup=fixture({sample:()=>({error:'co nhieu dau tau trung shipid'})});
 const [vDup]=await sDup.run(1);
 assert.equal(vDup.status,'error');
 assert.equal(vDup.error,'co nhieu dau tau trung shipid');

 const sUnstable=fixture({sample:(v,s)=>({...v,lon:s.probes/1000})});
 const [vUnstable]=await sUnstable.run(1);
 assert.equal(vUnstable.status,'error');
 assert.equal(vUnstable.error,'timeout: dau tau chua on dinh');
});
test('temporary missing marker resets first sample, retries tab close',async()=>{
 // Không có bảng tàu: từ v2.6.4 đọc tiếp tới hạn chung nên số lần đọc ≥ 4 (trước là đúng 4).
 const s=fixture({sample:(v,s)=>s.probes===2?{error:'loading'}:v,retry:true});const [v]=await s.run(1);assert.ok(s.probes>=4,String(s.probes));assert.equal(s.closed,1);assert.equal(v.status,'ok');
});
test('timed-out tabs.create releases tabsCreating and closes late orphaned tabs', {timeout:3000}, async()=>{
 let releaseLate;
 const lateGate=new Promise(resolve=>{releaseLate=resolve;});
 const s=fixture({onCreate:id=>id<=5?lateGate:undefined});
 const vs=await s.run(6);
 assert.equal(vs.length,6);
 assert.ok(vs.slice(0,5).every(v=>v.status==='error' && /timeout create/.test(v.error)));
 assert.equal(vs[5].status,'ok');
 releaseLate();
 await tick(20);
 assert.equal(s.closed,6);
 assert.equal(s.active.size,0);
});
test('timed-out downloads.download after failed ingest resets running and records download_timeout', {timeout:3000}, async()=>{
 const s=fixture({offline:true,downloadHang:true});
 const vs=await s.run(1);
 assert.equal(vs.length,1);
 assert.equal(vs[0].status,'ok');
 assert.equal(s.downloads,0);
 assert.equal(s.storage.state.running,false);
 assert.equal(s.storage.state.delivered,null);
 assert.equal(s.storage.state.status_reason,'download_timeout');
 assert.match(s.storage.state.last_error,/timeout download/);
 const status=await s.status();
 assert.equal(status.running,false);
});
test('lookup job enriches verified candidate coordinates, closes tab, and posts only to /api/jobs/finish', async()=>{
 const job={id:42,kind:'lookup',target:'P1',mmsi:'574710294'};
 const s=fixture({jobs:[job]});
 s.ctx.lookupVessel=async()=>({candidates:[{shipid:6659092,name:'P1',mmsi:'574710294',verified:true}]});
 await s.ctx.pollLocalJobs();
 assert.equal(s.created,1);
 assert.equal(s.closed,1);
 assert.equal(s.active.size,0);
 assert.equal(s.posts,0);
 assert.equal(s.finished.length,1);
 assert.equal(s.finished[0].id,42);
 assert.equal(s.finished[0].candidates.length,1);
 const [c]=s.finished[0].candidates;
 assert.equal(c.lat,17.8425);
 assert.equal(c.lon,106.4719);
 assert.equal(typeof c.position_read_at,'string');
 assert.ok(c.position_read_at.length>0);
 assert.equal(c.ais_age_seconds_at_read,360);
 assert.equal(c.position_error,null);
});
test('lookup job preserves candidate with null coords and position_error when marker read fails', async()=>{
 const job={id:43,kind:'lookup',target:'P1',mmsi:'574710294'};
 const s=fixture({jobs:[job],sample:()=>({error:'marker missing'})});
 s.ctx.lookupVessel=async()=>({candidates:[{shipid:6659092,name:'P1',mmsi:'574710294',verified:true}]});
 await s.ctx.pollLocalJobs();
 assert.equal(s.created,1);
 assert.equal(s.closed,1);
 assert.equal(s.active.size,0);
 assert.equal(s.posts,0);
 assert.equal(s.finished.length,1);
 assert.equal(s.finished[0].id,43);
 assert.equal(s.finished[0].candidates.length,1);
 const [c]=s.finished[0].candidates;
 assert.equal(c.shipid,6659092);
 assert.equal(c.name,'P1');
 assert.equal(c.mmsi,'574710294');
 assert.equal(c.lat,null);
 assert.equal(c.lon,null);
 assert.equal(c.position_read_at,null);
 assert.equal(c.ais_age_seconds_at_read,null);
 assert.equal(typeof c.position_error,'string');
 assert.ok(c.position_error.length>0);
});
test('poll_now from local origin triggers immediate pollLocalJobs and rejects untrusted sender', async()=>{
 const s=fixture();
 const denied=await s.sendMessage({type:'poll_now'},{tab:{id:1},url:'https://example.com/'});
 assert.deepEqual({...denied},{ok:false,reason:'forbidden_sender'});
 await tick(10);
 assert.equal(s.claims,0);
 const allowed=await s.sendMessage({type:'poll_now'},{tab:{id:2},url:'http://127.0.0.1:8770/'});
 assert.deepEqual({...allowed},{ok:true,busy:false,queued:false});
 await tick(10);
 assert.equal(s.claims,1);
});
test('poll_now while busy coalesces via pendingWake into one follow-up claim', {timeout:3000}, async()=>{
 let releaseFirst,firstStarted;
 const firstGate=new Promise(r=>{releaseFirst=r;});
 const started=new Promise(r=>{firstStarted=r;});
 const s=fixture({onClaim:async n=>{if(n===1){firstStarted();await firstGate;}}});
 const firstPoll=s.ctx.pollLocalJobs();
 await started;
 const w1=await s.sendMessage({type:'poll_now'},{tab:{id:1},url:'http://127.0.0.1:8770/'});
 const w2=await s.sendMessage({type:'poll_now'},{tab:{id:1},url:'http://127.0.0.1:8770/'});
 assert.deepEqual({...w1},{ok:true,busy:true,queued:true});
 assert.deepEqual({...w2},{ok:true,busy:true,queued:true});
 assert.equal(s.claims,1);
 releaseFirst();
 await firstPoll;
 await tick(15);
 assert.equal(s.claims,2);
});
test('wake-bridge forwards only ais-wake from same window and local origin', ()=>{
 const listeners=[],sent=[];
 const win={addEventListener(type,fn){if(type==='message')listeners.push(fn);}};
 const ctx=vm.createContext({
   window:win,
   chrome:{runtime:{id:'ext-1',lastError:null,sendMessage(msg,cb){sent.push({...msg});cb?.();}}},
 });
 vm.runInContext(src('wake-bridge.js'),ctx);
 assert.equal(listeners.length,1);
 const [onMsg]=listeners;
 onMsg({source:{},origin:'http://127.0.0.1:8770',data:{type:'ais-wake'}});
 onMsg({source:win,origin:'https://example.com',data:{type:'ais-wake'}});
 onMsg({source:win,origin:'http://127.0.0.1:8770',data:{type:'other'}});
 onMsg({source:win,origin:'http://127.0.0.1:8770',data:null});
 assert.equal(sent.length,0);
 onMsg({source:win,origin:'http://127.0.0.1:8770',data:{type:'ais-wake'}});
 assert.deepEqual(sent,[{type:'poll_now'}]);
});
test('idle waitForLocalJob keeps running false and stop or poll_now aborts wait cleanly', {timeout:3000}, async()=>{
 const makePendingWait=()=>{
   let entered,signal;
   const started=new Promise(r=>{entered=r;});
   const onWait=(n,opts)=>{
     if(n>1) return {ok:true,json:async()=>({wake:false})};
     signal=opts.signal;
     entered();
     return new Promise((_,reject)=>{
       if(signal.aborted) return reject(signal.reason || Error('aborted'));
       signal.addEventListener('abort',()=>reject(signal.reason || Error('aborted')),{once:true});
     });
   };
   return {started,onWait,getSignal:()=>signal};
 };
 const wStop=makePendingWait();
 const s1=fixture({onWait:wStop.onWait});
 const p1=s1.ctx.waitForLocalJob();
 await wStop.started;
 assert.equal((await s1.status()).running,false);
 s1.stop();
 await p1;
 assert.equal(wStop.getSignal().aborted,true);
 assert.equal(s1.claims,0);

 const wPoll=makePendingWait();
 const s2=fixture({onWait:wPoll.onWait});
 const p2=s2.ctx.waitForLocalJob();
 await wPoll.started;
 assert.equal((await s2.status()).running,false);
 const res=await s2.sendMessage({type:'poll_now'},{tab:{id:1},url:'http://127.0.0.1:8770/'});
 assert.deepEqual({...res},{ok:true,busy:false,queued:false});
 await p2;
 await tick(15);
 assert.equal(wPoll.getSignal().aborted,true);
 assert.equal(s2.claims,1);
});
test('waitForLocalJob returning wake true immediately invokes /api/jobs/claim', async()=>{
 const s=fixture({onWait:async n=>({ok:true,json:async()=>({wake:n===1})})});
 await s.ctx.waitForLocalJob();
 await tick(15);
 assert.equal(s.claims,1);
});
test('waitForLocalJob does not busy-loop on HTTP 404 or immediate wake false', async()=>{
 const s404=fixture({onWait:async()=>({ok:false,status:404,json:async()=>({})})});
 await s404.ctx.waitForLocalJob();
 await tick(30);
 assert.equal(s404.waits,1);
 assert.equal(s404.claims,0);

 const sFalse=fixture({onWait:async()=>({ok:true,json:async()=>({wake:false})})});
 await sFalse.ctx.waitForLocalJob();
 await tick(30);
 assert.equal(sFalse.waits,1);
 assert.equal(sFalse.claims,0);
});
test('poll_now during scheduled run executes priority lookup concurrently without exceeding MAX_PARALLEL or closing scheduled tabs', {timeout:3000}, async()=>{
 const scheduledVessels=Array.from({length:6},(_,i)=>({mmsi:`57471029${i}`,name:`S${i+1}`,shipid:6659091+i}));
 const scheduledJob={id:77,kind:'scheduled',claimed_at:1000,vessels:scheduledVessels};
 const lookupJob={id:99,kind:'lookup',target:'PRIORITY',mmsi:'574999001'};
 let releaseHeld,releaseFifth,allFiveOpen,lookupClaimed,lookupFinished,priorityTabSeen;
 const heldGate=new Promise(r=>{releaseHeld=r;});
 const fifthGate=new Promise(r=>{releaseFifth=r;});
 const fiveOpen=new Promise(r=>{allFiveOpen=r;});
 const claimed=new Promise(r=>{lookupClaimed=r;});
 const finished=new Promise(r=>{lookupFinished=r;});
 const prioritySeen=new Promise(r=>{priorityTabSeen=r;});
 const scheduledTabIds=[];
 const priorityTabIds=[];
 const closedIds=[];
 let scheduledDone=false;
 let activeWhenPriorityOpened=0;
 let scheduledAliveAtLookupFinish=false;
 let closedBeforeLookupFinish=[];
 let priorityClaims=0;
 const s=fixture({
   onCreate:(id,url)=>{
     if(/\/shipid:999000\d+$/.test(url)) priorityTabIds.push(id);
     else if(scheduledTabIds.length<3) scheduledTabIds.push(id);
   },
   onGet:async id=>{
     if(s.active.size===3 && scheduledTabIds.length===3) allFiveOpen();
     if(scheduledTabIds.slice(0,2).includes(id)) await heldGate;
     else if(id===scheduledTabIds[2]) await fifthGate;
     else if(priorityTabIds.includes(id)){
       activeWhenPriorityOpened=s.active.size;
       priorityTabSeen();
     }
   },
   onClose:(_count,id)=>{closedIds.push(id);},
   onClaim:(_n,body)=>{
     if(body?.priority_only){
       priorityClaims++;
       if(priorityClaims===1){lookupClaimed();return [lookupJob];}
       return [];
     }
     return [];
   },
   onFinish:()=>{
     scheduledAliveAtLookupFinish=!scheduledDone && scheduledTabIds.slice(0,2).every(id=>s.active.has(id));
     closedBeforeLookupFinish=closedIds.slice();
     lookupFinished();
   },
 });
 s.ctx.lookupVessel=async()=>({candidates:[
   {shipid:9990001,name:'LOOKUP 1',mmsi:'574999001',verified:true},
   {shipid:9990002,name:'LOOKUP 2',mmsi:'574999002',verified:true},
 ]});
 const scheduledRun=s.ctx.runCycle(0,scheduledVessels,scheduledJob).then(res=>{scheduledDone=true;return res;});
 try {
   await fiveOpen;
   const resp=await s.sendMessage({type:'poll_now'},{tab:{id:1},url:'http://127.0.0.1:8770/'});
   assert.deepEqual({...resp},{ok:true,busy:true,parallel:true,queued:true});
   await claimed;
   assert.equal(scheduledDone,false);
   releaseFifth();
   await prioritySeen;
   assert.ok(activeWhenPriorityOpened<=3,`expected <= 3 open tabs, got ${activeWhenPriorityOpened}`);
   await finished;
   assert.equal(scheduledDone,false,'lookup must finish before scheduled run ends');
   assert.equal(scheduledAliveAtLookupFinish,true,'closeLaneTabs("priority") must leave scheduled tabs untouched');
   assert.deepEqual(scheduledTabIds.slice(0,2).filter(id=>closedBeforeLookupFinish.includes(id)),[]);
   assert.ok(priorityTabIds.length===2 && priorityTabIds.every(id=>closedBeforeLookupFinish.includes(id)));
 } finally {
   releaseFifth();
   releaseHeld();
 }
 await scheduledRun;
 assert.equal(scheduledDone,true);
 assert.equal(s.active.size,0);
 assert.equal(s.created,8);
 assert.equal(s.closed,8);
 assert.ok(s.peak<=3,`peak open tabs exceeded MAX_PARALLEL: ${s.peak}`);
 assert.equal(s.peak,3);
 assert.equal(s.payload.vessels.length,6);
 assert.ok(s.payload.vessels.every(v=>v.status==='ok'));
 assert.equal(s.finished.length,1);
 assert.equal(s.finished[0].id,99);
 assert.ok(s.finished[0].candidates.every(c=>Number.isFinite(c.lat)&&Number.isFinite(c.lon)&&c.position_error===null));
 assert.equal(s.storage.state.running,false);
});
test('crawlOne backfills missing vessel names via fetchPublicDetails and skips name lookup when already real', async()=>{
 const calls=[];
 const s=fixture({sample:v=>v});
 s.ctx.fetchPublicDetails=async(shipid,requireAge,requireName)=>{
   calls.push({shipid,requireAge,requireName});
   return {mmsi:'574710294',name:'BIEN DONG 01',age:120,readAt:'2026-12-20T03:00:00.000Z'};
 };
 for(const badName of ['','574710294','Tàu · 574710294','Vessel 574710294']){
   calls.length=0;
   const rec=await s.ctx.crawlOne({mmsi:'574710294',name:badName,shipid:6659092});
   assert.equal(rec.status,'ok');
   assert.equal(rec.name,'BIEN DONG 01');
   assert.deepEqual(calls,[{shipid:6659092,requireAge:false,requireName:true}]);
 }
 calls.length=0;
 const realRec=await s.ctx.crawlOne({mmsi:'574710294',name:'P1',shipid:6659092});
 assert.equal(realRec.status,'ok');
 assert.equal(realRec.name,'P1');
 assert.equal(calls.length,0);

 const sNoAge=fixture({sample:v=>({...v,ageLabel:null})});
 const ageCalls=[];
 sNoAge.ctx.fetchPublicDetails=async(shipid,requireAge,requireName)=>{
   ageCalls.push({shipid,requireAge,requireName});
   return {mmsi:'574710294',name:'SHOULD NOT REPLACE',age:90,readAt:'2026-12-20T03:00:00.000Z'};
 };
 const ageRec=await sNoAge.ctx.crawlOne({mmsi:'574710294',name:'P1',shipid:6659092});
 assert.equal(ageRec.status,'ok');
 assert.equal(ageRec.name,'P1');
 assert.equal(ageRec.ais_age_seconds_at_read,90);
 assert.deepEqual(ageCalls,[{shipid:6659092,requireAge:true,requireName:false}]);
});
test('crawlOne reads the vessel type only when the server marks it missing, panel first then one profile fallback', {timeout:3000}, async()=>{
 const panel='EN MAY\nBulk Carrier\nIMO 9789829\nMMSI 636017372\nCall Sign D5KO9';
 const vessel={mmsi:'636017372',name:'EN MAY',shipid:5210340};
 const details=[];
 const stub=(s,vesselType)=>{s.ctx.fetchPublicDetails=async(...args)=>{details.push(args);return {mmsi:'636017372',name:'EN MAY',age:60,readAt:'2026-12-20T03:00:00.000Z',vesselType};};return s;};

 // Server cũ hoặc tàu đã có nhãn: không đọc bảng tàu, không mở hồ sơ, không thêm khóa.
 const plain=stub(fixture({sample:v=>({...v,panelText:panel})}),'Bulk Carrier');
 const noKey=await plain.ctx.crawlOne(vessel);
 assert.equal(noKey.status,'ok');
 assert.equal('vessel_type' in noKey,false);
 const known=await plain.ctx.crawlOne({...vessel,vessel_type:'Bulk Carrier'});
 assert.equal('vessel_type' in known,false);
 assert.equal(details.length,0);

 // Thiếu nhãn và bảng tàu có nhãn đúng MMSI: lấy ngay trên tab bản đồ.
 const fromPanel=await plain.ctx.crawlOne({...vessel,vessel_type:null});
 assert.equal(fromPanel.vessel_type,'Bulk Carrier');
 assert.equal(fromPanel.lat,17.8425);
 assert.equal(details.length,0);

 // Bảng tàu của tàu khác: giữ tọa độ, đọc nhãn từ hồ sơ công khai.
 const other=stub(fixture({sample:v=>({...v,panelText:panel.replace('636017372','111111111')})}),'Bulk Carrier');
 const fromDetails=await other.ctx.crawlOne({...vessel,vessel_type:null});
 assert.equal(fromDetails.status,'ok');
 assert.equal(fromDetails.vessel_type,'Bulk Carrier');
 assert.deepEqual(details,[[5210340,false,false,true]]);

 // Hồ sơ cũng không có nhãn: vẫn trả tọa độ và không mở hồ sơ lần hai cho cùng tàu.
 details.length=0;
 const blank=stub(fixture({}),null);
 const first=await blank.ctx.crawlOne({...vessel,vessel_type:null});
 const second=await blank.ctx.crawlOne({...vessel,vessel_type:null});
 assert.equal(first.status,'ok');
 assert.equal('vessel_type' in first,false);
 assert.equal(second.status,'ok');
 assert.equal(details.length,1);
 assert.equal(blank.active.size,0);
});

// Từ v2.6.0: bảng tàu công khai được đọc mỗi lượt, chỉ nhận khi MMSI khớp.
const FULL_PANEL=`XIN DAN DONG
Container Ship
IMO 9312597 · MMSI 413153000 · Call Sign BPBY
China
Latest AIS information
AIS Roaming 2h 31mins ago
Navigational status Underway using Engine
Load status Upgrade to unlock
Draught 12 m
Speed 17.5 kn
Wind -
Heading | Course 268 ° | 268 °
Lat/Long Upgrade to unlock
Vessel LT 20 Dec '26 19:52 (UTC-11)
Current voyage
Seattle US SEA
CN TXG Tianjin
ATD 13 Dec '26 05:54 (UTC-8)
Rep. ETA 31 Dec '26 13:00 (UTC+8)
Calc. ETA Upgrade to unlock`;
const XIN={mmsi:'413153000',name:'XIN DAN DONG',shipid:123456};
test('crawlOne reads public panel fields on every crawl and keeps marker coordinates', {timeout:3000}, async()=>{
 const wants=[];
 const s=fixture({sample:(v,st)=>({...v,panelText:FULL_PANEL})});
 const exec=s.ctx.chrome.scripting.executeScript;
 s.ctx.chrome.scripting.executeScript=async opts=>{wants.push(opts.args[2]);return exec(opts);};
 const details=[];s.ctx.fetchPublicDetails=async(...a)=>{details.push(a);return null;};
 const r=await s.ctx.crawlOne({...XIN,vessel_type:'Container Ship'});
 assert.equal(r.status,'ok');
 assert.equal(r.lat,17.8425);assert.equal(r.lon,106.4719);assert.equal(r.coordinate_source,'marinetraffic_map');
 assert.equal(r.ais_received_at,null,'crawlOne khong dat ais_received_at');
 assert.equal(r.speed_kn,17.5);assert.equal(r.course_deg,268);assert.equal(r.heading_deg,268);
 assert.equal(r.nav_status,'Underway using Engine');assert.equal(r.draught_m,12);
 assert.equal(r.origin_port,'Seattle');assert.equal(r.origin_locode,'US SEA');
 assert.equal(r.destination_port,'Tianjin');assert.equal(r.destination_locode,'CN TXG');
 assert.equal(r.atd,'2026-12-13T05:54:00-08:00');assert.equal(r.eta,'2026-12-31T13:00:00+08:00');
 assert.equal(r.imo,'9312597');assert.equal(r.callsign,'BPBY');assert.equal(r.flag,'China');assert.equal(r.ais_source,'Roaming');
 assert.equal('panel_text' in r,false,'v2.6.1: khong gui chu bang tau');
 assert.deepEqual(Object.keys(r),[...RECORD_KEYS,'position_read_at','ais_age_seconds_at_read']);
 assert.equal(r.ais_age_seconds_at_read,360,'tuoi AIS cua ban do van uu tien');
 assert.equal('vessel_type' in r,false,'tau da co nhan: khong them khoa vessel_type');
 assert.ok(wants.length>0 && wants.every(w=>w===true));
 assert.equal(details.length,0);
 // Thiếu nhãn: lấy nhãn từ cùng bảng.
 const typed=await s.ctx.crawlOne({...XIN,vessel_type:null});
 assert.equal(typed.vessel_type,'Container Ship');assert.equal(typed.speed_kn,17.5);
 assert.equal(s.active.size,0);
});
test('panel AIS age fills a missing map age and avoids the profile tab', {timeout:3000}, async()=>{
 const s=fixture({sample:v=>({...v,ageLabel:null,panelText:FULL_PANEL})});
 const details=[];s.ctx.fetchPublicDetails=async(...a)=>{details.push(a);return null;};
 const r=await s.ctx.crawlOne(XIN);
 assert.equal(r.ais_age_seconds_at_read,2*3600+31*60);
 assert.equal(details.length,0);
});
test('panel of another MMSI leaves every panel field null', {timeout:3000}, async()=>{
 const s=fixture({sample:v=>({...v,panelText:FULL_PANEL.replace('413153000','574710294')})});
 s.ctx.fetchPublicDetails=async()=>null;
 const r=await s.ctx.crawlOne(XIN);
 assert.equal(r.status,'ok');assert.equal(r.lat,17.8425);
 for(const k of ['speed_kn','course_deg','heading_deg','nav_status','draught_m','origin_port','atd','destination_port','eta',
   'imo','callsign','flag','origin_locode','destination_locode','ais_source'])assert.equal(r[k],null,k);
 assert.equal('panel_text' in r,false);
 const none=await fixture({}).ctx.crawlOne(XIN);
 assert.equal(none.status,'ok');assert.equal('panel_text' in none,false);assert.equal(none.speed_kn,null);
});
test('stablePosition waits for the voyage part of the panel within the marker budget', {timeout:3000}, async()=>{
 const header=FULL_PANEL.split('\nLatest AIS information')[0];
 const partial=FULL_PANEL.split('\nCurrent voyage')[0];
 const s=fixture({panelWait:140,sample:(v,st)=>({...v,panelText:st.probes<=2?header:st.probes<=4?partial:FULL_PANEL})});
 const r=await s.ctx.crawlOne(XIN);
 assert.equal(r.status,'ok');
 assert.equal(r.destination_port,'Tianjin');assert.equal(r.eta,'2026-12-31T13:00:00+08:00');
 assert.ok(s.probes>=6,'doc lai den khi bang khong doi giua hai lan');
 // Bảng không bao giờ đầy đủ: hết hạn chờ vẫn trả tọa độ với phần đã đọc được.
 const t=fixture({sample:v=>({...v,panelText:header})});
 const r2=await t.ctx.crawlOne(XIN);
 assert.equal(r2.status,'ok');assert.equal(r2.lat,17.8425);assert.equal(r2.imo,'9312597');assert.equal(r2.speed_kn,null);
 // Bảng chưa có hành trình mà không đổi qua 3 lần đọc: KHÔNG trả sớm (lỗi THUAN TRUNG 16 ngày 21/12),
 // chờ tới hết PANEL_WAIT_MS rồi mới dùng phần đã đọc được.
 const small=fixture({panelWait:140,sample:v=>({...v,panelText:partial})});
 const r3=await small.ctx.crawlOne(XIN);
 assert.equal(r3.speed_kn,17.5);assert.equal(r3.origin_port,null);assert.ok(small.probes>3,String(small.probes));
 // Hành trình hiện muộn (sau 4 lần đọc bảng thiếu không đổi) vẫn được đọc.
 const late=fixture({panelWait:140,sample:(v,st)=>({...v,panelText:st.probes<=4?partial:FULL_PANEL})});
 const r4=await late.ctx.crawlOne(XIN);
 assert.equal(r4.destination_port,'Tianjin');assert.ok(r4.origin_port,'co cang di');
 // Một lần executeScript treo SAU khi tọa độ đã ổn định (RAP GHE 38 ngày 21/12): vẫn trả tọa độ.
 const hung=fixture({panelWait:140,sample:(v,st)=>st.probes===3?new Promise(()=>{}):({...v,panelText:partial})});
 const r5=await hung.ctx.crawlOne(XIN);
 assert.equal(r5.status,'ok');assert.equal(r5.lat,17.8425);assert.equal(r5.speed_kn,17.5);
 // v2.6.4: chưa thấy bảng nào thì chờ tới hạn chung (không dừng ở PANEL_WAIT_MS); bản ghi không thêm khóa.
 const nopanel=fixture({panelWait:20,sample:v=>({...v,panelText:null})});
 const r7=await nopanel.ctx.crawlOne(XIN);
 assert.equal(r7.status,'ok');assert.equal(r7.lat,17.8425);assert.equal(r7.speed_kn,null);
 assert.equal('panel_note' in r7,false);assert.ok(nopanel.probes>=5,String(nopanel.probes));
 // Lần đọc chậm sau khi ổn định, bảng đủ hiện ở lần sau: vẫn lấy được bảng.
 const lateHung=fixture({panelWait:20,sample:(v,st)=>st.probes===3?new Promise(r=>setTimeout(()=>r({...v,panelText:null}),40)):({...v,panelText:st.probes<3?null:FULL_PANEL})});
 const r8=await lateHung.ctx.crawlOne(XIN);
 assert.equal(r8.destination_port,'Tianjin');
 // Treo TRƯỚC khi ổn định và treo mãi: vẫn là lỗi timeout marker (nhóm tab_timeout) như cũ.
 const dead=fixture({sample:()=>new Promise(()=>{})});
 await assert.rejects(dead.ctx.crawlOne(XIN),/timeout marker/);
});

// v2.6.1 (tầng 2): tàu chỉ có MMSI + tên thì tra shipid công khai trước khi mở bản đồ.
const NO_ID={mmsi:'574952599',name:'VIFISH 24',shipid:null};
const unique=(shipid=7001234)=>async(name,mmsi)=>({candidates:[{shipid:String(shipid),name,mmsi}]});
test('missing shipid + unique public lookup: crawl with that shipid and return it in the record', {timeout:3000}, async()=>{
 const urls=[];
 const s=fixture({lookup:unique(),onCreate:(id,url)=>urls.push(url)});
 const r=await s.ctx.crawlOne(NO_ID);
 assert.equal(r.status,'ok');
 assert.equal(r.shipid,7001234);assert.equal(typeof r.shipid,'number');
 assert.equal(r.lat,17.8425);assert.equal(r.lon,106.4719);
 assert.deepEqual(urls,['https://www.marinetraffic.com/en/ais/home/zoom:17/shipid:7001234']);
 assert.deepEqual(Object.keys(r),[...RECORD_KEYS,'position_read_at','ais_age_seconds_at_read']);
 assert.equal('panel_text' in r,false);
 assert.equal(s.lookups.length,1);
 assert.equal(s.lookups[0].lane,'scheduled');
 assert.ok(s.lookups[0].budget>0 && s.lookups[0].budget<=90000,'co han chung cho viec tra');
 assert.equal(s.active.size,0);
 // Bộ nhớ đệm: cùng tàu trong cùng service worker không tra lại.
 const again=await s.ctx.crawlOne(NO_ID,'priority');
 assert.equal(again.status,'ok');assert.equal(again.shipid,7001234);
 assert.equal(s.lookups.length,1);
 assert.equal(s.created,2);
});
test('scheduled cycle sends the resolved shipid to ingest and keeps record order', {timeout:3000}, async()=>{
 const s=fixture({lookup:unique(8123456)});
 await s.ctx.runCycle(0,[{mmsi:'574710294',name:'P1',shipid:6659092},{...NO_ID}]);
 const [a,b]=s.payload.vessels;
 assert.equal(a.status,'ok');assert.equal(a.shipid,6659092);
 assert.equal(b.status,'ok');assert.equal(b.shipid,8123456);
 assert.equal(b.ais_received_at,s.payload.collected_at);
 for(const v of s.payload.vessels){
   assert.deepEqual(Object.keys(v),[...RECORD_KEYS,'position_read_at','ais_age_seconds_at_read']);
 }
 assert.ok(!JSON.stringify(s.payload).includes('panel_text'));
 assert.equal(s.lookups.length,1);assert.equal(s.created,2);assert.equal(s.active.size,0);
});
test('lookup error: error record with shipid null, no map tab, failure cached for 6 hours', {timeout:3000}, async()=>{
 const s=fixture({lookup:async()=>({error:'Có nhiều hồ sơ khớp cả tên và MMSI.'})});
 const r=await s.ctx.crawlOne(NO_ID);
 assert.equal(r.status,'error');
 assert.equal(r.error,'khong tra duoc shipid: co nhieu ho so khop ca ten va MMSI');
 assert.match(r.error,/^[\x20-\x7e]+$/,'loi ASCII');
 assert.equal(r.shipid,null);assert.equal(r.lat,null);assert.equal(r.ais_received_at,null);
 assert.deepEqual(Object.keys(r),[...RECORD_KEYS,'error']);
 assert.equal(s.created,0,'khong mo tab ban do');
 // Lần sau trong 6 giờ: không tra lại, vẫn báo cùng lý do.
 const again=await s.ctx.crawlOne(NO_ID);
 assert.equal(again.error,r.error);
 assert.equal(s.lookups.length,1);
 assert.equal(s.created,0);
 // Lưu vào storage để worker khởi động lại vẫn nhớ.
 const saved=s.storage.shipid_lookup_failed;
 assert.ok(saved && saved['574952599|VIFISH 24']);
 assert.equal(saved['574952599|VIFISH 24'].reason,'co nhieu ho so khop ca ten va MMSI');
 // Worker mới (bộ nhớ trống) đọc lại lỗi đã lưu, không tra lại.
 const fresh=fixture({lookup:unique()});
 fresh.storage.shipid_lookup_failed=JSON.parse(JSON.stringify(saved));
 const r2=await fresh.ctx.crawlOne(NO_ID);
 assert.equal(r2.error,r.error);assert.equal(fresh.lookups.length,0);assert.equal(fresh.created,0);
 // Hết 6 giờ thì tra lại.
 const old=fixture({lookup:unique()});
 old.storage.shipid_lookup_failed={'574952599|VIFISH 24':{at:Date.now()-6*3600*1000-1,reason:'x'}};
 const r3=await old.ctx.crawlOne(NO_ID);
 assert.equal(r3.status,'ok');assert.equal(old.lookups.length,1);
});
test('thrown lookup and non-unique result become error records; tab-capacity errors are not cached', {timeout:3000}, async()=>{
 const many=fixture({lookup:async(name,mmsi)=>({candidates:[{shipid:1,name,mmsi},{shipid:2,name,mmsi}]})});
 const m=await many.ctx.crawlOne(NO_ID);
 assert.equal(m.error,'khong tra duoc shipid: nhieu ket qua');assert.equal(many.created,0);
 const bad=fixture({lookup:async(name,mmsi)=>({candidates:[{shipid:'abc',name,mmsi}]})});
 assert.equal((await bad.ctx.crawlOne(NO_ID)).error,'khong tra duoc shipid: shipid khong hop le');
 let calls=0;
 const busy=fixture({lookup:async()=>{calls++;throw Error('Da du 3 tab thu thap');}});
 const b1=await busy.ctx.crawlOne(NO_ID);
 assert.equal(b1.error,'khong tra duoc shipid: da du 3 tab thu thap');
 await busy.ctx.crawlOne(NO_ID);
 assert.equal(calls,2,'loi tam thoi khong giu 6 gio');
 assert.equal(busy.created,0);
});
test('no lookup without a 9-digit MMSI and a real name', {timeout:3000}, async()=>{
 const s=fixture({lookup:unique()});
 for(const v of [{mmsi:'574952599',name:'',shipid:null},{mmsi:'574952599',name:'574952599',shipid:null},
   {mmsi:'574952599',name:'Tàu · 574952599',shipid:null},{mmsi:'12345',name:'VIFISH 24',shipid:null},{mmsi:'',name:'VIFISH 24'}]){
   const r=await s.ctx.crawlOne(v);
   assert.equal(r.status,'error');assert.equal(r.error,'chua co shipid');assert.equal(r.shipid,null);
 }
 assert.equal(s.lookups.length,0);assert.equal(s.created,0);
});
test('stop during lookup returns the stop reason, opens no map tab and caches nothing', {timeout:3000}, async()=>{
 const s2=fixture({lookup:async()=>{s2.stop();return {error:'da dung boi nguoi dung'};}});
 const r=await s2.ctx.crawlOne(NO_ID);
 assert.equal(r.error,'da dung boi nguoi dung');
 assert.equal(s2.created,0);
 assert.equal(s2.storage.shipid_lookup_failed,undefined);
});
test('at most 10 shipid lookups per cycle; the rest wait for the next cycle', {timeout:5000}, async()=>{
 const vessels=Array.from({length:12},(_,i)=>({mmsi:String(574900000+i),name:'TAU MOI '+i,shipid:null}));
 const s=fixture({lookup:async()=>({error:'Chưa tìm thấy hồ sơ công khai khớp cả tên và MMSI.'})});
 await s.ctx.runCycle(0,vessels);
 assert.equal(s.lookups.length,10);
 const capped=s.payload.vessels.filter(v=>/da tra du 10 tau/.test(v.error));
 assert.equal(capped.length,2);
 assert.equal(s.created,0);
 // Tàu bị giới hạn không bị giữ lỗi 6 giờ.
 assert.equal(Object.keys(s.storage.shipid_lookup_failed).length,10);
});
test('real lookupByNameAndMmsi passes the crawl lane to search and profile tabs and honours the deadline', {timeout:3000}, async()=>{
 const s=fixture();
 const seen=[];
 s.ctx.searchPublicCandidates=async(query,lane)=>{seen.push(['search',query,lane]);return [{shipid:'7001234',name:'VIFISH 24',mmsi:null}];};
 s.ctx.fetchPublicDetails=async(shipid,...rest)=>{seen.push(['details',shipid,...rest]);return {mmsi:'574952599',name:'VIFISH 24'};};
 s.ctx.lookupByNameAndMmsi=s.realLookup;
 const r=await s.ctx.crawlOne(NO_ID,'priority');
 assert.equal(r.status,'ok');assert.equal(r.shipid,7001234);
 assert.deepEqual(seen,[['search','VIFISH 24','priority'],['details','7001234',false,true,false,'priority']]);
 const late=await s.realLookup('VIFISH 24','574952599',{lane:'scheduled',deadline:Date.now()-1});
 assert.equal(late.error,'het thoi gian tra shipid');
 assert.equal(seen.length,2);
});
test('popup test-4 summary marks a newly resolved shipid', {timeout:3000}, async()=>{
 const s=fixture({lookup:unique(7001234)});
 await s.ctx.runCycle(4,[{mmsi:'574710294',name:'P1',shipid:6659092},{...NO_ID}]);
 const samples=s.storage.state.samples;
 assert.equal(samples.length,2);
 assert.ok(!/shipid moi/.test(samples[0]));
 assert.match(samples[1],/^VIFISH 24 · 17\.8425, 106\.4719 · .* · shipid moi 7001234$/);
});
