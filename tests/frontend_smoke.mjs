// Deterministic DOM test. Playwright covers the browser and the service.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
class Node {
  constructor(){this.children=[];this.classList={add(){},remove(){}}}
  append(n){this.children.push(n)}
  replaceChildren(){this.children=[]}
  setAttribute(){}
  getContext(){return {}}
  focus(){}
  showModal(){this.open=true}
  close(){this.open=false}
}
const nodes={};
const document={getElementById:id=>nodes[id]??=new Node(),createElement:()=>new Node()};
const ctx=vm.createContext({document,window:{addEventListener(){}},location:{pathname:"/"},URL,AbortController,AbortSignal,
 setTimeout:fn=>fn(),
 fetch:async()=>({ok:true,json:async()=>({user:null,doctors:[],medicines:[]})})});
vm.runInContext(fs.readFileSync("web/app.js","utf8"),ctx);
vm.runInContext('items=[{page:1,status:"unreadable",fields:{},raw_text:"<script>"}];cards();details(items[0],0)',ctx);
assert.equal(nodes.unmatched.children[0].children[1].textContent,"Review region 1");
assert.equal(nodes.cards.children.length,0);
assert.ok(!nodes.unmatched.children[0].children.some(c=>c.textContent.includes("<script>")));
assert.equal(nodes.detail.open,true);
assert.equal(nodes.facts.children[0].children[1].textContent,"<script>");
vm.runInContext('items[0].candidate="Test";items[0].information={uses:"Stored description"};cards()',ctx);
assert.equal(nodes.cards.children[0].children.at(-1).textContent,"Stored description");
console.log("Card and uncertainty checks passed");


{
  const alternative={name:"Example",evidence:"Exampel",method:"beam",info:{uses:"Reference text."}};
  ctx.alt={page:1,status:"catalog match unavailable",raw_text:"Exmpl",candidates:[alternative],fields:{},options:[]};
  vm.runInContext("items=[alt];cards();details(alt,0)",ctx);
  assert.ok(nodes.cards.children[0].children.some(c=>c.textContent.includes("Alternate reading · Exampel")));
  assert.ok(nodes.facts.children.some(c=>c.textContent==="Reference text."));
  assert.equal(nodes.title.textContent,"Possible · Example");
  assert.equal(ctx.alt.raw_text,"Exmpl");
  assert.equal(ctx.alt.selection,undefined);
  for(const extra of [{correction:"Other"},{candidates:[alternative,alternative]},{candidates:[{...alternative,example:{}}]}]){
    assert.equal(vm.runInContext("singleAlternative",ctx)({...ctx.alt,...extra}),null);
  }
  console.log("Alternate evidence stays separate from confirmation");
}

// Synthetic geometry based on three form-bearing lines with indented marks.
const line=(x,y,w,h,form)=>({box:{x,y,w,h},page:1,source:"line proposals",
  status:"catalog match unavailable",raw_text:form?"Tablet example":"unclear",
  fields:form?{form:[form]}:{}});
const rows=[line(98,110,247,40,"tablet"),line(175,144,198,44),
  line(43,236,330,34,"tablet"),line(212,269,104,28),
  line(91,344,222,26,"capsule"),line(202,373,112,24)];
ctx.rows=rows;
vm.runInContext("items=rows;cards()",ctx);
assert.equal(nodes.unmatched.children.length,3);
for(const card of nodes.unmatched.children)
  assert.ok(card.children.some(c=>c.textContent.startsWith("Possible instructions")));
vm.runInContext("details(items[0],0)",ctx);
await nodes.facts.children[0].children.find(c=>c.textContent==="Review as separate medicine").onclick();
assert.equal(nodes.unmatched.children.length,4);
const separate=vm.runInContext("reviewGroups",ctx);
for(const change of [{fields:{form:["tablet"]}},{fields:{strength:["10 mg"]}},
  {candidate:"Example"},{source:"manual"},{page:2},{box:{x:500,y:269,w:104,h:28}}]){
  assert.equal(separate([rows[2],{...rows[3],...change}]).length,2);
}
assert.equal(separate([rows[2],{...rows[3],raw_text:"1-0-1"}])[0].notes.length,1);
console.log("Instruction grouping and manual separation passed");
ctx.conflict={...rows[0],form_hint:true,fields:{},raw_text:"First",secondary:"Second",
  status:"unreadable",reason:"checkpoint disagreement"};
