"use strict";
const $=id=>document.getElementById(id);
const msg=s=>$("message").textContent=s;
function el(parent,tag,text="",cls=""){
  const node=document.createElement(tag);
  node.textContent=text; node.className=cls; parent.append(node); return node;
}
function button(parent,title,fn){
  const b=el(parent,"button",title);
  b.onclick=()=>Promise.resolve().then(fn).catch(e=>msg(e.message));
  return b;
}
function field(parent,title,type="text",value=""){
  const f=el(el(parent,"label",title),"input"); f.type=type; f.value=value; return f;
}
async function api(path,payload,signal){
  const background=path==="/api/read"||path==="/api/context";
  const started=Date.now(), activity=$("message").textContent;
  const limit=AbortSignal.timeout(background?900000:signal?600000:30000);
  const deadline=signal?AbortSignal.any([signal,limit]):limit;
  let route=path,body=payload,pollFailures=0;
  for(;;){
    if(route!==path)await new Promise(resolve=>setTimeout(resolve,750));
    signal?.throwIfAborted();
    if(limit.aborted)throw Error("The reading is taking too long to return.");
    const headers={"Content-Type":"application/json"};
    if(background&&route===path)headers["X-Reading-Mode"]="background";
    const options={signal:route!==path?AbortSignal.any([deadline,AbortSignal.timeout(30000)]):deadline};
    if(body) Object.assign(options,{method:"POST",headers,body:JSON.stringify(body)});
    let r,result;
    try{
      r=await fetch(route,options);
      if(r.status===404&&["/api/correction","/api/product"].includes(path))
        throw Error("Catalog lookup missing. Restart the Python server and reload this page.");
      result=await r.json();
    }catch(e){
      signal?.throwIfAborted();
      if(route!==path&&!limit.aborted&&(options.signal.aborted||e.name==="TypeError")&&++pollFailures<=2)continue;
      if(options.signal.aborted)throw Error("The reader did not respond in time.");
      if(e.name==="TypeError")throw Error("The connection to the local reader was interrupted. Check that the Python server is still running.");
      throw e;
    }
    if(!r.ok) throw Error(result.error||"Request failed. Please retry.");
    if(!background||r.status!==202)return result;
    signal?.throwIfAborted();
    const elapsed=Math.floor((Date.now()-started)/1000);
    if(result.model_loading)msg("Loading the handwriting model · "+elapsed+" s");
    else if(elapsed>=2)msg((activity||"Reading handwriting")+" · "+elapsed+" s");
    pollFailures=0;
    route="/api/reading-status";
    body={ticket:result.ticket};
  }
}
const account=(name,data={})=>api("/api/account/"+name,data);
const canvas=$("paper"),ctx=canvas.getContext("2d");
let revision=0,excluded=[],unavailable=false,zoom=1,reviewToggled=false;
function overlaps(a,b){
  if(!a||!b)return false;
  const w=Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x));
  const h=Math.max(0,Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y));
  return w*h>.64*Math.min(a.w*a.h,b.w*b.h);
}
function sameEntry(a,b){
  if(!a||!b)return false;
  const left=a.word||a,right=b.word||b;
  const intersection=Math.max(0,Math.min(left.x+left.w,right.x+right.w)-Math.max(left.x,right.x))*
    Math.max(0,Math.min(left.y+left.h,right.y+right.h)-Math.max(left.y,right.y));
  return intersection/(left.w*left.h+right.w*right.h-intersection)>=.35;
}
function readiness(models){
  const list=Object.entries(models||{});
  unavailable=list.some(([,m])=>m.state==="unavailable");
  $("readiness").textContent=unavailable?"Model unavailable. Restore the configured checkpoint and restart.":list.map(([role,m])=>role+" · "+m.folder+" · "+(m.state==="installed"?"installed, first read loads weights":m.state)).join(" / ");
  if(!job)busy(false);
}
function preview(parent,row){
  const page=pages[row.page-1];if(!page||!row.box)return;
  const {x,y,w,h}=row.box,im=el(parent,"canvas","","snippet");
  im.width=w;im.height=h;im.setAttribute("aria-label","Original region on page "+row.page);
  im.getContext("2d").drawImage(page.c,x,y,w,h,0,0,w,h);
}

