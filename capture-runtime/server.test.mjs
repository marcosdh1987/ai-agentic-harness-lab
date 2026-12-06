import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createFrameServer} from './server.mjs';
const request={observation_id:'a'.repeat(64),tick:30,pose:{x:1,z:2,heading:0.5}};
const png=Buffer.alloc(32);Buffer.from('89504e470d0a1a0a','hex').copy(png);png.writeUInt32BE(640,16);png.writeUInt32BE(360,20);
async function service(t,options={}){
 const instance=createFrameServer({capture:async()=>({png,graphicsBackend:'test-renderer'}),rendererHash:'b'.repeat(64),browserVersion:'test-browser',...options});
 await new Promise(resolve=>instance.server.listen(0,'127.0.0.1',resolve));
 t.after(()=>instance.close());
 return {...instance,url:`http://127.0.0.1:${instance.server.address().port}`};
}
const post=(url,body)=>fetch(`${url}/v1/frame`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
test('returns bound PNG and provenance without changing the observation',async t=>{
 let received;const s=await service(t,{capture:async payload=>{received=payload;return {png,graphicsBackend:'software'};}});
 assert.equal((await fetch(`${s.url}/health`)).status,200);
 const response=await post(s.url,request);assert.equal(response.status,200);
 const result=await response.json();assert.deepEqual(received,request);
 assert.equal(result.observation_id,request.observation_id);assert.equal(result.tick,30);
 assert.equal(result.width,640);assert.equal(result.height,360);assert.equal(result.camera,'follow');assert.equal(result.hud,false);
 assert.equal(result.image_base64,png.toString('base64'));assert.equal(result.frame_sha256,createHash('sha256').update(png).digest('hex'));
 assert.equal(result.renderer_sha256,'b'.repeat(64));assert.equal(result.browser_version,'test-browser');assert.equal(result.graphics_backend,'software');
});
test('rejects unknown fields, nonnumeric poses, malformed IDs and unbounded requests before capture',async t=>{
 let calls=0;const s=await service(t,{capture:async()=>{calls++;return {png};}});
 for(const payload of [{...request,url:'https://example.com'},{...request,pose:{...request.pose,x:true}},{...request,pose:{...request.pose,x:null}},{...request,observation_id:'../a'},{...request,tick:-1},{...request,pose:{...request.pose,hud:true}}])assert.equal((await post(s.url,payload)).status,422);
 assert.equal((await post(s.url,{padding:'x'.repeat(8192)})).status,413);
 assert.equal((await fetch(`${s.url}/v1/frame`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{'})).status,422);
 assert.equal((await fetch(`${s.url}/secrets`)).status,404);assert.equal(calls,0);
});
test('one in-flight frame refuses concurrent work',async t=>{
 let release,started;const pending=new Promise(resolve=>{release=resolve;}),begin=new Promise(resolve=>{started=resolve;});
 const s=await service(t,{capture:async()=>{started();await pending;return {png};}});
 const first=post(s.url,request);await begin;
 assert.equal((await post(s.url,request)).status,503);release();assert.equal((await first).status,200);
});
test('failed, oversized or timed-out capture closes resources once and becomes unavailable',async t=>{
 for(const capture of [async()=>{throw Error('private failure');},async()=>({png:Buffer.alloc(1024*1024+1)}),async()=>new Promise(()=>{})]){
  let closed=0;const s=await service(t,{capture,closeCapture:async()=>{closed++;},timeoutMs:20});
  const response=await post(s.url,request);assert.equal(response.status,503);assert.equal((await response.text()).includes('private failure'),false);
  assert.equal((await fetch(`${s.url}/health`)).status,503);await s.close();assert.equal(closed,1);
 }
});

test('exposes only inventoried baked assets and freezes renderer identity in health',async t=>{
 const s=await service(t,{assets:new Map([['/game/capture.html',{bytes:Buffer.from('<canvas/>'),type:'text/html'}]])});
 const health=await (await fetch(`${s.url}/health`)).json();
 assert.equal(health.renderer_sha256,'b'.repeat(64));assert.equal(health.browser_version,'test-browser');
 assert.equal(health.width,640);assert.equal(health.camera,'follow');assert.equal(health.hud,false);
 const asset=await fetch(`${s.url}/game/capture.html`);assert.equal(asset.status,200);assert.match(asset.headers.get('Content-Security-Policy'),/connect-src 'none'/);
 assert.equal((await fetch(`${s.url}/game/../server.mjs`)).status,404);
 assert.equal((await fetch(`${s.url}/game/secrets`)).status,404);
});


test('fatal capture returns 503 and terminates once after releasing resources',async t=>{
 let calls=0,closed=0;const exits=[];
 const s=await service(t,{capture:async()=>{calls++;throw Error('fatal');},
  closeCapture:async()=>{closed++;s.fail();},onFatal:code=>exits.push(code)});
 assert.equal((await post(s.url,request)).status,503);
 await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(exits,[1]);assert.equal(closed,1);
 assert.equal((await post(s.url,request)).status,503);assert.equal(calls,1);
 assert.equal(await s.close(),1);assert.equal(closed,1);assert.deepEqual(exits,[1]);
});

test('disconnect terminates after a bounded release even when browser close hangs',async t=>{
 let closed=0;const exits=[];
 const s=await service(t,{shutdownTimeoutMs:20,closeCapture:async()=>{closed++;await new Promise(()=>{});},onFatal:code=>exits.push(code)});
 s.fail();s.fail();
 assert.equal((await fetch(`${s.url}/health`)).status,503);
 await new Promise(resolve=>setTimeout(resolve,50));
 assert.deepEqual(exits,[1]);assert.equal(closed,1);
 assert.equal(await s.close(),1);assert.equal(closed,1);assert.deepEqual(exits,[1]);
});

test('normal shutdown does not turn browser disconnect into fatal termination',async t=>{
 const exits=[];let closed=0;
 const s=await service(t,{closeCapture:async()=>{closed++;s.fail();},onFatal:code=>exits.push(code)});
 assert.equal(await s.close(),0);assert.equal(closed,1);assert.deepEqual(exits,[]);
});

test('fatal disconnect rejects an in-flight capture that later resolves',async t=>{
 let release,started;const pending=new Promise(resolve=>{release=resolve;}),begin=new Promise(resolve=>{started=resolve;});
 const s=await service(t,{capture:async()=>{started();await pending;return {png};},onFatal:()=>{}});
 const response=post(s.url,request);await begin;s.fail();release();
 assert.equal((await response).status,503);
 assert.equal((await fetch(`${s.url}/health`)).status,503);
});