vm.runInContext('items=[conflict,{...rows[1],separate:false}];cards()',ctx);
assert.equal(nodes.unmatched.children.length,1);
const labels=nodes.unmatched.children[0].children.map(child=>child.textContent);
assert.ok(!labels.some(s=>s.includes("First OCR")||s.includes("Second OCR")));
const labelsFor=vm.runInContext("priceLabels",ctx);
const pack={product:"p",amount:12,quantity:10,unit:"tablets",currency:"INR",category:"MRP",availability:"available"};
assert.deepEqual([...labelsFor([pack,{...pack,amount:15},{...pack,amount:2,quantity:1},
  {...pack,amount:10,category:"retail"},{...pack,amount:100,availability:"unavailable"}])],
  ["MRP · ₹12–₹15 / 10 tablets","MRP · ₹2 / 1 tablets","retail · ₹10 / 10 tablets"]);
vm.runInContext('items=[{page:1,fields:{},status:"candidate identified",product:{identity:{composition:{}},clinical:{uses:"Test use",serious_effects:"Test warning"},prices:[]}}];cards()',ctx);
const summary=nodes.cards.children[0].children.map(c=>c.textContent);
assert.ok(summary.includes("Uses · Test use")&&summary.includes("Side effects · Test warning")&&summary.includes("Current price unavailable"));
ctx.fetch=async()=>({ok:true,json:async()=>({user:null,doctors:[],medicines:[]})});
await vm.runInContext("init()",ctx);
assert.equal(nodes.auth.hidden,false);
assert.equal(nodes.auth.children[0].textContent,"Sign in");
assert.equal(nodes.catalogNotice,undefined);
ctx.fetch=async()=>({ok:true,json:async()=>({user:{username:"fixture"},doctors:[],medicines:[]})});
await vm.runInContext("init()",ctx);
assert.equal(nodes.home.hidden,false);
assert.equal(nodes.historyLink.hidden,false);
assert.equal(nodes.accountLink.hidden,false);
assert.equal(nodes.catalogNotice.hidden,false);
assert.match(nodes.catalogNotice.textContent,/Restart/);
ctx.fetch=async()=>({ok:true,json:async()=>({user:{username:"fixture"},doctors:[],medicines:[],catalog_lookup_version:1})});
await vm.runInContext("init()",ctx);
assert.equal(nodes.catalogNotice.hidden,true);
const fragmentRow={page:1,status:"needs review",raw_text:"Example",fields:{},options:[{brand:"Example",strength:"10 mg",form:"tablet"}],
  box:{x:0,y:0,w:200,h:40,partial_name:true,word:{x:50,y:0,w:90,h:40}}};