let pages=[],items=[],index=0,selection,active,anchor,job,session,editing;
let vision=false,scans=[];
const coords=["x","y","w","h"];
const inputs=coords.map((key,i)=>field($("coords"),["Left","Top","Width","Height"][i],"number"));
let scanning,previewRow;
function busy(flag){
  for(const id of ["analyze","manual","rotate","read","scanSelection","clear","save","prev","next","allLines","deferContext","readAlternatives"]) $(id).disabled=flag;
  $("analyze").disabled=$("read").disabled=$("scanSelection").disabled=flag||unavailable;
  $("cancel").hidden=!flag;

  if(!flag){
    scanning=null;
    const row=previewRow;
    previewRow=null;
    if(row&&$("detail").open){
      const n=reviewGroups(items).findIndex(group=>group.item===row);
      if(n<0)$("detail").close();
      else details(row,n);
    }
  }
}
function stop(){
  job?.abort(); job=null;busy(false);msg("Cancelled. Completed readings are retained.");
}
async function work(fn){
  job?.abort(); const ctrl=new AbortController(); job=ctrl;busy(true);
  try{await fn(ctrl.signal)}
  catch(e){if(!ctrl.signal.aborted)msg(e.message+" Try again or select one line.")}
  finally{if(job===ctrl){job=null;busy(false)}}
}
function jpeg(c){return c.toDataURL("image/jpeg",.94).split(",")[1]}
function cropPayload(canvas){
  const png=canvas.toDataURL("image/png").split(",")[1];
  return png.length<=11184810?png:jpeg(canvas);
}
function scaleBox(box,sx,sy,offset={x:0,y:0}){
  const x=Math.round(box.x*sx),y=Math.round(box.y*sy);
  return {...box,x:x+offset.x,y:y+offset.y,w:Math.round((box.x+box.w)*sx)-x,h:Math.round((box.y+box.h)*sy)-y,
    ...(box.word?{word:scaleBox(box.word,sx,sy,offset)}:{}),
    ...(box.context?{context:box.context.map(region=>scaleBox(region,sx,sy,offset))}:{})};
}
function cropCanvas(source,{x,y,w,h}){
  if(![x,y,w,h].every(Number.isInteger)||w<4||h<4||x<0||y<0||x+w>source.width||y+h>source.height)
    throw Error("Keep the crop within the page.");
  const cut=document.createElement("canvas");cut.width=w;cut.height=h;
  cut.getContext("2d").drawImage(source,x,y,w,h,0,0,w,h);
  return cut;
}
function pagePreview(source){
  const factor=Math.min(1,1800/Math.max(source.width,source.height));
  if(factor===1)return source;
  const reduced=document.createElement("canvas");
  reduced.width=Math.round(source.width*factor);reduced.height=Math.round(source.height*factor);
  reduced.getContext("2d").drawImage(source,0,0,reduced.width,reduced.height);
  return reduced;
}
async function load(files){
  if(!session?.user)return;
  closeCamera();
  return work(async signal=>{
    showMobileView("preview");reviewToggled=false;
    $("secondaryArea").open=false;revision++;$("unmatched").hidden=true;$("allLines").checked=false;scans=[];excluded=[];pages=[];items=[];index=0;active=selection=editing=anchor=null;
    $("pageScanArea").hidden=true;$("pageScan").replaceChildren();
    $("assistantArea").hidden=true;$("assistantLog").replaceChildren();
    $("detail").close();$("workspace").hidden=$("crop").hidden=true;
    $("drop").hidden=false;$("replace").hidden=true;$("doctor").value="";$("issuedOn").value="";cards();
    $("files").value=$("camera").value="";
    if(!files.length||files.length>6)throw Error("Choose one to six files.");
    const next=[];
    for(const file of files){
      if(file.size>8388608)throw Error("File exceeds 8 MiB.");
      msg("Checking file and preparing pages…");
      const image=await new Promise((ok,no)=>{
        const reader=new FileReader();reader.onload=()=>ok(reader.result.split(",")[1]);reader.onerror=no;reader.readAsDataURL(file);
      });
      const data=await api("/api/pages",{image},signal);
      if(next.length+data.pages.length>6)throw Error("Choose at most six pages in total.");
      for(const page of data.pages){
        const im=new Image();im.src="data:image/jpeg;base64,"+page.image;await im.decode();
        // Image files remain transient. Use the browser's EXIF-oriented source
        // only when its dimensions agree with the server's validated image.
        if(typeof createImageBitmap==="function" && !(file.name||"").toLowerCase().endsWith(".pdf")){
          try{
            const bitmap=await createImageBitmap(file,{imageOrientation:"from-image"});
            if(bitmap.width===page.source_width&&bitmap.height===page.source_height){
              const source=document.createElement("canvas");source.width=bitmap.width;source.height=bitmap.height;
              const graphics=source.getContext("2d",{alpha:false});
              graphics.fillStyle="white";graphics.fillRect(0,0,source.width,source.height);
              graphics.drawImage(bitmap,0,0);
              bitmap.close();
              next.push({c:source,words:page.words,rotation:0});
              continue;
            }
            bitmap.close();
          }catch{}
        }
        const c=document.createElement("canvas");c.width=im.width;c.height=im.height;c.getContext("2d").drawImage(im,0,0);
        next.push({c,words:page.words,rotation:0});
      }
    }
    signal.throwIfAborted();pages=next;setZoom(1);
    $("workspace").hidden=$("replace").hidden=false;$("drop").hidden=true;show(0);msg("Check page orientation before analyzing.");
  });
}
$("files").onchange=$("camera").onchange=e=>load(Array.from(e.target.files));
let cameraRequest=0;
function closeCamera(){
  cameraRequest++;
  const video=$("video");
  video.srcObject?.getTracks().forEach(track=>track.stop());
  video.srcObject=null;
  $("capture").hidden=true;$("drop").hidden=pages.length>0;
}
window.addEventListener("pagehide",closeCamera);
$("closeCamera").onclick=closeCamera;
$("photo").onclick=async()=>{
  if(!navigator.mediaDevices?.getUserMedia)return $("camera").click();
  const request=++cameraRequest,video=$("video");
  $("capture").hidden=false;$("drop").hidden=true;$("snap").disabled=true;msg("");
  try{
    const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:"environment"},width:{ideal:2400}},audio:false});
    if(request!==cameraRequest){stream.getTracks().forEach(t=>t.stop());return}
    video.srcObject=stream;await video.play();
    if(request===cameraRequest)$("snap").disabled=false;
  }catch{
    if(request!==cameraRequest)return;
    closeCamera();msg("Camera unavailable. Allow camera access or upload a photo.");
  }
};
$("snap").onclick=()=>{
  const request=cameraRequest,v=$("video"),photo=document.createElement("canvas");
  const scale=Math.min(1,3800/Math.max(v.videoWidth,v.videoHeight));
  photo.width=Math.floor(v.videoWidth*scale);photo.height=Math.floor(v.videoHeight*scale);
  photo.getContext("2d").drawImage(v,0,0,photo.width,photo.height);
  $("snap").disabled=true;
  photo.toBlob(blob=>{
    if(request!==cameraRequest)return;
    if(blob)load([blob]);else{closeCamera();msg("Could not capture a photo. Try again.")}
  },"image/jpeg",.94);
};
$("replace").onclick=()=>{stop();location.assign("/")};
$("upload").onclick=()=>$("files").click();
for(const event of ["dragover","dragleave","drop"])window.addEventListener(event,e=>{
  e.preventDefault();$("drop").classList.toggle("over",event==="dragover");
  if(event==="drop"&&location.pathname==="/")load(Array.from(e.dataTransfer.files));
});
window.addEventListener("paste",e=>{if(location.pathname==="/"&&e.clipboardData.files.length)load(Array.from(e.clipboardData.files))});
// Keep the raw proposals intact. Only group a close, indented continuation
// under a form-bearing line in the same column. Never infer a dose from OCR.
function observations(row){
  const fields=row.fields||{};
  const labels={strength:"Strength",dose:"Dose",duration:"Duration",quantity:"Quantity",weekdays:"Days",time_of_day:"Time",meal_instruction:"Meals",route:"Route"};
  const nearby=row.nearby_generic?["Nearby ingredient · "+row.nearby_generic+" · check association"]:[];
  if(row.unresolved_strength)nearby.push("Strength unclear");
  return [...nearby,...Object.entries(labels).filter(([k])=>fields[k]?.length).map(([k,v])=>v+" · "+fields[k].join(", ")),timing(row)].filter(Boolean);
}
function observedForms(row){
  const forms=(row.field_spans||[]).filter(span=>span.field==="form").map(span=>span.value);
  return forms.length?forms:row.fields?.form||[];
}
function timing(row){
  const readings=row.correctedFrequency??row.fields?.frequency??[];
  if(readings.length!==1)return "";
  const literal=readings[0];
  const slot="([0-9]+/[1-9][0-9]*|[0-9]|½|¼|¾)";
  const slots=literal.match(new RegExp("^"+slot+"\\s*[-–—]\\s*"+slot+"\\s*[-–—]\\s*"+slot+"$"))||
    literal.match(/^([01]) +([01]) +([01])$/);
  return slots?literal+" · Possible timing: morning "+slots[1]+" · afternoon "+slots[2]+" · night "+slots[3]+" · confirm with prescriber"
              :"Timing notation · "+literal+" · check original";
}
function reviewGroups(rows){
  const groups=[];
  for(const row of rows){
    const b=row.box;
    let parent;
    if(b && (row.source==="line proposals"||row.kind==="schedule") && !row.separate && (!row.correction||row.kind==="schedule") &&
       !row.selection && !row.suggestion && !row.product && !row.form_hint && !row.fields?.form?.length && !row.fields?.strength?.length){
      const schedule=row.kind==="schedule"||/^(?:[01½¼¾]+(?:\s*[-–+/]\s*[01½¼¾]+){1,3}|bd|bid|tds|tid|od|sos|daily)$/i.test(row.raw_text?.trim());
      if(schedule || (!row.candidate && !row.options?.length)){
        const possible=groups.filter(({item,notes})=>{
          const a=item.box;
          if(!a || notes.length || item.page!==row.page || item.kind==="schedule"||!(item.fields?.form?.length||item.form_hint||(schedule&&item.candidate)))return false;
          const gap=(b.y-a.y-a.h)/a.h, indent=(b.x-a.x)/a.w;
          return gap>=-.3 && gap<=.55 && b.y>a.y && b.h<=1.25*a.h &&
            b.x+b.w<=a.x+1.22*a.w && (schedule ? indent>=-.05 :
              indent>=.18 && indent<=.84 && b.w<=.86*a.w);
        });
        if(possible.length===1)parent=possible[0];
      }
    }
    if(parent)parent.notes.push(row);
    else groups.push({item:row,notes:[]});
  }
  return groups;
}
function draw(){
  const c=pages[index]?.c;if(!c)return;
  canvas.width=c.width;canvas.height=c.height;ctx.drawImage(c,0,0);
  function outline(box,color){
    ctx.lineWidth=Math.max(2,c.width/300);ctx.strokeStyle=color;ctx.strokeRect(...coords.map(k=>box[k]));
  }
  for(const [i,{item,notes}] of reviewGroups(items).entries())if(item.page===index+1){
    outline(item.box,item===active?"#bc4f08":medicineEvidence(item)?"#098479":"#806742");
    if(typeof ctx.fillText==="function"){
      const size=Math.max(19,c.width/47),x=item.box.x,y=item.box.y;
      ctx.fillStyle="#174c43";ctx.fillRect(x,y,size*1.6,size*1.2);
      ctx.font=Math.round(size*.8)+"px sans-serif";ctx.fillStyle="white";
      ctx.fillText(String(i+1),x+size*.28,y+size*.88);
    }
    if(item.box.word)outline(item.box.word,"#397c71");
    for(const note of notes)outline(note.box,"#936416");
  }
  if(selection)outline(selection,"#165dcc");
}
function show(i){
  index=i;$("nameOnly").checked=false;selection=editing=anchor=null;$("crop").hidden=true;canvas.classList.remove("edit");
  $("page").textContent="Page "+(i+1)+" of "+pages.length;draw();
}
$("prev").onclick=()=>show(Math.max(0,index-1));
$("next").onclick=()=>show(Math.min(pages.length-1,index+1));
function setZoom(value){
  zoom=Math.max(1,Math.min(4,value));canvas.style.width=zoom===1?"":(zoom*100)+"%";
}
$("zoomIn").onclick=()=>setZoom(zoom+.5);
$("zoomOut").onclick=()=>setZoom(zoom-.5);
$("zoomReset").onclick=()=>setZoom(1);
function showMobileView(which){
  $("home").dataset.view=which;
  $("viewPage").setAttribute("aria-pressed",String(which==="preview"));
  $("viewResults").setAttribute("aria-pressed",String(which==="results"));
}
$("viewPage").onclick=()=>showMobileView("preview");
$("viewResults").onclick=()=>showMobileView("results");
function rotateBox(box,height){
  const {x,y,w,h}=box;
  return {...box,x:height-y-h,y:x,w:h,h:w,
    ...(box.word?{word:rotateBox(box.word,height)}:{}),
    ...(box.context?{context:box.context.map(region=>rotateBox(region,height))}:{})};
}
$("rotate").onclick=()=>{
  const p=pages[index],c=document.createElement("canvas");c.width=p.c.height;c.height=p.c.width;
  const g=c.getContext("2d");g.translate(c.width,0);g.rotate(Math.PI/2);g.drawImage(p.c,0,0);
  const height=p.c.height;
  p.c=c;p.rotation=(p.rotation+90)%360;
  p.words=p.words.map(([x,y,r,b,t])=>[1-b,x,1-y,r,t]);
  for(const row of [...items,...excluded]){
    if(row.page!==index+1)continue;
    row.box=rotateBox(row.box,height);
    if(row.originalBox)row.originalBox=rotateBox(row.originalBox,height);
    row.rotation=p.rotation;row.dimensions=[c.width,c.height];
  }
  for(const m of scans)if(m.box&&m.page===index+1)m.box=rotateBox(m.box,height);
  show(index);cards();msg("Page rotated.");
};
function select(box){
  selection=box;$("crop").hidden=false;canvas.classList.add("edit");inputs.forEach((f,i)=>f.value=box[coords[i]]);draw();
}
function point(e){
  const r=canvas.getBoundingClientRect();
  return [Math.round((e.clientX-r.left)*canvas.width/r.width),Math.round((e.clientY-r.top)*canvas.height/r.height)];
}
canvas.onclick=e=>{
  if(job||selection)return;
  const [x,y]=point(e);
  const groups=reviewGroups(items);
  const n=groups.findIndex(({item:r})=>r.page===index+1&&x>=r.box.x&&x<=r.box.x+r.box.w&&y>=r.box.y&&y<=r.box.y+r.box.h);
  if(n>=0){
    const row=groups[n].item;
    if(secondaryRole(row))$("secondaryArea").open=true;
    else if(!medicineEvidence(row))$("unmatched").hidden=false;
    details(row,n);
  }
};
canvas.onpointerdown=e=>{
  if(job||(!selection&&e.pointerType==="touch"))return;
  canvas.setPointerCapture(e.pointerId);anchor=point(e);
};
canvas.onpointermove=e=>{
  if(!anchor||job)return;
  const [x,y]=point(e),[a,b]=anchor;
  if(Math.abs(x-a)<4||Math.abs(y-b)<4)return;
  select({x:Math.min(x,a),y:Math.min(y,b),w:Math.abs(a-x),h:Math.abs(b-y)});
};
canvas.onpointercancel=canvas.onpointerup=()=>anchor=null;
inputs.forEach(f=>f.oninput=()=>{selection=Object.fromEntries(coords.map((k,i)=>[k,Number(inputs[i].value)]));draw()});
$("manual").onclick=()=>{editing=null;$("nameOnly").checked=false;select({x:0,y:0,w:canvas.width,h:canvas.height})};
$("clear").onclick=()=>show(index);
$("cancel").onclick=stop;
async function readContext(item,signal){
  const c=pages[item.page-1].c,box=item.box;
  const context=(box.context||[]).map(({x,y,w,h})=>{
    const strip=document.createElement("canvas");strip.width=w;strip.height=h;
    strip.getContext("2d").drawImage(c,x,y,w,h,0,0,w,h);
    return cropPayload(strip);
  });
  const result=await api("/api/context",{context},signal);
  signal.throwIfAborted();
  if(items.includes(item))item.context_readings=result.lines;
}
async function read(i,box,source,signal){
  const {c,words,rotation}=pages[i],{x,y,w,h}=box.word||box;
  const cut=cropCanvas(c,box.word||box);
  const pdf=words.filter(([a,b,r,d])=>a*c.width>=x&&r*c.width<=x+w&&b*c.height>=y&&d*c.height<=y+h).map(v=>v[4]).join(" ");
  const result=await api("/api/read",{image:cropPayload(cut),pdf,single_entry:source==="manual",alternatives:$("readAlternatives").checked===true,name_only:(!!box.word&&!box.multiple_words)||(source==="manual"&&$("nameOnly").checked)},signal);
  signal.throwIfAborted();
  if(result.versions?.models)readiness(result.versions.models);
  // OCR can propose an exact variant. Only a reviewer can select it.
  if(result.product)result.product=null;
  return {...result,alternativesEnabled:$("readAlternatives").checked===true,item_id:box.item_id||[i+1,rotation,box.x,box.y,box.w,box.h].join("-"),
    page_id:"page-"+(i+1),page:i+1,dimensions:[c.width,c.height],rotation,box,source};
}
$("read").onclick=()=>vision?scanVision({...selection}):work(async signal=>{
  msg("Reading selection…");const item=await read(index,selection,"manual",signal);
  item.item_id=editing?.item_id||item.item_id;
  if(editing?.user_instruction)item.user_instruction=editing.user_instruction;
  if(editing?.correction){
    item.correction=editing.correction;
    item.options=editing.options;
    item.selection=editing.selection;
    if(item.selection)item.product=editing.product;
    item.information=editing.information;
  }
  item.originalBox=editing?.originalBox||editing?.box||item.box;
  items=items.filter(r=>r!==editing&&(r.page!==item.page||!overlaps(r.box,item.box)));
  excluded=excluded.filter(r=>r.page!==item.page||!overlaps(r.box,item.box));
  items.push(item);
  if(!medicineEvidence(item))$("unmatched").hidden=false;
  active=item;show(index);cards();
  if(needsRetry(item)){
    scanning=signal;
    await retryUncertain([item],signal);
  }
  msg(item.reason==="insufficient image detail"?"Unclear crop. Select a line with visible handwriting.":"Check the new reading.");
});
$("analyze").onclick=()=>vision?scanVision():analyze();
$("scanSelection").onclick=()=>analyze({page:index,box:{...selection}});
function askAssistant(){return work(async signal=>{
  const input=$("assistantInput"),question=input.value.trim();
  if(!question)return;
  const log=$("assistantLog");
  el(log,"p","You · "+question,"assistant-q");
  const pending=el(log,"p","Thinking…","assistant-a");
  input.value="";
  const medicines=scans.map(m=>({name:m.name,strength:m.strength,form:m.form,frequency:m.frequency}));
  try{
    const result=await api("/api/assistant",{question,medicines},signal);
    pending.textContent="Assistant · "+result.answer;
  }catch(e){pending.textContent="Assistant · "+e.message;}
});}
$("assistantSend").onclick=askAssistant;
$("assistantInput").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();askAssistant();}};

