const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const {signInFixture}=require('./session.cjs');
const {execFileSync}=require('node:child_process');
const real=!!process.env.REAL_MODEL;
const sample=JSON.parse(fs.readFileSync('web/handwriting.json'))[0];
const upload={name:'sample.jpg',mimeType:'image/jpeg',buffer:Buffer.from(sample.data,'base64')};

// Fixture readiness only. Real inference always uses the actual state endpoint.
test.beforeEach(async({page})=>{
  await signInFixture(page);
  if(!real)await page.route('**/api/state',async route=>{
    const response=await route.fetch();
    const json=await response.json();
    json.readiness={primary:{folder:'mock',state:'installed'}};
    await route.fulfill({response,json});
  });
});

test('missing checkpoint blocks analysis',async({page})=>{
  test.skip(real,'Controlled state only');
  await page.route('**/api/state',route=>route.fulfill({json:{medicines:[],readiness:{primary:{folder:'missing',state:'unavailable'}}}}));
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await expect(page.locator('#readiness')).toContainText('Model unavailable');
  await expect(page.locator('#analyze')).toBeDisabled();
});

test('real local OCR through application',async({page})=>{
  test.skip(!real||!process.env.REAL_FIXTURES,'Provide local weights and reviewed REAL_FIXTURES');
  const manifest=JSON.parse(fs.readFileSync(process.env.REAL_FIXTURES));
  expect(manifest.pages.length).toBeGreaterThan(0);
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  for(const fixture of manifest.pages){
    await page.locator('#files').setInputFiles(fixture.image);
    await expect(page.locator('#message')).toContainText('orientation');
    const responses=[];
    const collect=response=>{
      // Context jobs run after all name reads. Collect completed name reads only.
      if(response.status()===200 && response.url().endsWith('/api/reading-status')){
        responses.push(response.json().then(body=>Object.hasOwn(body,'raw_text') ? body : null));
      }
    };
    page.on('response',collect);
    await page.locator('#analyze').click();
    await expect(page.locator('#message')).toContainText('Review each',{timeout:620000});
    page.off('response',collect);
    const readings=(await Promise.all(responses)).filter(Boolean);
    expect(readings).toHaveLength(fixture.items.length);
    expect(readings.length).toBeGreaterThan(0);
    await expect(page.locator('.card')).toHaveCount(readings.length);
    for(const [i,result] of readings.entries()){
      const {raw_text,candidate,fields,status,product_id}=fixture.items[i];
      expect(result).toMatchObject({raw_text,candidate,fields,status});
      expect(result.product?.identity?.id??null).toBe(product_id);
      expect(result.versions.models.primary).toMatchObject({sha256:manifest.sha256,state:'loaded'});
      await expect(page.locator(`[data-region="${i}"]`)).toContainText(status);
    }
  }
});

