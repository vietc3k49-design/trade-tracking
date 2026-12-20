const test=require("node:test"),vm=require("node:vm"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const src=fs.readFileSync(path.join(process.argv[2]||path.join(__dirname,'..','chrome-extension-tau'),'map-marker.js'),'utf8');
function run(o={}) {
 const pos={lat:17.84251,lng:106.47191};
 const icon={},other={};
 const root={
   contains:e=>e===icon,querySelector:()=>null,
   querySelectorAll:q=>{assert.equal(q,'#ship6659092');return Array(o.num??1).fill(marker)},
   clientLeft:0,clientTop:0,offsetWidth:1040,offsetHeight:710,
   getBoundingClientRect:()=>({left:31,top:27,right:31+1040*scale,bottom:27+710*scale,width:1040*scale,height:710*scale})
 };
 const scale=o.scale||1, x=o.x??600,y=o.y??351;
 const marker={closest:()=>icon,checkVisibility:()=>!o.hidden,getBoundingClientRect:()=>({left:31+(x-30)*scale,top:27+(y-30)*scale,width:60*scale,height:60*scale})};
 const layer={getElement:()=>o.wrongLayer?other:icon,getLatLng:()=>pos};
 const map={getContainer:()=>root,eachLayer:f=>{f({getElement:()=>other,getLatLng(){throw Error("must never read other vessels")}});f(layer);if(o.double)f(layer)},
  latLngToContainerPoint:()=>({x:x+(o.drift||0),y})};
 const env={document:{body:{innerText:o.body??"MMSI 574710294 (17.8430, 106.1978)"},title:"MarineTraffic",getElementById:()=>root},innerWidth:2000,innerHeight:1000,
   location:{pathname:'/zoom:10/shipid:'+(o.otherId??6659092)},window:{mtMap:o.noMap?null:map}};
 return vm.runInNewContext(src+'\nreadVisibleMarker(6659092,["just a moment"])',env);
}
test("marker projection independent of zoom, sidebar, scale and stale coordinate text",()=>{
 for(const scale of [0.75,1,1.25])for(const x of [59,540,766,988]){
   const r=run({scale,x});assert.equal(r.lat,17.84251);assert.equal(r.lon,106.47191);assert.equal(r.mmsi,'574710294');
 }
});
for(const [label,opts] of Object.entries({'duplicate ID':{num:2},'missing ID':{num:0},'another ship':{otherId:475},'hidden':{hidden:true},'off map':{x:1041},'wrong layer':{wrongLayer:true},'duplicate layers':{double:true},'map absent':{noMap:true},'animation drift':{drift:6},'block page':{body:'Just a moment'}})){
 test(label,()=>{const r=run(opts);assert.ok(r.error);assert.equal(r.lat,undefined);if(opts.body)assert.equal(r.error,'blocked')});
}
test("returns explicit error when 0 or >1 matching markers exist",()=>{
 const missing=run({num:0});
 assert.equal(missing.error,"khong co dau tau tren ban do");
 assert.equal(missing.lat,undefined);
 const duplicate=run({num:2});
 assert.equal(duplicate.error,"co nhieu dau tau trung shipid");
 assert.equal(duplicate.lat,undefined);
});
test("AIS age uses the selected vessel’s public label and stays null without one",()=>{
 assert.equal(run({body:"MMSI 574710294\nLatest AIS information\nAIS Terrestrial 6mins ago"}).ageLabel,"6mins ago");
 assert.equal(run({body:"MMSI 574710294\nLatest AIS information\nAIS Satellite 1 hour 6 minutes ago"}).ageLabel,"1 hour 6 minutes ago");
 assert.equal(run({body:"Latest AIS information\nAIS Terrestrial 6mins ago"}).ageLabel,null);
 assert.equal(run().ageLabel,null);
});