function scanVision(box=null){
  const targets=box?[index]:pages.map((_,i)=>i);
  return work(async signal=>{
    const issues=[];
    for(const i of targets){
      const page=pages[i].c;
      msg(box?"Reading selection…":"Reading page "+(i+1)+" of "+pages.length+"…");
      try{
        const source=box?cropCanvas(page,box):page;
        const result=await api("/api/scan-page",{image:jpeg(pagePreview(source))},signal);
        signal.throwIfAborted();
        const meds=result.medicines;
        if(box&&meds.length>1)throw Error("Select just one medicine and scan again.");
        if(!meds.length)throw Error("No reliable reading. Try a tighter crop or a clearer photo.");
        if(box)scans=[]; // A selection is a standalone report.
        else scans=scans.filter(m=>!m.box&&m.page!==i+1);
        for(const m of meds)scans.push({...m,box,page:i+1,versions:result.versions});
        scans.sort((a,b)=>a.page-b.page);
        cards();
      }catch(error){
        signal.throwIfAborted();
        issues.push("Page "+(i+1)+" · "+error.message);
      }
    }
    if(scans.length&&issues.length<targets.length)showMobileView("results");
    msg(issues.length?issues.join(" ")+" Previous readings are retained.":"Check each reading against the prescription before use.");
  });
}
const visionReferences=new WeakMap();
let visionReferenceQueue=Promise.resolve();

function visionReference(medicine){
  if(!visionReferences.has(medicine)){
    const text=medicine.reference_text||[medicine.name,medicine.strength,medicine.form].filter(Boolean).join(" ");
    const request=visionReferenceQueue.then(()=>{
      if(!scans.includes(medicine))return {status:"no_match"};
      return api("/api/medicine-details",{text});
    }).catch(()=>({status:"unavailable"}));
    visionReferences.set(medicine,request);
    visionReferenceQueue=request;
  }
  return visionReferences.get(medicine);
}

function showVisionUses(card,medicine,local){
  if(medicine.uncertain){
    el(card,"span","Uses unavailable until the medicine name is clear.");
    return;
  }
  if(medicine.generated?.uses){
    el(card,"span","AI-generated, unverified · Uses · "+medicine.generated.uses,"medicine-uses");
    return;
  }
  if(local.uses){
    el(card,"span","Uses · "+local.uses,"medicine-uses");
    return;
  }

  const summary=el(card,"span","Looking up uses…","medicine-uses");
  summary.setAttribute("aria-live","polite");
  visionReference(medicine).then(result=>{
    let uses,label;
    if(result.status==="candidate"||result.status==="ingredient"){
      uses=result.information.uses;
      label=result.status==="candidate"?"Possible match · "+result.candidate+" (unconfirmed) · Uses":"Uses of "+result.ingredient;
    }else if(result.status==="found"){
      uses=result.label.details.uses?.join(" ");
      label="Uses · U.S. reference for "+result.label.ingredient;
    }
    if(uses)summary.textContent=label+" · "+uses;
    else if(medicine.generated?.uses)summary.textContent="AI-generated, unverified · Uses · "+medicine.generated.uses;
    else if(result.status==="unavailable")summary.textContent="Uses lookup temporarily unavailable.";
    else summary.textContent="No sourced uses available for this reading.";
  });
}