ctx.fragmentRow=fragmentRow;
vm.runInContext("items=[fragmentRow];details(items[0],0)",ctx);
assert.ok(nodes.facts.children[0].children.some(n=>n.textContent.startsWith("Only part")));
assert.ok(!nodes.facts.children.some(n=>n.textContent==="Example 10 mg tablet"));
fragmentRow.correction="Example 10 mg tablet";
vm.runInContext("details(items[0],0)",ctx);
assert.ok(nodes.facts.children.some(n=>n.textContent==="Example 10 mg tablet"));
const savedFetch=ctx.fetch;
ctx.fetch=async(path,options)=>{
  assert.equal(path,"/api/catalog-prefix");
  assert.equal(JSON.parse(options.body).prefix,"Ace");
  return {ok:true,json:async()=>({matches:[{name:"Aceta",info:{uses:"Wrong spelling"}},{name:"Ace",info:{uses:"Reference only"}}]})};
};
vm.runInContext('items=[{page:1,status:"needs review",raw_text:"Ace",fields:{},reason:"short name ambiguous"}];cards();details(items[0],0)',ctx);
await nodes.facts.children[0].children.find(c=>c.textContent==="Look up exact spelling · Ace").onclick();
assert.ok(nodes.facts.children.some(c=>c.textContent==="Reference only"));
assert.ok(!nodes.facts.children.some(c=>c.textContent==="Wrong spelling"));
assert.equal(vm.runInContext("items[0].selection",ctx),undefined);
ctx.fetch=savedFetch;
const marks={...rows[3],kind:"schedule",raw_text:"1-0-0",fields:{frequency:["1-0-0"]}};
ctx.marks=marks;
vm.runInContext("items=[rows[2],marks];cards()",ctx);
assert.equal(nodes.unmatched.children.length,1);
assert.ok(nodes.unmatched.children[0].children.some(c=>c.textContent.includes("morning 1 · afternoon 0 · night 0")));
vm.runInContext("items=[marks];cards()",ctx);
assert.equal(nodes.unmatched.children.length,0);
assert.match(nodes.secondaryRows.children[0].children[0].textContent,/Timing/);
assert.equal(separate([rows[2],{...marks,page:2}]).length,2);
vm.runInContext('items=[{page:1,status:"needs review",raw_text:"Tab. Crocinn 650 mg",fields:{},suggestion:"Crocin",proposed_text:"Tab. Crocin 650 mg"}];cards();details(items[0],0)',ctx);
assert.ok(nodes.unmatched.children[0].children.some(c=>c.textContent.includes("Similar spelling · Crocin")));
assert.match(nodes.toggleRegions.textContent,/1 spelling suggestion/);
const optionalTools=()=>nodes.facts.children.find(c=>c.className==="optional-tools").children;
await optionalTools().find(c=>c.textContent==="Copy spelling · Crocin").onclick();
assert.equal(optionalTools().find(c=>c.textContent==="Correct transcription").children[0].value,"Tab. Crocin 650 mg");
assert.equal(vm.runInContext("items[0].raw_text",ctx),"Tab. Crocinn 650 mg");
assert.equal(vm.runInContext("items[0].correction",ctx),undefined);
console.log("Spelling review keeps evidence and waits for confirmation");
// The browser must send the inner word to OCR and keep the full row as evidence.
let drawn, sent;
document.createElement=()=>Object.assign(new Node(),{
  getContext:()=>({drawImage:(...args)=>{drawn=args.slice(1,5)}}),
  toDataURL:()=>"data:image/jpeg;base64,fixture"
});
ctx.fetch=async(_url,options)=>{
  sent=JSON.parse(options.body);
  return {ok:true,json:async()=>({raw_text:"Example",fields:{}})};
};
ctx.box={x:10,y:20,w:250,h:50,word:{x:50,y:26,w:70,h:32}};
const reading=await vm.runInContext('pages=[{c:{width:300,height:100},words:[],rotation:0}];read(0,box,"list words",AbortSignal.timeout(10000))',ctx);
assert.equal(sent.name_only,true);
assert.deepEqual(drawn,[50,26,70,32]);
assert.equal(reading.box.w,250);
console.log("List word crop and surrounding row preserved");

