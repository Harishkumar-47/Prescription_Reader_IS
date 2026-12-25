const {test,expect}=require('@playwright/test');
const {randomUUID}=require('node:crypto');

test('sign-in precedes the scanner and account navigation',async({page})=>{
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Sign in'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Upload prescription'})).toBeHidden();
  await expect(page.getByRole('link',{name:'History'})).toBeHidden();
  await expect(page.getByRole('link',{name:'Profile'})).toBeHidden();
  await page.goto('/history');
  await expect(page.getByRole('heading',{name:'Sign in'})).toBeVisible();
  const name='Test Person '+randomUUID();
  await page.getByRole('button',{name:'Create account'}).click();
  await expect(page.locator('#auth input')).toHaveCount(2);
  await page.getByLabel('Name',{exact:true}).fill(name);
  await page.getByLabel('Password',{exact:true}).fill('x');
  await page.getByRole('button',{name:'Create account'}).click();
  await expect(page.getByRole('heading',{name:'Scan a prescription'})).toBeVisible();
  await expect(page.getByRole('link',{name:'History'})).toBeVisible();
  await page.getByRole('link',{name:'Profile'}).click();
  await page.getByRole('button',{name:'Sign out'}).click();
  await expect(page.getByRole('heading',{name:'Sign in'})).toBeVisible();
  await expect(page.getByRole('link',{name:'Profile'})).toBeHidden();
  await page.getByLabel('Name',{exact:true}).fill(name);
  await page.getByLabel('Password',{exact:true}).fill('x');
  await page.getByRole('button',{name:'Sign in'}).click();
  await expect(page.getByRole('heading',{name:'Scan a prescription'})).toBeVisible();
});
