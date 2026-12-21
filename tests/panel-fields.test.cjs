const test=require("node:test"),vm=require("node:vm"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const base=process.argv[2]||path.join(__dirname,'..','chrome-extension-tau');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(base,'panel-fields.js'),'utf8'),ctx);
// Đưa kết quả về realm của Node để so sánh deepEqual.
const parse=(text,mmsi)=>JSON.parse(JSON.stringify(ctx.parsePanelFields(text,mmsi)));
const age=(text,mmsi)=>ctx.panelAgeLabel(text,mmsi);
const panelMatches=(text,mmsi)=>ctx.panelMatchesMmsi(text,mmsi);
const MMSI='413153000';

// Mẫu từ ảnh chụp bảng tàu XIN DAN DONG (chưa biết chính xác cách innerText ngắt dòng).
const PER_LINE=`XIN DAN DONG
Container Ship
IMO 9312597
MMSI 413153000
Call Sign BPBY
China
Latest AIS information
AIS Roaming 2h 31mins ago
Navigational status
Underway using Engine
Load status
Upgrade to unlock
Draught
12 m
Speed
17.5 kn
Wind
-
Heading | Course
268 ° | 268 °
Lat/Long
Upgrade to unlock
Vessel LT
20 Dec '26 19:52 (UTC-11)
Current voyage
Seattle
US SEA
CN TXG
Tianjin
ATD
13 Dec '26 05:54 (UTC-8)
Rep. ETA
31 Dec '26 13:00 (UTC+8)
Calc. ETA
Upgrade to unlock
Past Track
Route Forecast
AVAILABLE WITH UPGRADE`;
const SCREENSHOT=`XIN DAN DONG
Container Ship
IMO 9312597 · MMSI 413153000 · Call Sign BPBY
China
Latest AIS information
AIS Roaming   2h 31mins ago
Navigational status   Underway using Engine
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
Calc. ETA Upgrade to unlock
Past Track Route Forecast AVAILABLE WITH UPGRADE`;
const ONE_LINE=SCREENSHOT.replace(/\n/g,' ');
const FULL={speed_kn:17.5,course_deg:268,heading_deg:268,nav_status:'Underway using Engine',draught_m:12,
 origin_port:'Seattle',atd:'2026-12-13T05:54:00-08:00',destination_port:'Tianjin',eta:'2026-12-31T13:00:00+08:00',
 imo:'9312597',callsign:'BPBY',flag:'China',origin_locode:'US SEA',destination_locode:'CN TXG',ais_source:'Roaming'};
const KEYS=['speed_kn','course_deg','heading_deg','nav_status','draught_m','origin_port','atd','destination_port','eta',
 'imo','callsign','flag','origin_locode','destination_locode','ais_source'];
const allNull=()=>Object.fromEntries(KEYS.map(k=>[k,null]));