const calls=[];
ctx.fetch=async(url,options)=>{
  calls.push([url,JSON.parse(options.body),options.headers["X-Reading-Mode"]]);
  if(calls.length===2)throw new TypeError("Connection interrupted.");
  const done=calls.length===4;
  return {ok:true,status:done?200:202,json:async()=>done?{raw_text:"Example"}:{ticket:"reading-id",model_loading:true}};
};
assert.equal((await vm.runInContext('api("/api/read",{image:"fixture"})',ctx)).raw_text,"Example");
assert.match(nodes.message.textContent,/Loading the handwriting model/);
assert.deepEqual(calls,[
  ["/api/read",{image:"fixture"},"background"],
  ["/api/reading-status",{ticket:"reading-id"},undefined],
  ["/api/reading-status",{ticket:"reading-id"},undefined],
  ["/api/reading-status",{ticket:"reading-id"},undefined]
]);
ctx.fetch=async()=>{throw new TypeError("NetworkError when attempting to fetch resource.")};
await assert.rejects(vm.runInContext('api("/api/read",{image:"fixture"})',ctx),/local reader was interrupted/);
const cancelReading=new AbortController();
ctx.readSignal=cancelReading.signal;
let cancelledCalls=0;
ctx.fetch=async()=>{
  cancelledCalls++;
  cancelReading.abort();
  return {ok:true,status:202,json:async()=>({ticket:"cancelled-id"})};
};
await assert.rejects(vm.runInContext('api("/api/read",{image:"fixture"},readSignal)',ctx),{name:"AbortError"});
assert.equal(cancelledCalls,1);
console.log("Slow readings use short polls and network failures have a recovery message");

vm.runInContext(`
  $("unmatched").hidden=true;
  items=["Patient name","Example","Follow up"].map((raw_text,i)=>({
    raw_text,page:1,fields:{},candidate:i===1?"Example":null,status:"needs review"
  }));
  cards();
`,ctx);
assert.equal(nodes.cards.children.length,1);
assert.equal(nodes.unmatched.children.length,2);
assert.equal(nodes.unmatched.hidden,true);
nodes.toggleRegions.onclick();
assert.equal(nodes.unmatched.hidden,false);
assert.equal(vm.runInContext('reviewGroups(items).filter(saveable).length',ctx),1);
assert.equal(vm.runInContext('items[0].correction="Checked";reviewGroups(items).filter(saveable).length',ctx),2);
console.log("Unmatched text stays separate and recoverable");
vm.runInContext(`
  pages=[];
  items=[{status:"needs review",page:1,raw_text:"Amodipine",fields:{},suggestion:"Amlodipine",proposed_text:"Amlodipine",
    spelling_edits:[{operation:"insert",position:3,after:"l"}],
    suggestion_info:{uses:"Example use",common_effects:"Example effect",name_source:"https://example.org/demo"},
    context_readings:[{raw_text:"1-0-0",fields:{frequency:["1-0-0"]}}]}];
  cards();details(items[0],0);
`,ctx);
assert.equal(nodes.cards.children.length,1);
assert.match(nodes.title.textContent,/Possible spelling · Amlodipine/);
assert.ok(nodes.cards.children[0].children.some(x=>x.textContent.includes("morning 1")));
assert.ok(nodes.facts.children.some(x=>x.textContent==="Example effect"));
assert.ok(optionalTools().some(x=>x.textContent.includes("insert l")));
assert.equal(vm.runInContext("reviewGroups(items).filter(saveable).length",ctx),0);
ctx.fetch=async(url,options)=>{
  assert.equal(url,"/api/context");
  assert.deepEqual(JSON.parse(options.body).context,["fixture"]);
  return {ok:true,json:async()=>({lines:[{raw_text:"1-0-0",fields:{frequency:["1-0-0"]}}]})};
};
await vm.runInContext('pages=[{c:{width:300,height:100}}];items=[{box:{context:[{x:15,y:40,w:110,h:35}]},page:1}];readContext(items[0],AbortSignal.timeout(2000))',ctx);
assert.deepEqual(drawn,[15,40,110,35]);
assert.match(vm.runInContext('timing(items[0].context_readings[0])',ctx),/morning 1/);

