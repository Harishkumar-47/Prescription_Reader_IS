// Local-only diagnostic. Labels stay in the test runner and never enter the app.
const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const {signInFixture}=require('./session.cjs');
const path=require('node:path');

test('eight practice crops through real UI',async({page},testInfo)=>{
  const folder=process.env.PRACTICE_DIR;
  test.skip(!folder||!process.env.REAL_MODEL,'Requires local checkpoint and authorized practice crops');
  test.setTimeout(8*910000);
  const expected=process.env.EXPECTED_MODEL_SHA;
  expect(expected).toMatch(/^[a-f0-9]{64}$/);
  const labels=fs.readFileSync(path.join(folder,'answers.txt'),'utf8').split(/\r?\n/)
    .map(line=>/^(0[1-8]\.(?:jpg|png))\s+(.+)$/.exec(line)).filter(Boolean);
  expect(new Set(labels.map(m=>m[1].slice(0,2))).size).toBe(8);
  expect(labels.length).toBe(8);
  await signInFixture(page);
  await page.goto('/');
  await expect(page.locator('#home')).toBeVisible();
  const records=[];
  for(const [,file,label] of labels){
    await page.locator('#files').setInputFiles(path.join(folder,file));
    await expect(page.locator('#message')).toContainText('orientation');
    const start=Date.now();
    const received=page.waitForResponse(r=>r.url().endsWith('/api/reading-status')&&r.status()===200,{timeout:900000});
    await page.locator('#manual').click();
    await page.locator('#read').click();
    const item=await (await received).json();
    await expect(page.locator('#message')).toContainText('new reading');
    await expect(page.locator('.card')).toHaveCount(1);
    if(item.raw_text)await expect(page.locator('.card')).toContainText(item.raw_text);
    expect(item.versions.models.primary).toMatchObject({sha256:expected,state:'loaded'});
    records.push({file,reference:label,prediction:item.raw_text,candidate:item.candidate,
      status:item.status,options:item.options.map(o=>o.id),ms:Date.now()-start});
    console.log(JSON.stringify(records.at(-1)));
  }
  fs.writeFileSync(testInfo.outputPath('practice.json'),JSON.stringify(records,null,2));
  for(const row of records)expect.soft(row.prediction.toLowerCase(),row.file).toBe(row.reference.toLowerCase());
});