test.describe('deterministic browser checks',()=>{
  test.skip(real,'Run without REAL_MODEL');

  test('bundled handwriting sample opens in the preview', async ({page})=>{
    await page.goto('/');
    await expect(page.locator('#home')).toBeVisible();
    await page.locator('#files').setInputFiles(upload);
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#message')).toContainText('Check page orientation');
  });
  test('selected list submits only the crop and keeps page coordinates',async({page})=>{
    let preview;
    await page.route('**/api/locate',route=>{
      preview=route.request().postDataJSON().image;
      return route.fulfill({json:{mode:'line proposals',regions:[{x:5,y:7,w:35,h:12}]}});
    });
    await page.route('**/api/read',route=>route.fulfill({json:{
      status:'catalog match unavailable',raw_text:'',fields:{}
    }}));
    await page.goto('/');
    await expect(page.locator('#home')).toBeVisible();
    await page.locator('#files').setInputFiles(upload);
    await page.locator('#manual').click();
    await page.locator('#precise summary').click();
    for(const [i,value] of [20,30,80,70].entries())await page.locator('#coords input').nth(i).fill(String(value));
    await page.locator('#scanSelection').click();
    await expect(page.locator('[data-item-id="1-0-25-37-35-12"]')).toBeVisible();
    const dimensions=await page.evaluate(async data=>{
      const image=new Image();
      image.src='data:image/jpeg;base64,'+data;
      await image.decode();
      return [image.width,image.height];
    },preview);
    expect(dimensions).toEqual([80,70]);
  });
  test('real page parsing, mock OCR responses only',async({page},testInfo)=>{
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/api/read',r=>r.fulfill({json:{status:'candidate identified',candidate:'Example',raw_text:'Example',fields:{form:['tablet']},
      product:{identity:{brand:'Example',composition:{Ingredient:'15 mg'}},clinical:{uses:'Fixture summary'},sources:{identity:{publisher:'Fixture',url:'https://example.org',retrieved:'2026-01-01',revision:'test'}},prices:[{category:'MRP',amount:12,quantity:10,unit:'tablets',source:{url:'https://example.org',publisher:'Fixture'},retrieved:'2026-01-01'}]}}}));
    await page.goto('/');
    await expect(page.locator('#home')).toBeVisible();
    await page.locator('#files').setInputFiles([upload,upload]);
    await expect(page.locator('#page')).toHaveText('Page 1 of 2');
    await page.locator('#rotate').click();for(let n=0;n<3;n++)await page.locator('#rotate').click();
    await page.locator('#analyze').click();
    await expect(page.locator('#message')).toContainText('Review each');
    const card=page.locator('.card').first();
    await expect(card).not.toContainText('Fixture summary');
    await card.click();await expect(page.locator('dialog')).toBeVisible();
    await expect(page.locator('dialog')).not.toContainText('MRP · ₹12 / 10 tablets');
    await expect(page.locator('dialog')).toContainText('Current price unavailable');
    await page.locator('#back').click();await expect(card).toBeFocused();
    await card.click();await page.getByText('Recrop and retry').click();
    await page.locator('#read').click();await expect(page.locator('#message')).toContainText('new reading');
    await page.screenshot({path:testInfo.outputPath('fixture-desktop.png')});
    await page.setViewportSize({width:375,height:812});
    expect(await page.evaluate(()=>document.body.scrollWidth<=innerWidth)).toBeTruthy();
    await page.locator('#viewResults').click();
    await expect(page.locator('#cards .card').first()).toBeVisible();
    await page.locator('#viewPage').click();
    await page.screenshot({path:testInfo.outputPath('fixture-mobile.png'),fullPage:true});
    await page.locator('#camera').setInputFiles(upload);
    await expect(page.locator('.card')).toHaveCount(0);
    await page.locator('#files').setInputFiles({...upload,buffer:Buffer.from('bad')});
    await expect(page.locator('#message')).toContainText('readable');
    expect(errors).toEqual([]);
  });
  test('two scanned PDF pages, paste and drop',async({page})=>{
    await page.goto('/');
    await expect(page.locator('#home')).toBeVisible();
    const buffer=execFileSync('.venv/bin/python',['-c','from PIL import Image;import sys,io;b=io.BytesIO();i=Image.new("RGB",(100,160),"white");i.save(b,"PDF",save_all=True,append_images=[i]);sys.stdout.buffer.write(b.getvalue())']);
    await page.locator('#files').setInputFiles({name:'blank.pdf',mimeType:'application/pdf',buffer});
    await page.locator('#next').click();await expect(page.locator('#page')).toHaveText('Page 2 of 2');
    await page.locator('#analyze').click();await expect(page.locator('#message')).toContainText('Select a tighter area');
    for(const type of ['paste','drop']){
      await page.evaluate(({type,data})=>{
        const dt=new DataTransfer();dt.items.add(new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],'sample.jpg',{type:'image/jpeg'}));
        const event=new Event(type,{bubbles:true,cancelable:true});Object.defineProperty(event,type==='drop'?'dataTransfer':'clipboardData',{value:dt});window.dispatchEvent(event)
      },{type,data:sample.data});
      await expect(page.locator('#message')).toContainText('orientation');
    }
  });
  test('owner only and no self-admin',async({request})=>{
    const call=(k,data)=>request.post('/api/account/'+k,{data});
    const credentials={username:'test'+Date.now(),password:require('node:crypto').randomUUID()};
    expect((await call('register',credentials)).ok()).toBeTruthy();
    expect((await call('admin',{})).status()).toBe(403);
    const {saved}=await(await call('save',{consent:true,items:[{raw_text:'example',fields:{}}]})).json();
    await call('logout',{});
    expect((await call('history',{})).status()).toBe(403);
    await call('login',credentials);
    expect((await call('delete',{id:saved})).ok()).toBeTruthy();
  });
});