for(const [label,text] of Object.entries({'one field per line':PER_LINE,'screenshot layout':SCREENSHOT,'all on one line':ONE_LINE,
  'extra spacing and CRLF':SCREENSHOT.replace(/\n/g,'\r\n  ').replace(/268 °/g,'268  °')})){
 test(`full panel: ${label}`,()=>{
  const r=parse(text,MMSI);
  assert.deepEqual(Object.keys(r),KEYS);
  assert.deepEqual(r,FULL);
  assert.equal('panel_text' in r,false);
  assert.equal(age(text,MMSI),'2h 31mins ago');
 });
}
test("heading/course variants and a vessel name that looks like a label",()=>{
 const r=parse(SCREENSHOT.replace('XIN DAN DONG','ETA STAR').replace('Heading | Course 268 ° | 268 °','Heading\nCourse\n- | 91.5 °'),MMSI);
 assert.equal(r.heading_deg,null);assert.equal(r.course_deg,91.5);assert.equal(r.eta,FULL.eta);
 const swapped=parse(SCREENSHOT.replace('Heading | Course 268 ° | 268 °','Course / Heading 12° / 511'),MMSI);
 assert.equal(swapped.course_deg,12);assert.equal(swapped.heading_deg,null,'511 = khong co heading');
 const split=parse(SCREENSHOT.replace('Heading | Course 268 ° | 268 °','Heading 100 °\nCourse 101.2 °'),MMSI);
 assert.equal(split.heading_deg,100);assert.equal(split.course_deg,101.2);
 const one=parse(SCREENSHOT.replace('Heading | Course 268 ° | 268 °','Heading | Course 268 °'),MMSI);
 assert.equal(one.heading_deg,null);assert.equal(one.course_deg,null,'khong doan khi chi co mot so');
 const nav=parse(SCREENSHOT.replace('Underway using Engine','Constrained by her draught'),MMSI);
 assert.equal(nav.nav_status,'Constrained by her draught');assert.equal(nav.draught_m,12);
 assert.equal(parse(SCREENSHOT.replace('AIS Roaming   2h 31mins ago','AIS terrestrial 5 mins ago'),MMSI).ais_source,'Terrestrial');
 assert.equal(age(SCREENSHOT.replace('AIS Roaming   2h 31mins ago','AIS Satellite just now'),MMSI),'just now');
});
test("small boat with most rows missing",()=>{
 const text=`TAU CA 01
Fishing
MMSI 574000001
Vietnam
Latest AIS information
AIS Terrestrial 5 mins ago
Navigational status
-
Draught
-
Speed
0 kn
Heading | Course
- | 12.3 °
Lat/Long
Upgrade to unlock`;
 const r=parse(text,'574000001');
 assert.deepEqual(r,{...allNull(),flag:'Vietnam',ais_source:'Terrestrial',speed_kn:0,course_deg:12.3});
 const noFlag=parse('TAU 2\nFishing\nMMSI 574000002\nLatest AIS information\nSpeed -','574000002');
 assert.equal(noFlag.flag,null);assert.equal(noFlag.speed_kn,null);
 const missingCallsign=parse('TAU 3\nCargo\nIMO 9312597 · MMSI 574000003 · Call Sign -\nViet Nam\nLatest AIS information','574000003');
 assert.equal(missingCallsign.callsign,null);assert.equal(missingCallsign.flag,'Viet Nam');assert.equal(missingCallsign.imo,'9312597');
});
test("locked fields are never read, Lat/Long never becomes a value",()=>{
 const text=`LOCKED
Cargo
IMO 9312597
MMSI 413153000
Call Sign BPBY
China
Latest AIS information
Load status Upgrade to unlock
Draught Upgrade to unlock
Speed Upgrade to unlock
Heading | Course Upgrade to unlock
Lat/Long 10.12345 / 106.54321
Current voyage Upgrade to unlock
ATD Upgrade to unlock
Rep. ETA Upgrade to unlock
Calc. ETA 31 Dec '26 13:00 (UTC+8)`;
 const r=parse(text,MMSI);
 for(const k of ['speed_kn','draught_m','heading_deg','course_deg','origin_port','destination_port','origin_locode','destination_locode','atd','eta'])
  assert.equal(r[k],null,k);
 assert.equal(r.imo,'9312597');assert.equal(r.flag,'China');
 assert.ok(!JSON.stringify(r).includes('10.12'));assert.ok(!JSON.stringify(r).includes('106.5'));
});
test("MMSI mismatch or missing input keeps every field null",()=>{
 assert.deepEqual(parse(SCREENSHOT,'574710294'),allNull());
 assert.deepEqual(parse(SCREENSHOT,null),allNull());
 assert.deepEqual(parse(SCREENSHOT.replace('MMSI 413153000','MMSI -'),MMSI),allNull());
 for(const bad of [null,undefined,'',42,{}])assert.deepEqual(parse(bad,MMSI),allNull());
 assert.equal(age(SCREENSHOT,'574710294'),null);
 assert.equal(age(null,MMSI),null);
});
test("IMO check digit is validated",()=>{
 assert.equal(parse(SCREENSHOT.replace('9312597','9312598'),MMSI).imo,null);
 assert.equal(parse(SCREENSHOT.replace('9312597','0000000'),MMSI).imo,null);
 assert.equal(parse(SCREENSHOT.replace('IMO 9312597 · ',''),MMSI).imo,null);
 assert.equal(parse(SCREENSHOT.replace('9312597','9789829'),MMSI).imo,'9789829');
});
test("dates keep the shown offset and never guess a timezone",()=>{
 const atd=v=>parse(SCREENSHOT.replace("ATD 13 Dec '26 05:54 (UTC-8)",'ATD '+v),MMSI).atd;
 assert.equal(atd("13 Dec '26 05:54 (UTC+5:30)"),'2026-12-13T05:54:00+05:30');
 assert.equal(atd("13 Dec '26 05:54 (UTC+0)"),'2026-12-13T05:54:00+00:00');
 assert.equal(atd("13 Dec '26 05:54 (UTC)"),'2026-12-13T05:54:00+00:00');
 assert.equal(atd("1 Jan '27 23:05 (UTC-3:30)"),'2027-01-01T23:05:00-03:30');
 assert.equal(atd("13 Dec 2026 05:54 (UTC+7)"),'2026-12-13T05:54:00+07:00');
 assert.equal(atd("13 Dec ’26 05:54 (UTC+7)"),'2026-12-13T05:54:00+07:00');
 assert.equal(atd("13 Dec '26 05:54"),null);
 assert.equal(atd("31 Feb '26 05:54 (UTC+7)"),null);
 assert.equal(atd("13 Dec '26 25:54 (UTC+7)"),null);
 assert.equal(atd("-"),null);
});
test("voyage parsing does not guess an unusual layout",()=>{
 const voyage=v=>parse(SCREENSHOT.replace('Seattle US SEA\nCN TXG Tianjin',v),MMSI);
 const onlyDest=voyage('-\nVN HPH Hai Phong');
 assert.equal(onlyDest.origin_port,null);assert.equal(onlyDest.destination_port,'Hai Phong');assert.equal(onlyDest.destination_locode,'VN HPH');
 const onlyOrigin=voyage('Ho Chi Minh VN SGN');
 assert.equal(onlyOrigin.origin_port,'Ho Chi Minh');assert.equal(onlyOrigin.origin_locode,'VN SGN');assert.equal(onlyOrigin.destination_port,null);
 const odd=voyage('Seattle US SEA Somewhere CN TXG Tianjin');
 assert.equal(odd.origin_port,null);assert.equal(odd.destination_port,null);assert.equal(odd.origin_locode,null);
 const free=voyage('HAIPHONG');
 assert.equal(free.origin_port,null);assert.equal(free.destination_port,null);
});
test("a long panel is still parsed internally but never returned as panel_text",()=>{
 const r=parse(SCREENSHOT+'\n'+'Lorem ipsum '.repeat(400),MMSI);
 assert.equal('panel_text' in r,false);
 assert.deepEqual(r,FULL);
 assert.equal(panelMatches(SCREENSHOT,MMSI),true);
 assert.equal(panelMatches(SCREENSHOT,'574710294'),false);
 assert.equal(panelMatches(null,MMSI),false);
});

