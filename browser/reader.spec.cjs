const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const {execFileSync}=require('node:child_process');
const real=!!process.env.REAL_MODEL;
const sample=JSON.parse(fs.readFileSync('web/handwriting.json'))[0];
const upload={name:'sample.jpg',mimeType:'image/jpeg',buffer:Buffer.from(sample.data,'base64')};

test('real local OCR through application',async({page})=>{
  test.skip(!real,'Set REAL_MODEL to installed local weights');
  expect(fs.existsSync(process.env.REAL_MODEL+'/model.safetensors')).toBeTruthy();
  await page.goto('/');
  await page.locator('#files').setInputFiles(upload);
  await page.locator('#analyze').click();
  await expect(page.locator('#cancel')).toBeHidden({timeout:620000});
  await expect(page.locator('.card').first()).toBeVisible();
  await page.locator('.card').first().click();
  await expect(page.locator('.evidence p').first()).not.toHaveText('Unreadable');
});

test.describe('deterministic browser checks',()=>{
  test.skip(real,'Run without REAL_MODEL');
  test('real page parsing, mock OCR responses only',async({page},testInfo)=>{
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/api/read',r=>r.fulfill({json:{status:'candidate identified',candidate:'Example',raw_text:'Example',fields:{form:['tablet']},
      product:{identity:{brand:'Example',composition:{Ingredient:'15 mg'}},clinical:{uses:'Fixture summary'},sources:{identity:{publisher:'Fixture',url:'https://example.org',retrieved:'2026-01-01',revision:'test'}},prices:[{category:'MRP',amount:12,quantity:10,unit:'tablets',source:{url:'https://example.org',publisher:'Fixture'},retrieved:'2026-01-01'}]}}}));
    await page.goto('/');
    await page.locator('#files').setInputFiles([upload,upload]);
    await expect(page.locator('#page')).toHaveText('Page 1 of 2');
    await page.locator('#rotate').click();for(let n=0;n<3;n++)await page.locator('#rotate').click();
    await page.locator('#analyze').click();
    await expect(page.locator('#message')).toContainText('Review each');
    const card=page.locator('.card').first();
    await expect(card).toContainText('Fixture summary');
    await card.click();await expect(page.locator('dialog')).toBeVisible();
    await expect(page.locator('dialog')).toContainText('MRP · ₹12 / 10 tablets');
    await expect(page.locator('#facts a').first()).toHaveAttribute('href','https://example.org');
    await page.locator('#back').click();await expect(card).toBeFocused();
    await card.click();await page.getByText('Recrop and retry').click();
    await page.locator('#read').click();await expect(page.locator('#message')).toContainText('new reading');
    await page.screenshot({path:testInfo.outputPath('fixture-desktop.png')});
    await page.setViewportSize({width:375,height:812});
    expect(await page.evaluate(()=>document.body.scrollWidth<=innerWidth)).toBeTruthy();
    await page.screenshot({path:testInfo.outputPath('fixture-mobile.png'),fullPage:true});
    await page.locator('#camera').setInputFiles(upload);
    await expect(page.locator('.card')).toHaveCount(0);
    await page.locator('#files').setInputFiles({...upload,buffer:Buffer.from('bad')});
    await expect(page.locator('#message')).toContainText('readable');
    expect(errors).toEqual([]);
  });
  test('two scanned PDF pages, paste and drop',async({page})=>{
    await page.goto('/');
    const buffer=execFileSync('.venv/bin/python',['-c','from PIL import Image;import sys;i=Image.new("RGB",(100,160),"white");i.save(sys.stdout.buffer,"PDF",save_all=True,append_images=[i])']);
    await page.locator('#files').setInputFiles({name:'blank.pdf',mimeType:'application/pdf',buffer});
    await page.locator('#next').click();await expect(page.locator('#page')).toHaveText('Page 2 of 2');
    await page.locator('#analyze').click();await expect(page.locator('#message')).toContainText('No lines');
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