test('controlled reader failure retains a good crop and supports retry',async({page})=>{
  test.skip(real,'Use the isolated test server');
  const box={x:0,y:0,w:40,h:40};
  await page.route('**/api/locate',r=>r.fulfill({json:{mode:'test',regions:[box,{...box,y:60}]}}));
  let count=0;
  await page.route('**/api/read',r=>{
    count++;
    if(count===2)return r.fulfill({status:503,json:{error:'Fixture model unavailable'}});
    return r.fulfill({json:{status:count===1?'candidate identified':'catalog match unavailable',
      candidate:count===1?'Example':null,fields:{},raw_text:'fixture'}});
  });
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#analyze').click();
  await expect(page.locator('#message')).toContainText('Partial result');
  await expect(page.locator('.card')).toHaveCount(2);
  await expect(page.locator('.card').first()).toContainText('Example');
  await expect(page.locator('#unmatched')).toBeHidden();
  await page.locator('#toggleRegions').click();
  await expect(page.locator('.card').last()).toContainText('unreadable');
  await page.locator('#analyze').click();
  await expect(page.locator('#message')).toContainText('Review each');
  await expect(page.locator('.card').last()).toContainText('catalog match unavailable');
  await page.locator('.card').last().click();
  await expect(page.locator('dialog')).toContainText('Current price unavailable');
  await page.getByRole('button',{name:'Exclude region'}).click();
  await expect(page.locator('.card')).toHaveCount(1);
  await page.locator('#undo').click();
  await expect(page.locator('.card')).toHaveCount(2);
});

test('mocked instruction line stays visible and can be separated',async({page})=>{
  test.skip(real,'Controlled layout and OCR only');
  const regions=[{x:4,y:5,w:110,h:22},{x:46,y:28,w:60,h:18}];
  await page.route('**/api/locate',route=>route.fulfill({json:{mode:'line proposals',regions}}));
  let call=0;
  await page.route('**/api/read',route=>route.fulfill({json:{
    status:'catalog match unavailable',...(call++===0?
      {raw_text:'Tablet Example',fields:{form:['Tablet']}}:{raw_text:'uncertain',fields:{}})
  }}));
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#analyze').click();
  await expect(page.locator('#message')).toContainText('Review each');
  await expect(page.locator('.card')).toHaveCount(1);
  await expect(page.locator('#unmatched')).toBeVisible();
  await expect(page.locator('.card .snippet')).toHaveCount(2);
  await page.locator('.card').click();
  await page.getByRole('button',{name:'Review as separate medicine'}).click();
  await expect(page.locator('.card')).toHaveCount(2);
});

test('mock OCR, real local correction and explicit product choice',async({page})=>{
  test.skip(real,'Controlled OCR only');
  await page.route('**/api/read',r=>r.fulfill({json:{
    raw_text:'Dalo Bio',fields:{},status:'catalog match unavailable'
  }}));
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#analyze').click();
  await expect(page.locator('#message')).toContainText('Review each');
  await expect(page.locator('#unmatched')).toBeVisible();
  const card=page.locator('.card').first();
  await card.click();
  const correct=async text=>{
    await page.locator(".optional-tools summary").click();
    await page.locator('input[list=options]').fill(text);
    await page.getByRole('button',{name:'Confirm my correction'}).click();
  };
  await correct('Dolo 650 tablet');
  const option=page.locator('#facts').getByRole('button',{name:/Dolo 650 mg tablet/});
  await expect(option).toBeVisible();
  await expect(card).not.toContainText('manufacturer lists');
  await option.click();
  await expect(page.locator('#facts')).toContainText('manufacturer lists');
  await expect(page.locator('#facts')).toContainText('severe allergic reactions');
  await page.locator('#back').click();
  await expect(card).toContainText('Your choice');
  await expect(card).toContainText('Dalo Bio');
  await expect(card).toContainText('manufacturer lists');
  await card.click();
  await correct('Unknown 650');
  await expect(page.locator('#detail')).toContainText('No compatible product');
  await expect(card).not.toContainText('manufacturer lists');
  await expect(card).not.toContainText('Your choice');
});