vm.runInContext(`
  pages=[];
  items=[{source:"manual",page:1,fields:{},raw_text:"Sample text",secondary:"Other reading",status:"catalog match unavailable"},
         {source:"line proposals",page:1,fields:{},raw_text:"Clinic header",status:"catalog match unavailable"}];
  cards();
`,ctx);
assert.equal(nodes.cards.children.length,0);
const reviewLabels=nodes.unmatched.children.map(b=>b.children.map(x=>x.textContent).join(" "));
assert.ok(nodes.unmatched.children[0].children.flatMap(x=>x.children).some(c=>c.textContent==="Original · Sample text"));
assert.match(reviewLabels[0],/Second reading · Other reading/);
assert.equal(reviewLabels.length,1);
const metadata=nodes.secondaryRows.children[0].children.map(x=>x.textContent).join(" ");
assert.doesNotMatch(metadata,/Clinic header/);
assert.match(metadata,/Open to inspect/);

vm.runInContext(`
  pages=[];
  items=[{page:1,fields:{},status:"needs review",raw_text:"dolss50",related_reference:{
    name:"Dolo",example:{identity:{strength:"650 mg",brand:"Dolo",composition:{Paracetamol:"650 mg"}},
    clinical:{uses:"Pain and fever"}},information:{serious_effects:"Allergic reaction",name_source:"https://example.org/info"}
  }}];cards();details(items[0],0);
`,ctx);
assert.equal(nodes.title.textContent,"Possible catalog match · Dolo");
assert.ok(!nodes.facts.children.some(x=>x.textContent==="Allergic reaction"));
assert.ok(!nodes.facts.children.some(x=>x.href==="https://example.org/info"));
assert.equal(vm.runInContext("reviewGroups(items).filter(saveable).length",ctx),0);
vm.runInContext(`
  items=[{page:1,status:"candidate identified",raw_text:"T. Example 10 mg",fields:{form:["Tab"]},
    field_spans:[{field:"form",raw:"T",value:"tablet"}],
    product:{identity:{composition:{}},clinical:{uses:"Primary-only use"},
      prices:[{product:"primary",category:"MRP",quantity:10,unit:"tablets",amount:12,currency:"INR",availability:"available",
        retrieved:"2026-12-21",source:{url:"https://example.org/primary",publisher:"Primary"}}]}}];
  cards();
  details(items[0],0,{name:"Other",evidence:"T. Other 10 mg",info:{uses:"Alternative-only use"}});
`,ctx);
assert.ok(nodes.cards.children[0].children.some(child=>child.textContent==="Written form · tablet · check"));
const alternateDetails=nodes.facts.children.map(child=>child.textContent);
assert.ok(alternateDetails.includes("Alternative-only use"));
assert.ok(alternateDetails.includes("Current price unavailable"));
assert.ok(!alternateDetails.some(text=>text.includes("Primary-only use")||text.includes("₹12")));

vm.runInContext(`items=[{page:1,fields:{form:["Cap"]},raw_text:"K",status:"catalog match unavailable"}];
  details(items[0],0)`,ctx);
optionalTools().find(child=>child.textContent==="First letters").children[0].value="K";
ctx.fetch=async(url,options)=>{
  assert.equal(url,"/api/catalog-prefix");
  assert.deepEqual(JSON.parse(options.body),{prefix:"K",form:"Cap",evidence:"K"});
  return {ok:true,json:async()=>({matches:[{name:"Example catalog result",info:{uses:"Sourced example"}}],total:1})};
};
await optionalTools().find(child=>child.textContent==="Search catalog").onclick();
await optionalTools().flatMap(child=>child.children).find(child=>child.textContent==="Example catalog result").onclick();
assert.ok(nodes.facts.children.some(child=>child.textContent==="Sourced example"));
assert.equal(vm.runInContext("items[0].selection",ctx),undefined);
assert.equal(vm.runInContext("items[0].candidate",ctx),undefined);

assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(rotateBox({x:40,y:80,w:100,h:25},220))',ctx)),
  {x:115,y:40,w:25,h:100});
assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(scaleBox({x:3,y:4,w:9,h:6},2,3))',ctx)),
  {x:6,y:12,w:18,h:18});
