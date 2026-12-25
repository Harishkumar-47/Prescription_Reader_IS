const {randomUUID}=require('node:crypto');

async function signInFixture(page){
  const response=await page.request.post('/api/account/register',{
    data:{name:'Test Person '+randomUUID(),password:randomUUID()}
  });
  if(!response.ok())throw Error('Could not create a browser test account.');
}
module.exports={signInFixture};