test('mocked name and context remain distinct from manual timing review',async({page})=>{
  test.skip(real,'Controlled OCR only');
  const box={x:0,y:0,w:100,h:24,word:{x:1,y:1,w:60,h:20},
             context:[{x:65,y:1,w:30,h:20,kind:'inline'}]};
  await page.route('**/api/locate',r=>r.fulfill({json:{regions:[box],mode:'list words'}}));
  await page.route('**/api/read',r=>r.fulfill({json:{
    raw_text:'Amodipine',suggestion:'Amlodipine',proposed_text:'Amlodipine',status:'needs review',fields:{},
    spelling_edits:[{operation:'insert',position:3,after:'l'}],
    suggestion_info:{uses:'Fixture summary',name_source:'https://example.org/demo'}
  }}));
  await page.route('**/api/context',r=>r.fulfill({json:{
    lines:[{raw_text:'5 mg',fields:{strength:['5 mg']}}]
  }}));
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#analyze').click();
  const card=page.locator('#cards .card');
  await expect(card).toHaveCount(1);
  await expect(card).toContainText('Possible spelling · Amlodipine');
  await expect(card).toContainText('Strength · 5 mg');
  await card.click();
  await expect(page.locator('#detail')).toContainText('insert l');
  await expect(page.locator('#detail a[href="https://example.org/demo"]')).toBeVisible();
  await page.locator('.optional-tools summary').click();
  await page.getByLabel(/Written instructions/).fill('1-0-0');
  await page.getByRole('button',{name:'Update instructions'}).click();
  await expect(page.locator('#detail')).toContainText('morning 1');
  await expect(page.locator('#detail')).toContainText('Amodipine');
  await expect(page.locator('#detail')).toContainText('spelling unconfirmed');
});

test('real single crop and confirmed variant on desktop and mobile',async({page})=>{
  test.skip(!real||!process.env.REAL_CROP,'Requires a local independently labeled REAL_CROP manifest');
  const label=JSON.parse(fs.readFileSync(process.env.REAL_CROP));
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(label.image);
  await expect(page.locator('#manual')).toBeVisible();
  const start=Date.now();
  const result=page.waitForResponse(r=>r.url().endsWith('/api/reading-status')&&r.status()===200,{timeout:620000});
  await page.locator('#manual').click();
  await page.locator('#read').click();
  const row=await (await result).json();
  await expect(page.locator('#message')).toContainText('new reading');
  const card=page.locator('.card').first();
  await expect(card).toContainText(row.raw_text);
  console.log('First result (ms)',Date.now()-start);
  expect(row.versions.models.primary.sha256).toBe(label.sha256);
  expect(row.raw_text.toLowerCase()).toBe(label.raw_text.toLowerCase());
  expect(row).toMatchObject({candidate:label.candidate,status:label.status,fields:label.fields});
  const id=row.options.find(o=>o.id===label.product_id);
  expect(id).toBeDefined();
  await card.click();
  const product=page.waitForResponse(r=>r.url().endsWith('/api/product'));
  await page.getByRole('button',{exact:true,name:[id.brand,id.strength,id.form,id.release,id.manufacturer].filter(Boolean).join(' ')}).click();
  expect((await (await product).json()).product.identity.id).toBe(label.product_id);
  await expect(page.locator('#facts')).toContainText(label.use_fragment);
  await expect(page.locator('#facts')).toContainText(label.effect_fragment);
  await page.locator('#back').click();
  await expect(card).toBeFocused();
  await page.setViewportSize({width:360,height:760});
  await page.locator('#viewResults').click();
  await card.click();
  await expect(page.locator('#detail')).toContainText(label.effect_fragment);
  expect(await page.evaluate(()=>document.body.scrollWidth<=innerWidth)).toBeTruthy();
});