assert.deepEqual(JSON.parse(vm.runInContext(`JSON.stringify(scaleBox(
  {x:3,y:4,w:9,h:6,word:{x:4,y:4,w:3,h:3},context:[{x:4,y:8,w:3,h:2}]},2,3,{x:40,y:70}))`,ctx)),
  {x:46,y:82,w:18,h:18,word:{x:48,y:82,w:6,h:9},context:[{x:48,y:94,w:6,h:6}]});
assert.match(vm.runInContext('timing({fields:{frequency:["1/2-0-1/2"]}})',ctx),/morning 1\/2 · afternoon 0 · night 1\/2/);

const scanRequests=[];
document.createElement=()=>Object.assign(new Node(),{
  getContext:()=>({drawImage(){}}),
  toDataURL(){return "data:image/jpeg;base64,"+this.width+"x"+this.height}
});
ctx.fetch=async(url,options)=>{
  scanRequests.push([url,JSON.parse(options.body).image]);
  return {ok:true,json:async()=>url==="/api/locate"?
    {mode:"line proposals",regions:[{x:5,y:7,w:35,h:12}]}:
    {fields:{},raw_text:"Example",status:"needs review"}};
};
const scopedId=await vm.runInContext(`
  draw=()=>{};
  pages=[{c:{width:128,height:128},words:[],rotation:0},{c:{width:128,height:128},words:[],rotation:0}];
  items=[];
  analyze({page:1,box:{x:20,y:30,w:80,h:70}}).then(()=>items[0].item_id)
`,ctx);
assert.deepEqual(scanRequests,[["/api/locate","80x70"],["/api/read","35x12"]]);
assert.equal(scopedId,"2-0-25-37-35-12");
const unchanged=vm.runInContext("unchanged",ctx);
const models={primary:{sha256:"checkpoint"}};
const row={box:ctx.box,source:"line proposals",rotation:0,alternativesEnabled:false,versions:{catalog:"1",models}};
const layout={mode:row.source,catalog:"1",models};
assert.ok(unchanged(row,layout,[row.box],row));
for(const changed of [{error:"failed"},{rotation:90},{alternativesEnabled:true},{box:{...row.box,x:1}}])
  assert.ok(!unchanged({...row,...changed},layout,[row.box],row));
assert.ok(!unchanged(row,{...layout,catalog:"2"},[row.box],row));
assert.ok(!unchanged(row,{...layout,models:{primary:{sha256:"other"}}},[row.box],row));
console.log("Repeat scan checks passed");

{
  const requests=[];
  const versions={catalog:"v",models};
  const entry={...ctx.box,context:[{x:10,y:72,w:90,h:20}]};
  ctx.fetch=async url=>{
    requests.push(url);
    const response={
      "/api/locate":{mode:"list words",regions:[entry],...versions},
      "/api/read":{raw_text:"Example",fields:{},versions,status:"needs review",options:[]},
      "/api/context":{lines:[{raw_text:"1-0-0",fields:{frequency:["1-0-0"]}}]}
    }[url];
    return {ok:true,json:async()=>response};
  };
  await vm.runInContext('items=[];pages=[{c:{width:300,height:100,toDataURL:()=>"data:image/jpeg;base64,fixture"},words:[],rotation:0}];$("deferContext").checked=true;analyze()',ctx);
  assert.deepEqual(requests,["/api/locate","/api/read"]);
  assert.match(nodes.message.textContent,/instructions not read/);
  await vm.runInContext('job=new AbortController();scanning=job.signal;cardButtons.get(items[0]).onclick()',ctx);
  assert.equal(nodes.detail.open,true);
  assert.ok(nodes.facts.children.some(c=>c.textContent.startsWith("Analysis continues.")));
  assert.ok(!nodes.facts.children[0].children.some(c=>c.textContent==="Exclude region"));
  vm.runInContext("job=null;busy(false)",ctx);
  assert.ok(nodes.facts.children[0].children.some(c=>c.textContent==="Exclude region"));
  assert.ok(nodes.facts.children.some(c=>c.textContent==="Duration not checked."));
  await nodes.facts.children[0].children.find(c=>c.textContent==="Read nearby instructions").onclick();
  assert.equal(requests.at(-1),"/api/context");
  assert.equal(vm.runInContext("items[0].context_readings[0].raw_text",ctx),"1-0-0");
  await vm.runInContext('$("deferContext").checked=false;analyze()',ctx);
  assert.deepEqual(requests,["/api/locate","/api/read","/api/context","/api/locate"]);
  await vm.runInContext('items=[];analyze()',ctx);
  assert.deepEqual(requests.slice(-3),["/api/locate","/api/read","/api/context"]);
  console.log("On-demand instructions and default scan passed");
}