function visionCards(){
  const list=$("pageScan");list.replaceChildren();
  $("pageScanArea").hidden=$("saveArea").hidden=$("assistantArea").hidden=!scans.length;
  $("empty").hidden=!!scans.length;
  $("resultCount").textContent=scans.length?scans.length+" to review · Select a name for details":"";
  for(const m of scans){
    const local=m.product?.clinical||m.information||{};
    const b=button(list,"",()=>{
      show(m.page-1);
      const d=$("detail"),f=$("facts");f.replaceChildren();
      $("title").textContent=m.name;
      preview(f,m);
      el(f,"p","Unverified reading · Page "+m.page);
      el(f,"p",[m.form,m.strength,m.frequency].filter(Boolean).join(" · ")||"No additional instructions read.","evidence");
      if(m.product||m.information){
        el(f,"h3","Reference information · "+m.candidate);
        el(f,"p","Check the exact product and formulation with a pharmacist.");
        referenceDetails(f,m.product,local);
      }else{
        if(m.uncertain)el(f,"p","The handwriting is unclear. Try a closer crop or check with the prescriber.");
        if(m.listing)el(f,"p","Catalog spelling · "+m.listing+" · name only, product unconfirmed");
        else if(m.candidate&&m.candidate!==m.name)el(f,"p","Possible spelling · "+m.candidate+" (unconfirmed)");
      }
      if(!m.uncertain&&m.generated){
        el(f,"h3","AI-generated information · unverified, not medical advice");
        el(f,"p","Generated by the AI engine from the medicine name and may be wrong — confirm with a pharmacist.");
        for(const [key,title] of Object.entries({composition:"Composition",uses:"Uses",side_effects:"Possible side effects",precautions:"Precautions"}))
          if(m.generated[key])el(f,"p",title+" · "+m.generated[key]);
      }
      if(!m.uncertain){
        const text=m.reference_text||[m.name,m.strength,m.form].filter(Boolean).join(" ");
        showDrugLabel(f,text,local,()=>visionReference(m));
      }
      button(f,"Try a closer crop",()=>{d.close();showMobileView("preview");$("manual").onclick();canvas.focus()});
      $("back").onclick=()=>d.close();d.onclose=()=>b.focus();d.showModal();d.scrollTop=0;
    });
    b.className="card medicine";
    el(b,"span","Page "+m.page+" · "+(m.uncertain?"Unclear handwriting":"Review required"));
    el(b,"strong",m.name);
    const extra=[m.form,m.strength,m.frequency].filter(Boolean).join(" · ");
    if(extra)el(b,"span",extra);
    showVisionUses(b,m,local);
  }
}
function unchanged(row,layout,regions,page){
  if(row.error||!layout.catalog||row.versions?.catalog!==layout.catalog||
     row.rotation!==page.rotation||row.source!==layout.mode||
     row.alternativesEnabled!==($("readAlternatives").checked===true))return false;
  const models=Object.entries(layout.models||{});
  return models.length>0&&models.every(([k,m])=>m.sha256&&m.sha256===row.versions.models?.[k]?.sha256)&&
    regions.some(box=>JSON.stringify(box)===JSON.stringify(row.box));
}
function analyze(scope=null){return work(async signal=>{
  scanning=signal;
  let errors=0,last="",count=0;const warnings=new Set(scope?["Reviewed the selected area only."]:[]);
  active=null;cards();
  const allLines=$("allLines").checked;
  for(const i of scope?[scope.page]:pages.keys()){
    show(i);msg("Finding lines on page "+(i+1)+"…");
    try{
      const page=pages[i].c,source=scope?cropCanvas(page,scope.box):page,preview=pagePreview(source);
      const layout=await api("/api/locate",{image:jpeg(preview),all_lines:allLines},signal);
      const {mode,truncated,quality=[]}=layout;
      const regions=layout.regions.map(box=>scaleBox(box,source.width/preview.width,source.height/preview.height,scope?.box));
      signal.throwIfAborted();
      // Replace one page only after locating it successfully. A busy reader must not erase earlier pages.
      if(truncated)warnings.add("Page "+(i+1)+" truncated. Add missed regions manually.");
      for(const hint of quality)warnings.add(hint);
      if(regions.length)items=items.filter(a=>a.page!==i+1||(scope&&!overlaps(a.box,scope.box))||
        unchanged(a,layout,regions,pages[i])||a.source==="manual"||a.separate||a.correction||a.selection||a.user_instruction);
      for(const [n,box] of regions.entries()){
        if([...items,...excluded].some(r=>r.page===i+1&&(sameEntry(r.box,box)||sameEntry(r.originalBox,box))))continue;
        msg("Reading page "+(i+1)+" · region "+(n+1)+" of "+regions.length);
        try{items.push(await read(i,box,mode,signal));count++}
        catch(e){signal.throwIfAborted();errors++;last=e.message;items.push({box,page:i+1,source:mode,status:"unreadable",raw_text:"",fields:{},error:last})}
        cards();draw();
      }
    }catch(e){signal.throwIfAborted();errors++;last=e.message}
  }
  const pending=items.filter(row=>needsRetry(row)&&
    (!scope||(row.page===scope.page+1&&overlaps(row.box,scope.box))));
  await retryUncertain(pending,signal);
  const nearby=items.filter(row=>(!scope||(row.page===scope.page+1&&overlaps(row.box,scope.box)))&&
    row.box?.context?.length&&!row.context_readings&&!row.error);
  if(nearby.length&&$("deferContext").checked){
    warnings.add("Nearby instructions not read. Open a result to read them.");
  }else for(const [i,row] of nearby.entries()){
    msg("Checking strengths and directions · item "+(i+1)+" of "+nearby.length);
    try{await readContext(row,signal);cards()}
    catch(e){signal.throwIfAborted();errors++;last=e.message}
  }
  msg([...warnings,errors?"Partial result. "+last+" Retry or add a region.":(count||items.length)?"Review each line. Add missed regions manually.":
    "Select a tighter area around the medicine list, or read one name."].join(" "));
})}
function composition(row){
  const id=row.product?.identity;
  return id?Object.entries(id.composition).map(([k,v])=>k+" "+v).join(" + "):row.information?.generic_name;
}
$("undo").onclick=()=>{
  const row=excluded.pop();if(!row)return;
  items.push(row);active=row;show(row.page-1);cards();
};
// Prices arrive filtered for freshness and a single product from the local DB.
function priceLabels(prices){
  const packs=new Map();
  for(const p of prices){
    if(!(p.amount>0&&p.quantity>0)||p.availability!=="available"||p.currency!=="INR")continue;
    const key=JSON.stringify([p.product,p.category,p.quantity,p.unit]);
    if(!packs.has(key))packs.set(key,[]);
    packs.get(key).push(p.amount);
  }
  return Array.from(packs,([key,values])=>{
    const [,category,quantity,unit]=JSON.parse(key);
    const lo=Math.min(...values),hi=Math.max(...values);
    return category+" · ₹"+lo+(hi>lo?"–₹"+hi:"")+" / "+quantity+" "+unit;
  });
}
function saveable({item}){
  if(spellingPreview(item)||item.related_reference)return false;
  return medicineEvidence(item) || !!item.correction;
}
function spellingPreview(row){
  return !row.correction && !row.candidate && row.suggestion && row.spelling_edits?.length;
}
function relatedLabel(row){
  const related=row.related_reference;
  return related?"Possible catalog match · "+related.name:"";
}
function secondaryRole(row){
  if(row.kind==="schedule")return "Timing";
  if(row.selection||row.correction||row.separate||row.source==="manual")return "";
  if(row.source!=="line proposals")return "";
  const text=(row.raw_text||"").trim();
  if(/^(?:clinic|hospital|health centre|medical centre|dr[.]|doctor|patient|age|address|date|signature|phone|tel|fax|email|www[.])(?:[ :]|$)/i.test(text)||
     /^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$/.test(text))return "Possible page information";
  if(/^(?:after food|before food|empty stomach|twice weekly|daily|for \d+ (?:days?|weeks?|months?))$/i.test(text))return "Possible instructions";
  return "";
}
function retryReference(row){
  if(row.correction||row.selection||row.product||row.candidate||row.suggestion||
     row.options?.length||row.related_reference||row.candidates?.length||
     !row.comparison?.comparable||row.comparison.names?.length!==1)return null;
  return row.comparison.names[0];
}
function singleAlternative(row){
  const retry=retryReference(row);
  if(retry&&!retry.example)return retry;
  if(row.correction||row.selection||row.candidate||row.suggestion||row.related_reference||
     row.product||row.options?.length||row.candidates?.length!==1||secondaryRole(row))return null;
  const only=row.candidates[0];
  return only.method==="beam"&&only.evidence&&!only.example?only:null;
}
function medicineEvidence(row){
  if(secondaryRole(row))return false;
  return row.kind!=="schedule" && !!(row.related_reference || spellingPreview(row) || row.selection || row.product || row.information ||
    row.options?.length || row.candidates?.length || (!row.correction && row.candidate));
}
const cardButtons=new Map();
$("toggleRegions").onclick=()=>{
  reviewToggled=true;
  $("unmatched").hidden=!$("unmatched").hidden;
  $("toggleRegions").setAttribute("aria-expanded",String(!$("unmatched").hidden));
};
const unclear="This crop is too unclear for a reliable match. Try a tighter crop or upload a clearer photo. If it’s still unclear, check with the prescriber or a pharmacist.";
function cards(){
  if(vision)return visionCards();
  $("undo").hidden=!excluded.length;
  cardButtons.clear();
  $("cards").replaceChildren();$("unmatched").replaceChildren();
  const groups=reviewGroups(items);
  $("secondaryRows").replaceChildren();
  const other=groups.filter(({item})=>secondaryRole(item)).length;
  $("secondaryArea").hidden=!other;
  const pending=groups.filter(({item})=>!medicineEvidence(item)).length-other;
  $("unmatchedArea").hidden=!pending;
  const failed=groups.filter(({item})=>item.error&&item.reason!=="insufficient image detail").length;
  $("resultCount").textContent=groups.length?
    [groups.length-other-pending+" with medicine suggestions",pending+" to review",...(failed?[failed+" failed"]:[])].join(" · "):"";
  if(pending&&!reviewToggled&&(pending===groups.length-other||items.some(retryReference)))$("unmatched").hidden=false;
  const spellings=groups.filter(({item})=>!medicineEvidence(item)&&item.suggestion).length;
  $("toggleRegions").textContent="Medicine Lines to Review ("+pending+")"+
    (spellings?" · "+spellings+" spelling suggestion"+(spellings===1?"":"s"):"");
  $("toggleRegions").setAttribute("aria-expanded",String(!$("unmatched").hidden));
  $("empty").hidden=groups.length>0;
  $("empty").textContent=pending?"Open a region to review its text, or select a tighter crop.":"Readings will appear here after analysis.";
  $("saveArea").hidden=!groups.some(saveable);
  groups.forEach(({item:row,notes},n)=>{
    const matched=medicineEvidence(row);
    const role=secondaryRole(row);
    const b=button(role?$("secondaryRows"):$(matched?"cards":"unmatched"),"",()=>{if(!job)details(row,n);else if(job.signal===scanning)details(row,n,null,true)});
    cardButtons.set(row,b);
    b.className="card"+(active===row?" chosen":"");
    b.setAttribute("data-region",String(n));
    if(row.item_id)b.setAttribute("data-item-id",row.item_id);
    if(role){
      el(b,"strong",role+" · Item "+(n+1));
      preview(b,row);
      el(b,"span","Open to inspect or recrop.");
      return;
    }
    const retry=retryReference(row);
    el(b,"em","Item "+(n+1)+" · Page "+row.page+" · "+(row.correction?"User correction · review required":retry?"Second reading · needs review":row.status));
    el(b,"strong",row.kind==="schedule"?"Timing marks · check association":row.correction||row.candidate||relatedLabel(row)||(spellingPreview(row)?"Possible spelling · "+row.suggestion:"")||(retry?"Possible · "+retry.name:row.reason==="insufficient image detail"?"Unclear crop":row.error?"Reading failed":row.candidates?.length?"Possible · "+row.candidates[0].name:"Review region "+(n+1)));
    const pair=el(b,"span","","crop-pair");
    preview(pair,row);
    if(row.source==="manual"||matched||row.box?.word)el(pair,"span",row.raw_text?"Original · "+row.raw_text:row.error&&row.reason!=="insufficient image detail"?"Read unavailable":"Unclear handwriting");
    for(const c of row.candidates||[])if(c.explanation)el(b,"span",c.explanation);
    if(row.retryError)el(b,"span","Second reading failed · "+row.retryError);
    if(row.comparison)el(b,"span","Contrast copy · "+(row.comparison.raw||"Unclear"));
    if(!retry)for(const c of row.comparison?.names||[])el(b,"span","Possible name from second reading · "+c.name+" · unconfirmed");
    const fragment=uncertainWord(row,session?.names||[]);
    if(fragment&&!secondaryRole(row))el(b,"span","Check spelling · "+fragment.name+" · unclear ending “"+fragment.suffix+"”");
    const form=observedForms(row);
    if(form.length)el(b,"span","Written form · "+form.join(", ")+" · check");
    if(row.box?.context?.length&&!row.context_readings)el(b,"span","Nearby instructions not read");
    else if(row.box?.partial_name)el(b,"span","Name fragment · check the full line for suffixes and strength");
    else if(row.box?.word)el(b,"span",row.box.context?.length?"Check strength, combination and directions below":"Word only · check the rest of this line");
    if(row.related_reference)el(b,"span","Check the name, strength and form against the prescription.");
    if(timing(row))el(b,"span",timing(row));
    if(row.user_instruction){
      el(b,"span","Your instruction transcription · "+row.user_instruction.text);
      if(timing(row.user_instruction))el(b,"span",timing(row.user_instruction));
    }else if(row.context_readings?.length){
      const fields=row.context_readings.flatMap(ctx=>observations(ctx));
      el(b,"span",fields.length?"Check nearby text · "+fields.join(" · "):"Instructions unclear · open to check original");
    }
    const alternative=singleAlternative(row);
    if(alternative&&!retry)el(b,"span","Alternate reading · "+alternative.evidence+" · spelling and formulation unconfirmed");
    const alternatives=(row.candidates||[]).filter(c=>!c.explanation&&c!==alternative).map(c=>c.name).filter(name=>name!==row.candidate&&name!==row.suggestion&&name!==row.related_reference?.name);
    if(alternatives.length)el(b,"span","Other possible names · "+alternatives.join(", "));
    if(!matched){
      if(row.kind!=="schedule"&&!row.correction&&!row.error){
        if(row.source==="manual"||row.box?.word){

          if(row.secondary&&row.secondary!==row.raw_text)el(b,"span","Second reading · "+row.secondary);
        }else if(row.raw_text?.trim()){
          el(b,"span","Open to inspect the unverified text");
        }
      }
      if(retry)el(b,"span","Alternative OCR · "+retry.evidence+" · identity unconfirmed");
      else if(row.comparison)el(b,"span",row.comparison.names.length?"Several possibilities. Open to compare.":"Unresolved after rechecking. Try a tighter crop or consult the prescriber or pharmacist.");
      else if(row.suggestion)el(b,"span","Similar spelling · "+row.suggestion+" · compare with image");
      else if(row.reason==="insufficient image detail")el(b,"span",unclear);
      else if(row.reason==="reading reached token limit")el(b,"span","Incomplete reading. Select one shorter line and retry.");
      else if(row.error)el(b,"span",row.error);
      else if(row.kind!=="schedule"&&!row.correction)el(b,"span",row.status==="catalog match unavailable"
        ?"No verified catalog record for this reading."
         :row.status==="unreadable"&&!row.reason?unclear:"Check the original or adjust the crop.");
      for(const note of notes){
        el(b,"span",timing(note)||"Possible instructions · check the handwriting");
        preview(b,note);
      }
      return;
    }
    if(["checkpoint disagreement","crop disagreement"].includes(row.reason)){
      el(b,"span","Readings disagree · check the name");
      el(b,"span","First OCR · "+(row.raw_text||"Unreadable"));
      el(b,"span","Second OCR · "+(row.secondary||"Unreadable"));
    }
    for(const note of notes){
      el(b,"span",timing(note)||"Possible instructions · check the handwriting");
      preview(b,note);
    }
    if(row.kind==="schedule")return;
    if(row.selection)el(b,"span","Your choice · unverified · "+row.product.identity.brand+" "+row.product.identity.strength+" "+row.product.identity.form);
    if(row.suggestion&&!spellingPreview(row))el(b,"span","Similar spelling · "+row.suggestion+" · compare with image");
    if(row.reason==="no compatible formulation")el(b,"span","Conflicting details · check strength, form and route");
    if(row.reason==="ingredient only"&&!row.selection)el(b,"span","Ingredient found · brand unconfirmed");
    if(row.reason==="short name ambiguous")el(b,"span","Short name unclear. Check the full word and strength.");
    if(!row.product&&((!row.correction&&row.candidate)||row.options?.length))el(b,"span","Exact formulation unresolved · open to review");
    if(row.fields.unconfirmed_number)el(b,"span","Number without a unit · "+row.fields.unconfirmed_number.join(", ")+" · check strength");
    const observed=observations(row).filter(v=>v!==timing(row)).join(" · ");
    if(observed)el(b,"span","Observed · "+observed);
    if(row.correction&&!row.selection&&!row.information&&!row.suggestion)el(b,"span",row.options.length?"Choose the matching product to see details.":"No compatible product for this correction.");
    if(!row.correction||row.selection||row.information){
      if(composition(row)&&composition(row)!==row.candidate)el(b,"span",composition(row));
      if(row.product){
        const info=row.product.clinical;
        const effects=[info.common_effects,info.serious_effects].filter(Boolean);
        el(b,"span","Uses · "+(info.uses||"Information unavailable"));
        el(b,"span","Side effects · "+(effects.length?effects.join(" "):"Information unavailable"));
        const labels=priceLabels(row.product.prices);
        el(b,"span",labels.join(" • ")||"Current price unavailable");
        el(b,"em","View precautions and sources");
      }else el(b,"span",row.error||row.information?.uses||alternative?.info?.uses||
        (spellingPreview(row)&&(row.suggestion_info?.uses))||"Information unavailable");
    }
  });
}
function link(parent,url,label){
  if(!/^https:\/\//i.test(url))return;
  const a=el(parent,"a",label);a.href=url;a.target="_blank";a.rel="noopener noreferrer";
}
// Preserve the source canvas. Stretch only the copy used for optional re-reading.
function contrastCrop(source){
  const w=source.width,h=source.height,pad=Math.ceil(h*.15);
  const out=document.createElement("canvas");
  out.width=w+2*pad;out.height=h+2*pad;
  if(out.width*out.height>5000000)throw Error("Select a smaller crop first.");
  const g=out.getContext("2d");
  g.fillStyle="white";g.fillRect(0,0,out.width,out.height);g.drawImage(source,pad,pad);
  const pixels=g.getImageData(pad,pad,w,h),data=pixels.data;
  const histogram=new Uint32Array(256),gray=new Uint8Array(w*h);
  for(let i=0;i<gray.length;i++){
    const j=i*4;
    gray[i]=Math.round(.299*data[j]+.587*data[j+1]+.114*data[j+2]);
    histogram[gray[i]]++;
  }
  function percentile(q){
    let sum=0;
    for(let i=0;i<256;i++)if((sum+=histogram[i])>Math.floor(gray.length*q))return i;
  }
  const lo=percentile(.01),hi=percentile(.85);
  if(hi-lo>30){
    for(let i=0;i<gray.length;i++)data[i*4]=data[i*4+1]=data[i*4+2]=(gray[i]-lo)*255/(hi-lo);
    g.putImageData(pixels,pad,pad);
  }
  return out;
}

function comparableReadings(original,retry){
  // New evidence may offer a name for comparison, never an exact formulation.
  if(original.versions?.models?.secondary||retry.versions?.models?.secondary||
     !original.versions?.models?.primary?.sha256||
     original.versions.models.primary.sha256!==retry.versions?.models?.primary?.sha256||
     original.versions.catalog!==retry.versions.catalog)return false;
  for(const row of [original,retry]){
    if(Object.keys(row.fields||{}).length||row.kind||row.error||
       /disagreement|token limit|incompatible|no compatible/.test(row.reason||""))return false;
  }
  return /^[A-Za-z .-]+$/.test(original.raw_text);
}

function comparisonNames(original,retry){
  if(!comparableReadings(original,retry)||!/^[A-Za-z .-]+$/.test(retry.raw_text))return [];
  return (retry.candidates||[]).filter(c=>/^[a-z]{4,}$/i.test(c.name)&&
    c.evidence?.trim().toLowerCase()===c.name.toLowerCase()).slice(0,3);
}

// A mixed digit/letter suffix is evidence of an unresolved reading. Never
// translate it into a number, retrieve a variant or count it as an identity.
function uncertainWord(row,names){
  if(row.correction||row.selection||row.kind||row.error||row.versions?.models?.secondary||
     Object.keys(row.fields||{}).length||/disagreement|token limit|compatible/.test(row.reason||""))return;
  const reading=row.comparison?.raw||row.raw_text||"";
  if(row.comparison&&!row.comparison.comparable)return;
  const parts=/^([a-z]{4,}) +(\d[a-z]{1,3})$/i.exec(reading.trim());
  if(!parts||/^(mg|ml|mcg|iu|sr|er|xr|cr|g|l)$/i.test(parts[2].slice(1)))return;
  const name=names.find(value=>value.toLowerCase()===parts[1].toLowerCase());
  if(name)return {name,suffix:parts[2]};
}

function needsRetry(row){
  // A second rendering cannot resolve a verifier conflict or missing digits.
  return !!(row.box&&!row.comparison&&!row.error&&!row.correction&&!row.selection&&
    !row.kind&&!row.suggestion&&!secondaryRole(row)&&!medicineEvidence(row)&&
    row.status!=="unsupported"&&row.versions?.catalog&&
    (row.word_count===1||row.name_only||row.source==="manual"&&row.word_count==null)&&
    comparableReadings(row,row)&&/[a-z]{2}/i.test(row.raw_text));
}

async function retryUncertain(rows,signal){
  for(const [i,row] of rows.entries()){
    signal.throwIfAborted();
    if(!items.includes(row))continue;
    msg("Rechecking unclear handwriting and searching the local catalog · "+(i+1)+" of "+rows.length);
    try{
      await secondReading(row,signal);
    }catch(error){
      signal.throwIfAborted();
      row.retryError=error.message;
    }
    cards();
  }
}

async function secondReading(row,signal){
  const crop=cropCanvas(pages[row.page-1].c,row.box.word||row.box);
  const second=await api("/api/read",{image:cropPayload(contrastCrop(crop)),single_entry:true,
    name_only:true,alternatives:true},signal);
  signal.throwIfAborted();
  if(!items.includes(row))return;
  if(second.error)throw Error(second.error);
  const names=comparisonNames(row,second);
  row.comparison={raw:second.raw_text,comparable:comparableReadings(row,second),names};
  row.retryError=null;
  // Only bibliographic links for exact brand spellings. No variant, price
  // or prescribing information may be inferred from the name alone.
  const candidate=retryReference(row);
  if(candidate&&!candidate.info&&!candidate.example){
    try{
      const result=await api("/api/catalog-prefix",{prefix:candidate.name,evidence:row.raw_text},signal);
      signal.throwIfAborted();
      if(!items.includes(row))return;
      const sources=new Map();
      for(const match of result.matches){
        const identity=match.example?.identity, source=match.example?.sources?.identity;
        if(source?.url&&identity?.brand?.toLowerCase()===candidate.name.toLowerCase())
          sources.set(source.url,{url:source.url,publisher:source.publisher,retrieved:source.retrieved});
      }
      candidate.identitySources=[...sources.values()];
    }catch(error){
      signal.throwIfAborted();
      candidate.sourceError=true;
    }
  }
}

function compareCrop(row,n){
  $("detail").close();
  return work(async signal=>{
    msg("Comparing handwriting on a higher-contrast copy…");
    await secondReading(row,signal);
    if(!items.includes(row))return;
    msg("Compare both readings with the original. No product selected.");
    details(row,n);
  });
}

function showDrugLabel(parent,text,local,lookup=()=>api("/api/medicine-details",{text})){
  if(!text||(!session?.user))return;
  if(local.uses&&local.precautions&&(local.common_effects||local.serious_effects))return;
  const section=el(parent,"section","","drug-label");
  const status=el(section,"p","Looking up a drug label…");
  status.setAttribute("role","status");
  lookup().then(result=>{
    if(result.status==="no_match"){
      status.textContent="No verified reference for this reading. Check the original name or try a closer crop.";
      return;
    }
    if(!result.status){section.remove();return}
    if(result.status==="candidate"||result.status==="ingredient"){
      section.replaceChildren();
      if(result.status==="candidate"){
        el(section,"h3","Possible match · "+[result.candidate,result.strength,result.form].filter(Boolean).join(" "));
        el(section,"p","Unconfirmed. Check the medicine name with your pharmacist before relying on this information.");
      }
      el(section,"h3","About "+result.ingredient);
      for(const [key,title] of Object.entries({uses:"Uses",common_effects:"Common side effects",serious_effects:"Serious side effects",precautions:"Precautions"})){
        if(result.information[key]){
          el(section,"strong",title);
          el(section,"p",result.information[key]);
        }
      }
      for(const url of result.information.information_source.split(" | "))link(section,url,"Ingredient information source");
      link(section,result.product_source,"Manufacturer’s product listing");
      return;
    }
    if(result.status!=="found"){
      status.textContent=result.status==="unavailable"?"The drug information API is temporarily unavailable.":"No compatible drug label was found.";
      return;
    }
    const label=result.label;
    section.replaceChildren();
    el(section,"h3","U.S. drug label · "+label.ingredient);
    el(section,"p","Reference for the ingredient and form. The U.S. product and strength may differ from this prescription.");
    for(const [key,title] of Object.entries({uses:"Uses",side_effects:"Reported side effects",warnings:"Warnings and precautions"})){
      const snippets=label.details[key];
      if(snippets?.length){
        el(section,"strong",title);
        for(const snippet of snippets)el(section,"p",snippet);
      }
    }
    link(section,label.source_url,"Read the full label on DailyMed");
  }).catch(()=>{status.textContent="The drug information API is temporarily unavailable."});
}
function referenceDetails(f,record,info,possible){
    const id=record?.identity||{};
    if(info.scope)el(f,"p",info.scope);
    const missing=[];
    for(const [label,value] of Object.entries({"Brand":id.brand,"Manufacturer":id.manufacturer,"Composition":record?composition({product:record}):info.generic_name,"Strength":id.strength,"Form":id.form,"Release":id.release,"Route":id.route,"Uses":info.uses,"Common side effects":info.common_effects,"Serious side effects":info.serious_effects,"Precautions":info.precautions,"Contraindications":info.contraindications,"Interactions":info.interactions})){
      if(!value){missing.push(label);continue}
      el(f,"strong",label);el(f,"p",value);
    }
    if(missing.length)el(f,"p","Information unavailable · "+missing.join(", "));
    el(f,"h3","Indian prices");
    const prices=record?.prices||[];
    const priceLines=priceLabels(prices);
    for(const label of priceLines)el(f,"p",label);
    if(!priceLines.length){el(f,"p","Current price unavailable");link(f,"https://nppaipdms.gov.in/NPPA/PharmaSahiDaam/searchMedicine","Check Pharma Sahi Daam")}
    for(const price of prices)link(f,price.source.url,price.category+" · ₹"+price.amount+" / "+price.quantity+" "+price.unit+" · "+price.source.publisher+" · "+price.retrieved);
    el(f,"h3","Sources");

    if(possible?.sourceError)el(f,"p","Catalog source lookup unavailable.");
    if(possible?.identitySources?.length){
      el(f,"p","Catalog spelling only. The listed product and strength are unconfirmed.");
      for(const source of possible.identitySources)
        link(f,source.url,possible.name+" · "+source.publisher+" · retrieved "+source.retrieved);
    }
    const seen=new Set();
    for(const s of Object.values(record?.sources||{}))if(!seen.has(s.url)){link(f,s.url,s.publisher+" · retrieved "+s.retrieved+" · "+s.revision);seen.add(s.url)}
    for(const url of new Set([info.information_source,info.name_source].filter(Boolean).flatMap(s=>s.split(" | ")))) {
      if(URL.canParse(url))link(f,url,"Reference · "+new URL(url).hostname);
    }
}
function details(row,n,view=null,reading=false){
  active=row;show(row.page-1);cards();
  const alternative=!view&&singleAlternative(row);
  const d=$("detail"),f=$("facts");f.replaceChildren();$("title").textContent=(view?"Review "+view.name:"")||row.correction||row.candidate||relatedLabel(row)||(spellingPreview(row)?"Possible spelling · "+row.suggestion:alternative?"Possible · "+alternative.name:"Check this region");
  const evidence=el(f,"div","","evidence");el(evidence,"strong","Prescription text · review required");
  el(evidence,"p",row.raw_text||"Unreadable");
  preview(evidence,row);
  if(row.comparison){
    el(evidence,"p","Contrast copy · "+(row.comparison.raw||"Unreadable"));
    for(const c of row.comparison.names){
      el(evidence,"p","This may read "+c.name+" because a second decoding produced that spelling. The identity and formulation remain uncertain.");
      if(!view)button(evidence,"View reference · "+c.name,()=>details(row,n,c));
    }
    if(!row.comparison.names.length&&!medicineEvidence(row))el(evidence,"p","No reliable match after two readings. Try a tighter crop or check with the prescriber or pharmacist.");
  }else if(!reading&&!view&&row.box&&!row.error&&!row.correction&&!row.selection&&!row.kind&&
            !secondaryRole(row)&&!row.versions?.models?.secondary&&row.status!=="unsupported"){
    button(evidence,"Recheck handwriting",()=>compareCrop(row,n));
  }
  const fragment=uncertainWord(row,session?.names||[]);
  if(fragment&&!secondaryRole(row)){
    el(evidence,"p","The letters match the catalog spelling "+fragment.name+". The ending “"+fragment.suffix+"” is unclear. The strength and unit are unresolved.");
  }
  if(row.box?.word){
    if(row.box.partial_name&&!row.correction)el(evidence,"p","Only part of this line was read. Read the whole entry to check the suffix, form and strength.");
    el(evidence,"strong","Word sent to the reader");
    preview(evidence,{page:row.page,box:row.box.word});
    if(row.box.context?.length&&!row.context_readings){
      el(evidence,"p","Nearby instructions not read. Check the lines below against this name.");
      for(const box of row.box.context)preview(evidence,{page:row.page,box});
      if(!job)button(evidence,"Read nearby instructions",()=>{
        if(job||!items.includes(row))return;
        d.close();
        return work(async signal=>{
          msg("Reading nearby instructions…");
          await readContext(row,signal);
          if(!items.includes(row))return;
          msg("Check the instructions and which medicine they belong to.");
          if(!d.open)details(row,n);
          else cards();
        });
      });
    }else if(!row.context_readings?.length)el(evidence,"p","Check the original for strength and instructions.");
    else el(evidence,"strong","Nearby lines · check that they belong to this entry");
    for(const [i,ctx] of (row.context_readings||[]).entries()){
      const box=row.box.context?.[i];
      if(box)preview(evidence,{page:row.page,box});
      el(evidence,"p","Unverified text · "+(ctx.raw_text||"Unreadable"));
      for(const line of observations(ctx))el(evidence,"div",line+" (check)");
    }
  }
  if(timing(row))el(evidence,"p",timing(row));
  if(alternative&&!row.comparison)el(evidence,"p","Alternate reading · "+alternative.evidence+". Compare the spelling with the original. This possible name is unconfirmed.");
  if(view?.evidence && view.evidence!==row.raw_text)el(evidence,"p","Alternative OCR · "+view.evidence);
  if(row.secondary)el(evidence,"p","Second reading · "+(row.check_method||"")+" · "+row.secondary);
  if(row.pdf_check)el(evidence,"p","PDF text · "+row.pdf_check);
  if(row.reason)el(evidence,"p",row.reason.replaceAll("_"," "));
  for(const [k,v] of Object.entries(row.fields))el(evidence,"div",k.replaceAll("_"," ")+" · "+v.join(", ")+" (check)");
  for(const note of reviewGroups(items).find(g=>g.item===row)?.notes||[]){
    el(evidence,"strong","Possible instructions · grouping uncertain");
    preview(evidence,note);
    el(evidence,"p","Unverified OCR · "+(note.raw_text||"Unreadable"));
    el(evidence,"p",timing(note)||"Check the original. No dose or frequency confirmed.");
    if(!reading)button(evidence,note.kind==="schedule"?"Detach timing marks":"Review as separate medicine",()=>{
      note.separate=true;d.close();cards();draw();
    });
  }
  if(secondaryRole(row)&&row.kind!=="schedule"){
    el(f,"p","Possible page information. Recrop if this contains a medicine.");
  }else if(row.kind==="schedule"){
    el(f,"p","Timing evidence only. Check which medicine this belongs to.");
  }else if(view||!row.correction||row.selection||row.information){
    const reference=view?{name:view.name,example:view.example,information:view.info}:row.related_reference||alternative&&{information:alternative.info};
    const record=!view&&row.selection?row.product:null;
    if(!record&&(row.options?.length||view?.example||row.suggestion_product||reference?.example)){
      el(f,"p","Confirm the exact product below only if the original supports it. Correct the text first if needed.");
    }
    const primaryInfo=view?null:row.information||(spellingPreview(row)&&row.suggestion_info);
    const info=record?record.clinical:reference?.example?{}:(reference?.information||primaryInfo||{});
    el(f,"h3",view?.catalogSearch?"Catalog search result · compare with the crop":reference?"Catalog reference · prescription match unconfirmed":spellingPreview(row)?"Candidate information · spelling unconfirmed":row.selection?"Your product choice · unverified":"General information · selected facts only");
    if(reference||spellingPreview(row))el(f,"p","Catalog details describe the possible match. Verify all written numbers and units in the image.");
    if(view||alternative||medicineEvidence(row))el(f,"p","Identity confidence unavailable.");
    referenceDetails(f,record,info,view||alternative);
    if(!reading&&!view&&!reference&&!row.error&&!String(row.reason||"").includes("disagreement")&&
       (row.selection||row.candidate&&row.status==="candidate identified")){
      showDrugLabel(f,row.correction||row.raw_text,info);
    }
  }else el(f,"p",row.options.length?"Choose a product only if the original supports it.":"No compatible product for this correction. Information unavailable.");
  if(reading){
    previewRow=row;
    el(f,"p","Analysis continues. Check the final reading before editing or choosing a product.");
    return openDrawer();
  }
  button(evidence,"Recrop and retry",()=>{
    d.close();editing=row;showMobileView("preview");
    $("nameOnly").checked=!!row.name_only;select({...(row.box.word||row.box)});canvas.focus()
  });
  if(row.box?.word){
    button(evidence,"Read whole entry",()=>{
      d.close();editing=row;showMobileView("preview");$("nameOnly").checked=false;
      const {x,y,w,h}=row.box;
      const bottom=Math.max(y+h,...(row.box.context||[]).map(strip=>strip.y+strip.h));
      select({x,y,w,h:bottom-y});canvas.focus();
    });
  }
  button(evidence,"Exclude region",()=>{d.close();excluded.push(row);items=items.filter(a=>a!==row);active=null;cards();draw();$("undo").focus()});
  const feedback=el(f,"p");feedback.setAttribute("role","status");
  async function lookup(path,body){
    const request=Symbol();row.lookup=request;
    feedback.textContent="Checking local catalog…";
    try{
      const result=await api(path,body);
      if(row.lookup===request&&items.includes(row)&&d.open&&active===row){
        feedback.textContent="";
        return result;
      }
    }catch(error){
      if(row.lookup===request)feedback.textContent=error.message;
    }
  }
  if(!view&&!secondaryRole(row)&&!row.selection&&row.reason==="short name ambiguous"){
    const spelling=(row.correction||row.raw_text||"").trim();
    if(/^[a-z]{3,4}$/i.test(spelling)){
      el(evidence,"p","A short word can match a different medicine. Check the full spelling before using the reference.");
      button(evidence,"Look up exact spelling · "+spelling,async()=>{
        const result=await lookup("/api/catalog-prefix",{prefix:spelling,evidence:spelling});
        if(!result)return;
        const match=result.matches.find(m=>m.info&&m.name.toLowerCase()===spelling.toLowerCase());
        if(match)details(row,n,{...match,catalogSearch:true});
        else feedback.textContent="No verified catalog record for this reading.";
      });
    }
  }
  if(view)button(f,"Back to this reading",()=>details(row,n));
  const tools=el(f,"details","","optional-tools");
  el(tools,"summary","Optional review tools");
  if(!view&&!secondaryRole(row)&&row.kind!=="schedule"&&!row.product){
    el(tools,"h3","Browse the catalog");
    const letters=field(tools,"First letters");letters.maxLength=30;
    if(row.comparison?.raw){
      const word=row.comparison.raw.match(/^[A-Za-z]{4,}(?=\s|$)/)?.[0];
      if(word)button(tools,"Use visible letters · "+word,()=>{
        letters.value=word;
        letters.focus();
        el(matches,"p","Only the letters were copied. Check every digit on the original before choosing a variant.");
      });
    }
    if(row.candidates?.length&&!secondaryRole(row)){
      button(tools,"See more",()=>{
        letters.value=row.candidates[0].name.slice(0,2);
        letters.focus();
        search.onclick();
      });
    }
    const forms=row.correction?[]:observedForms(row);
    el(tools,"p","Search respects the written strength and form.");
    const matches=el(tools,"div");
    const search=button(tools,"Search catalog",async()=>{
      matches.replaceChildren();
      const result=await lookup("/api/catalog-prefix",{prefix:letters.value,form:forms.length===1?forms[0]:"",evidence:row.correction||row.raw_text||""});
      if(!result)return;
      if(!result.matches.length){el(matches,"p","No compatible catalog entry for those letters. Check the spelling, strength and form.");return}
      el(matches,"p",result.total>result.matches.length?
        "Showing "+result.matches.length+" of "+result.total+" catalog entries. Enter more letters to narrow the list.":
        "Catalog entries to compare with the original.");
      for(const match of result.matches){
        const identity=match.example?.identity;
        const text=[match.name,identity?.strength,identity?.form,identity?.release].filter(Boolean).join(" · ");
        button(matches,text,()=>details(row,n,{...match,catalogSearch:true}));
      }
    });
  }
  if(!view&&!secondaryRole(row)&&row.options?.length&&(!row.box?.partial_name||row.correction)){
    el(f,"h3",row.reason==="ingredient only"?"Catalog products with this ingredient":"Explicit product choice · unverified");
    if(row.reason==="ingredient only")el(f,"p","The ingredient does not establish a brand. Choose only if the original identifies that product.");
    for(const id of row.options)button(f,[id.brand,id.strength,id.form,id.release,id.manufacturer].filter(Boolean).join(" "),async()=>{
      const result=await lookup("/api/product",{text:row.correction||row.raw_text,id:id.id});
      if(!result)return;
      row.selection=id.id;row.product=result.product;row.selectionCatalog=result.catalog;
      cards();details(row,n);
    });
  }
  if(row.kind!=="schedule"){
    const direction=field(tools,"Written instructions · transcribe only what you see","text",row.user_instruction?.text||"");
    direction.maxLength=256;
    button(tools,"Update instructions",async()=>{
      const text=direction.value.trim();
      const checked=text?await lookup("/api/instruction",{text}):null;
      if(text&&!checked)return;
      row.user_instruction=checked;
      cards();details(row,n);
    });
    if(row.user_instruction){
      el(f,"p","Your transcription · verify against the original");
      for(const line of observations(row.user_instruction))el(f,"p",line);
    }
  }
  const fix=field(tools,"Correct transcription","text",row.correction||"");
  fix.setAttribute("list","options");const list=el(tools,"datalist");list.id="options";
  for(const name of session?.names||[])el(list,"option").value=name;
  if(row.suggestion&&row.proposed_text){
    for(const edit of row.spelling_edits||[]){
      const change=edit.operation==="delete"?"remove "+edit.before:
        edit.operation==="insert"?"insert "+edit.after:edit.before+" → "+edit.after;
      el(tools,"p","Possible edit at character "+edit.position+" · "+change);
    }

    button(tools,"Copy spelling · "+row.suggestion,()=>{
      fix.value=row.proposed_text;fix.oninput();fix.focus();
    });
  }
  if(!row.correction&&!row.selection)for(const c of row.comparison?.names||[]){
    button(tools,"Compare spelling · "+c.name,()=>{fix.value=c.name;fix.oninput();fix.focus()});
  }
  fix.maxLength=100;
  fix.oninput=()=>{row.lookup=null;feedback.textContent=""};
  button(tools,"Confirm my correction",async()=>{
    const text=fix.value.trim();
    if(text.length>100){feedback.textContent="Use a shorter transcription.";return}
    if(!text){feedback.textContent="Enter the spelling you checked.";return}
    const result=await lookup("/api/correction",{text});
    if(!result)return;
    Object.assign(row,{selection:null,selectionCatalog:null,correction:text,product:null,comparison:null,
      information:result.information,options:result.options,kind:result.kind,correctedFrequency:result.frequency,
      related_reference:null,candidates:[],reason:result.reason,suggestion:result.suggestion,suggestion_info:result.suggestion_info,spelling_edits:result.spelling_edits,proposed_text:result.proposed_text});
    cards();details(row,n);
  });
  if(row.candidates?.length&&!secondaryRole(row)&&!row.selection){
    el(f,"h3","Possible names");
    for(const candidate of row.candidates){
      if(candidate.explanation)el(f,"p",candidate.explanation);
      button(f,"View "+candidate.name,()=>details(row,n,candidate));
      if(candidate.method==="partial")button(f,"Compare spelling · "+candidate.name,()=>{
        tools.open=true;
        fix.value=row.raw_text.replace(/[a-z?]+(?:…|[.]{2,}|[?][a-z]*)/i,candidate.name);
        fix.oninput();fix.focus();
      });
    }
  }
  if(!row.fields.duration?.length&&!row.context_readings?.some(line=>line.fields?.duration?.length)){
    el(f,"p",row.box?.context?.length&&!row.context_readings?"Duration not checked.":row.name_only?"Duration not available in this selection.":"Duration not stated in the readable text.");
  }
  openDrawer();
  function openDrawer(){
    d.onclose=()=>{
      previewRow=null;
      row.lookup=null;
      if(!items.includes(row))return;
      if(!secondaryRole(row)&&!medicineEvidence(row)&&$("unmatched").hidden)$("toggleRegions").focus();
      else cardButtons.get(row)?.focus();
    };
    $("back").onclick=()=>d.close();
    if(!d.open)d.showModal();
    d.scrollTop=0;
  }
}
$("save").onclick=async()=>{
  if(!session.user)return signInToSave();
  $("save").disabled=true;
  const reviewed=vision?scans.map(m=>({
    raw_text:m.name,page:m.page,box:m.box,candidate:m.candidate,status:"review required",
    versions:m.versions,source:m.box?"vision crop":"vision page",
    fields:Object.fromEntries(["strength","form","frequency"].filter(k=>m[k]).map(k=>[k,[m[k]]]))
  })):reviewGroups(items).filter(saveable).map(({item,notes})=>({...item,
    possibleInstructions:notes.map(({box,raw_text,secondary,correction,fields,correctedFrequency})=>({box,raw_text,secondary,correction,frequency:correctedFrequency??fields.frequency}))}));
  try{await account("save",{items:reviewed,doctor:Number($("doctor").value),issued_on:$("issuedOn").value,consent:true});location.assign("/history")}
  catch(e){
    if(e.message.includes("Sign in")){
      session.user=null;
      showAccountLinks(null);
      signInToSave();
    }
    msg(e.message);$("save").disabled=false;
  }
};

function authUI(parent,done,mode="login"){
  parent.replaceChildren();
  const register=mode==="register";
  const title=register?"Create account":"Sign in";
  el(parent,parent===$("auth")?"h1":"h2",title);
  const form=el(parent,"form");
  const name=field(form,"Name");
  name.autocomplete="username";
  name.required=true;
  name.maxLength=100;
  const password=field(form,"Password","password");
  password.autocomplete=register?"new-password":"current-password";
  password.required=true;
  const error=el(form,"p");
  error.setAttribute("role","alert");
  const submit=el(form,"button",title,"primary");
  form.onsubmit=async event=>{
    event.preventDefault();
    submit.disabled=true;
    try{
      await account(mode,{name:name.value,password:password.value});
      session=await account("me");
      if(!session.user)throw Error("Your browser did not keep the sign-in session. Allow cookies for this site and try again.");
      done();
    }catch(err){
      error.textContent=err.message;
      submit.disabled=false;
    }
  };
  const nav=el(parent,"div","","row");
  button(nav,register?"Sign in":"Create account",()=>authUI(parent,done,register?"login":"register")).className="link";
}
async function profileUI(root,user){
  el(root,"h1","My profile");
  el(root,"p","Signed in as "+user.username+" · These details are optional and private.");
  const values=await account("profile");
  const fields={};
  for(const [key,label,type] of [["full_name","Full name"],["phone","Phone number","tel"],["email","Email","email"],["doctor_details","Doctor details"],["treatment","Treatment name"]])
    fields[key]=field(root,label,type,values[key]);
  const actions=el(root,"div","","row");
  button(actions,"Save profile",async()=>{
    await account("profile",{save:true,...Object.fromEntries(Object.entries(fields).map(([k,input])=>[k,input.value]))});
    msg("Profile saved.");
  }).className="primary";
  button(actions,"Sign out",async()=>{await account("logout");location.assign("/")});
  el(root,"a","Doctor directory").href="/doctors";
}
function showAccountLinks(user){
  $("historyLink").hidden=$("accountLink").hidden=!user;
  $("adminLink").hidden=user?.role!=="admin";
}
function signInToSave(){
  const dialog=$("detail"),facts=$("facts");
  $("title").textContent="Keep this review open";
  authUI(facts,()=>{
    showAccountLinks(session.user);
    dialog.close();
    cards();
    msg("Signed in. Choose Save and exit to keep this review.");
  });
  $("back").onclick=()=>dialog.close();
  dialog.onclose=()=>facts.replaceChildren();
  if(!dialog.open)dialog.showModal();
}
async function init(){
  const path=location.pathname,root=$("other");
  session=await account("me");
  const user=session.user;
  if(!user){
    const auth=$("auth");
    authUI(auth,()=>location.assign("/"));
    auth.hidden=false;
    return;
  }
  showAccountLinks(user);
  root.hidden=path==="/";

  if(path==="/"){
    const state=await api("/api/state");
    vision=state.vision===true;
    $("settings").hidden=$("localCrop").hidden=vision;
    readiness(state.readiness);
    if(vision)$("readiness").textContent="AI Scan sends all pages to the configured AI provider. Crop Scan sends only your selection. Use authorized images only.";
    const notice=$("catalogNotice");
    notice.hidden=state.catalog_lookup_version===1;
    if(!notice.hidden)notice.textContent="Older server detected. Restart the Python app and reload before reviewing medicine matches or looking up corrections.";
    session.names=state.catalog_names||state.medicines.map(r=>r.name);
    for(const d of session.doctors)el($("doctor"),"option",d.name+" · "+d.clinic).value=d.id;
    cards();
    $("home").hidden=false;
    return;
  }
  if(path==="/account"){
    await profileUI(root,user);
  }else if(path==="/doctors"){
    el(root,"h1","Doctor directory");
    el(root,"p","Local records only. No prescriptions or inferred identities are listed.");
    for(const d of session.doctors){const block=el(root,"article");el(block,"strong",d.name);el(block,"p",[d.specialization,d.clinic].filter(Boolean).join(" · "))}
  }else if(path==="/history"){
    el(root,"h1","Saved readings");
    const {records}=await account("history");
    if(!records.length)el(root,"p","You have no saved readings.");
    for(const r of records){
      const block=el(root,"article");el(block,"h2",r.issued_on?"Issued "+r.issued_on:"Issue date unavailable");el(block,"p","Saved "+r.created+" UTC");
      const doctor=session.doctors.find(d=>d.id===r.doctor_id);
      if(doctor)el(block,"p",doctor.name+" · "+doctor.clinic);
      for(const i of r.items){
        const e=i.evidence;
        for(const line of e.context_readings||[])el(block,"p","Nearby text · unverified · "+(line.raw_text||"Unreadable"));
        if(e.user_instruction)el(block,"p","Your instruction transcription · "+e.user_instruction.text);
        for(const note of e.possibleInstructions||[])el(block,"p","Possible instructions · unverified OCR · "+(note.raw_text||"Unreadable"));
        el(block,"p","Page "+e.page+" · "+(e.raw_text||"Unreadable")+" · "+e.status);
        for(const change of i.changes)el(block,"p","User correction · "+change.label+" · "+change.created+" UTC");
        if(e.source?.startsWith("vision ")){
          el(block,"p",["strength","form","frequency"].flatMap(k=>e.fields[k]||[]).join(" · "));
          continue;
        }
        const name=field(block,"Correct this reading");
        button(block,"Record correction",async()=>{await account("correct",{id:i.id,label:name.value});location.reload()});
      }
      button(block,"Delete prescription",async()=>{await account("delete",{id:r.id});block.remove();msg("Deleted.")});
    }
  }else if(path==="/admin"){
    el(root,"h1","Administration");
    const records=await account("admin");
    for(const kind of ["source","product"]){
      el(root,"h2",kind==="source"?"Sources":"Products");
      for(const row of records[kind]){
        const group=el(root,"div","","row");el(group,"strong",row.id);
        button(group,row.enabled?"Disable":"Enable",async()=>{await account("toggle",{kind,id:row.id,enabled:!row.enabled});location.reload()});
      }
    }
    el(root,"h2","Doctor records");
    for(const d of [{},...session.doctors]){
      const group=el(root,"article"),name=field(group,"Doctor","text",d.name),clinic=field(group,"Clinic","text",d.clinic);
      const specialization=field(root,"Specialization (optional)","text",d.specialization||"");
      const update=async active=>{await account("doctor",{id:d.id,name:name.value,clinic:clinic.value,specialization:specialization.value,active});location.reload()};
      button(group,d.id?"Update doctor":"Add doctor",()=>update(true));
      if(d.id)button(group,"Archive",()=>update(false));
    }
  }
}
async function start(){
  try{
    await init();
  }catch(error){
    msg(error.message);
    const auth=$("auth");
    if(auth.hidden&&(!$("home").hidden||!$("other").hidden))return;
    auth.hidden=false;
    auth.replaceChildren();
    el(auth,"h1","Could not load the reader");
    button(auth,"Try again",()=>{
      msg("");
      auth.hidden=true;
      return start();
    });
  }
}
start();