// Bảng thật lấy từ lượt test 4 tàu ngày 21/12/2026 (tiện ích 2.6.0): cảng đến nằm sau ngày ATD.
const fixture=name=>fs.readFileSync(path.join(__dirname,'fixtures',name),'utf8');
test('bang that THUAN TRUNG 16: cang den sau ATD',()=>{
  const f=parse(fixture('mt-panel-574403259.txt'),'574403259');
  assert.equal(f.origin_port,'Van Phong');assert.equal(f.origin_locode,'VN VPH');
  assert.equal(f.atd,'2026-12-16T06:54:00+07:00');
  assert.equal(f.destination_port,'Van Phong');assert.equal(f.destination_locode,'VN VPH');
  assert.equal(f.eta,null);assert.equal(f.callsign,'XVNT4');assert.equal(f.flag,'Vietnam');
  assert.equal(f.nav_status,'Stopped');assert.equal(f.speed_kn,0.1);assert.equal(f.course_deg,248);
  assert.equal(f.heading_deg,null);assert.equal(f.draught_m,null);assert.equal(f.imo,null);
});
test('bang that P1 LUOI 82: cang den Unknown => null',()=>{
  const f=parse(fixture('mt-panel-574710294.txt'),'574710294');
  assert.equal(f.origin_port,'Hon La');assert.equal(f.atd,'2026-01-11T06:26:00+07:00');
  assert.equal(f.destination_port,null);assert.equal(f.destination_locode,null);
  assert.equal(f.ais_source,'Terrestrial');assert.equal(f.speed_kn,6);assert.equal(f.course_deg,334);
});