{
const compare=vm.runInContext("comparisonNames",ctx);
const reading={raw_text:"Demo",versions:{models:{primary:{sha256:"same"}},catalog:"v1"}};
const attempt={...reading,candidates:[{name:"Demos",evidence:"Demos"},{name:"Dos",evidence:"Dos"}]};
assert.deepEqual(Array.from(compare(reading,attempt),c=>c.name),["Demos"]);
for(const guard of [{reason:"crop disagreement"},{fields:{strength:["20 mg"]}},
  {raw_text:"Demo 20"},{kind:"schedule"},{versions:{models:{primary:{sha256:"different"}}}}]){
  assert.equal(compare({...reading,...guard},attempt).length,0);
  assert.equal(compare(reading,{...attempt,...guard}).length,0);
}
const colors=new Uint8ClampedArray([45,45,45,255,190,190,190,255]);
let written;
document.createElement=()=>({getContext:()=>({fillRect(){},drawImage(){},getImageData:()=>({data:colors}),putImageData:({data})=>written=data})});
const enhanced=vm.runInContext("contrastCrop({width:2,height:1})",ctx);
assert.equal(enhanced.width,4);
assert.deepEqual(Array.from(written),[0,0,0,255,255,255,255,255]);
console.log("Second reading and conflict guards passed");
}

{
const hint=vm.runInContext("uncertainWord",ctx);
const compare=vm.runInContext("comparableReadings",ctx);
const first={raw_text:"Dalo Bio",versions:{catalog:"a",models:{primary:{sha256:"saved"}}}};
const second={...first,raw_text:"dolo 6so"};
const result={...first,comparison:{raw:second.raw_text,comparable:compare(first,second)}};
assert.equal(hint(result,["Dolo"]).name,"Dolo");
assert.equal(hint(result,["Dolo"]).suffix,"6so");
assert.equal(hint(result,["Different"]),undefined);
assert.equal(hint({...result,comparison:{raw:second.raw_text}},["Dolo"]),undefined);
assert.equal(compare(first,{...second,reason:"crop disagreement"}),false);
for(const raw_text of ["Dolo 6mg","Dolo 500","Dolo 5XR","Dolo 5.0","Dolo 650+2","Dolo 6ml"])
  assert.equal(hint({raw_text},["Dolo"]),undefined);
console.log("Unclear suffix stays unresolved");
}