test('automated contrast reading shows reference without requesting the name',async({page})=>{
  test.skip(real,'Mocked OCR only');
  await page.route('**/api/read',route=>{
    const {alternatives}=route.request().postDataJSON();
    const versions={catalog:'fixture',models:{primary:{folder:'fixture',sha256:'same',state:'loaded'}}};
    return route.fulfill({json:{versions,fields:{},raw_text:'Ace',reason:'short name ambiguous',
      status:'needs review',candidates:alternatives?[{name:'Azee',evidence:'Azee',method:'beam'}]:[]}});
  });
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#manual').click();
  await page.locator('#read').click();
  await expect(page.locator('#message')).toContainText('new reading');
  await page.locator('.card').click();
  await expect(page.locator('input[list=options]')).toBeHidden();
  await expect(page.locator('#facts')).toContainText('This may read Azee');
  await expect(page.locator('#facts')).toContainText('Contrast copy · Ace');
  await page.getByRole('button',{name:'View reference · Azee'}).click();
  await expect(page.locator('#title')).toContainText('Review Azee');
  await expect(page.locator('input[list=options]')).toHaveValue('');
  await expect(page.locator('.card')).toContainText('Original · Ace');
  await expect(page.locator('.card')).not.toContainText('Your choice');
});

test('controlled vision list stays beside the prescription, crop replaces the report',async({page})=>{
  test.skip(real,'Controlled vision responses');
  await page.setViewportSize({width:1280,height:760});
  await page.route('**/api/state',r=>r.fulfill({json:{vision:true,medicines:[],catalog_lookup_version:1}}));
  const calls=[],lookups=[];
  await page.route('**/api/medicine-details',r=>{
    const {text}=r.request().postDataJSON();
    lookups.push(text);
    return r.fulfill({json:text.startsWith('Test 1 ')?
      {status:'candidate',candidate:'Fixture candidate',ingredient:'Fixture ingredient',
        information:{uses:'Fixture sourced use',information_source:'https://example.org/'}}:
      {status:'no_match'}});
  });
  await page.route('**/api/scan-page',r=>{
    calls.push(r.request().postDataJSON().image);
    const medicines=Array.from({length:calls.length===1?16:1},(_,i)=>({
      name:'Test '+(i+1),candidate:'Example',form:'ointment',information:calls.length===1&&i<2?null:{uses:'Fixture description'}
    }));
    return r.fulfill({json:{medicines}});
  });
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  await expect(page.locator('#drop button:visible')).toHaveCount(2);
  await page.locator('#files').setInputFiles(upload);
  await expect(page.locator('.actions button:visible')).toHaveCount(2);
  await page.locator('#analyze').click();
  await expect(page.locator('.medicine')).toHaveCount(16);
  await expect(page.locator('.medicine').nth(0)).toContainText('Fixture sourced use');
  await expect(page.locator('.medicine').nth(1)).toContainText('No sourced uses available');
  await expect(page.locator('.medicine').nth(4)).toContainText('Fixture description');
  await page.locator('.medicine').nth(0).click();
  await expect(page.locator('#facts')).toContainText('Fixture sourced use');
  expect(lookups.filter(text=>text.startsWith('Test 1 '))).toHaveLength(1);
  await page.locator('#back').click();
  const before=await page.locator('#paper').boundingBox();
  expect(await page.locator('#resultsScroll').evaluate(e=>{e.scrollTop=400;return e.scrollTop})).toBeGreaterThan(0);
  expect(await page.locator('#paper').boundingBox()).toEqual(before);
  await page.locator('.medicine').nth(4).click();
  await expect(page.locator('#title')).toHaveText('Test 5');
  await expect(page.locator('#facts')).toContainText('Fixture description');
  await expect(page.locator('#facts input')).toHaveCount(0);
  await page.locator('#back').click();
  await page.locator('#manual').click();
  await page.locator('#precise summary').click();
  await page.getByLabel('Width',{exact:true}).fill('60');
  await page.locator('#read').click();
  await expect(page.locator('.medicine')).toHaveCount(1);
  expect(calls[0]).not.toBe(calls[1]);
  await expect(page.locator('#save')).toBeVisible();
  await page.locator('#replace').click();
  await expect(page.locator('#drop')).toBeVisible();
});
