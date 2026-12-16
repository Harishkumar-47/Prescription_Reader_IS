const {defineConfig,devices}=require('@playwright/test');
const real=process.env.REAL_MODEL;
module.exports=defineConfig({
  testDir:'browser',workers:1,timeout:real?660000:45000,
  expect:{timeout:real?290000:12000},
  use:{baseURL:'http://127.0.0.1:8021',trace:real?'off':'retain-on-failure',screenshot:real?'off':'only-on-failure'},
  projects:[{name:'chromium',use:devices['Desktop Chrome']},...real?[]:[{name:'firefox',use:devices['Desktop Firefox']}]],
  webServer:{command:'.venv/bin/python app.py --port 8021'+(real?' --model-dir "' + real + '"':''),url:'http://127.0.0.1:8021',reuseExistingServer:false,timeout:60000}
});