{
  const base={raw_text:"Ace",reason:"short name ambiguous",status:"needs review",box:ctx.box,
    source:"manual",word_count:1,fields:{},versions:{catalog:"current",models},page:1};
  const allowed=vm.runInContext("needsRetry",ctx);
  assert.ok(allowed(base));
  for(const change of [{word_count:2},{raw_text:"Ace 650"},{raw_text:""},
    {reason:"crop disagreement"},{reason:"reading reached token limit"},{error:"missing model"},
    {status:"unsupported"},{fields:{form:["tablet"]}},{candidate:"Test"},{kind:"schedule"},
    {versions:{catalog:"v",models:{...models,secondary:{}}}}]){
    assert.equal(allowed({...base,...change}),false);
  }
  document.createElement=()=>Object.assign(new Node(),{
    getContext:()=>({drawImage(){},fillRect(){},getImageData:()=>({data:new Uint8ClampedArray(70*32*4)}),putImageData(){}}),
    toDataURL:()=>"data:image/jpeg;base64,fixture"
  });
  ctx.original=base;
  let count=0;
  ctx.fetch=async(url,options)=>{
    assert.equal(url,"/api/read");
    const payload=JSON.parse(options.body);
    assert.ok(payload.alternatives&&payload.name_only&&payload.single_entry);
    count++;
    return {ok:true,json:async()=>({...base,candidates:[{name:"Azee",method:"beam",evidence:"Azee",info:{uses:"Reference only"}}]})};
  };
  await vm.runInContext('items=[original];retryUncertain(items.filter(needsRetry),new AbortController().signal)',ctx);
  assert.equal(count,1);
  assert.equal(base.raw_text,"Ace");
  assert.equal(base.correction,undefined);
  assert.equal(base.selection,undefined);
  assert.equal(allowed(base),false);
  assert.equal(base.comparison.names[0].name,"Azee");
  assert.equal(nodes.unmatched.children[0].children[1].textContent,"Possible · Azee");
  vm.runInContext("details(original,0)",ctx);
  assert.ok(nodes.facts.children.some(c=>c.textContent==="Reference only"));
  assert.ok(!nodes.facts.children.find(c=>c.className==="optional-tools").open);
  delete base.comparison;
  ctx.fetch=async(url,options)=>{
    if(url==="/api/read")return {ok:true,json:async()=>({...base,candidates:[{name:"Azee",evidence:"Azee",method:"beam"}]})};
    assert.equal(url,"/api/catalog-prefix");
    assert.equal(JSON.parse(options.body).prefix,"Azee");
    return {ok:true,json:async()=>({matches:["Azee","AzeePlus"].map(brand=>({example:{
      identity:{brand},sources:{identity:{publisher:"Source",url:"https://example.org/"+brand}},
      clinical:{uses:"Do not infer a variant"},prices:[{amount:99}]
    }}))})};
  };
  await vm.runInContext("retryUncertain(items,new AbortController().signal);",ctx);
  assert.deepEqual(Array.from(base.comparison.names[0].identitySources,s=>s.url),["https://example.org/Azee"]);
  vm.runInContext("details(original,0)",ctx);
  assert.ok(nodes.facts.children.some(c=>c.href==="https://example.org/Azee"));
  assert.ok(!nodes.facts.children.some(c=>c.textContent==="Do not infer a variant"));
  assert.equal(base.product,undefined);
  delete base.comparison;
  ctx.fetch=async()=>({ok:false,json:async()=>({error:"Reader busy"})});
  await vm.runInContext("retryUncertain(items,new AbortController().signal)",ctx);
  assert.equal(base.retryError,"Reader busy");
  assert.equal(base.raw_text,"Ace");
  console.log("Automatic recheck, preserved original, reference and failure handling passed");
}

{
  let calls=0;
  ctx.fetch=async(path,options)=>{
    assert.equal(path,"/api/medicine-details");
    const {text}=JSON.parse(options.body);
    calls++;
    const result=text.startsWith("Cabugolin")?
      {status:"candidate",candidate:"Cabgolin",information:{uses:"Fixture sourced use"}}:
      {status:"no_match"};
    return {ok:true,json:async()=>result};
  };
  await vm.runInContext(`
    scans=[
      {name:"Cabugolin",page:1},
      {name:"Local",page:1,information:{uses:"Local use"}},
      {name:"Missing",page:1},
      {name:"Unclear",page:1,uncertain:true}
    ];
    visionCards();
    Promise.all([visionReference(scans[0]),visionReference(scans[2])]);
  `,ctx);
  await Promise.resolve();
  const summaries=nodes.pageScan.children.map(card=>card.children.at(-1).textContent);
  assert.deepEqual(summaries,["Possible match · Cabgolin (unconfirmed) · Uses · Fixture sourced use",
    "Uses · Local use","No sourced uses available for this reading.","Uses unavailable until the medicine name is clear."]);
  assert.equal(calls,2);
  console.log("AI Scan cards show sourced uses and report missing or uncertain references");
}
