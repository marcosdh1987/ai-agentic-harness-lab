/** Private renderer of trusted baked racing artwork; never runs model code. */
import http from 'node:http';
import {createHash} from 'node:crypto';
import {readFile,readdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {performance} from 'node:perf_hooks';
const MAX_BODY=8192,MAX_PNG=1024*1024;
export const RENDERER_VERSION='tidal-ring-capture.v1';
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const exact=(value,keys)=>value!==null&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===keys.sort().join(',');
function valid(payload){
 return exact(payload,['observation_id','tick','pose'])&&typeof payload.observation_id==='string'&&/^[a-f0-9]{64}$/.test(payload.observation_id)&&
  Number.isSafeInteger(payload.tick)&&payload.tick>=0&&payload.tick<=100000&&exact(payload.pose,['x','z','heading'])&&
  Object.values(payload.pose).every(value=>typeof value==='number'&&Number.isFinite(value)&&Math.abs(value)<=1000000);
}
function send(response,status,value){if(!response.destroyed){response.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});response.end(JSON.stringify(value));}}
function body(request){return new Promise((resolve,reject)=>{
 let size=0,overflow=false;const chunks=[];
 request.on('data',chunk=>{size+=chunk.length;if(size>MAX_BODY){overflow=true;chunks.length=0;}else if(!overflow)chunks.push(chunk);});
 request.on('end',()=>overflow?reject(Object.assign(Error('body limit'),{status:413})):resolve(Buffer.concat(chunks)));
 request.on('error',reject);
});}
export function createFrameServer({capture,closeCapture=async()=>{},ready=()=>true,rendererHash,browserVersion,graphicsBackend='unavailable',assets=new Map(),timeoutMs=15000,shutdownTimeoutMs=2000,onFatal=()=>{}}){
 let busy=false,failed=false,fatal=false,closing;
 const release=()=>closing??=(async()=>{
  let timer;
  try{await Promise.race([Promise.resolve().then(closeCapture),new Promise(resolve=>{timer=setTimeout(resolve,shutdownTimeoutMs);})]);}
  finally{clearTimeout(timer);}
 })();
 // Mark failed before closing Chromium: close itself emits disconnected.
 const fail=()=>{
  if(failed)return;
  failed=true;fatal=true;
  const terminate=()=>{setImmediate(()=>onFatal(1));};
  void release().then(terminate,terminate);
 };
 const server=http.createServer(async(request,response)=>{
  // Only the immutable asset inventory is exposed, never filesystem-derived paths.
  let pathname;try{pathname=new URL(request.url,'http://capture.invalid').pathname;}catch{return send(response,400,{detail:'Invalid request path'});}
  if(request.method==='GET'&&pathname==='/health')return send(response,!failed&&ready()?200:503,{status:!failed&&ready()?'ok':'unavailable',renderer_version:RENDERER_VERSION,renderer_sha256:rendererHash,browser_version:typeof browserVersion==='function'?browserVersion():browserVersion,graphics_backend:typeof graphicsBackend==='function'?graphicsBackend():graphicsBackend,width:640,height:360,camera:'follow',hud:false});
  if(request.method==='GET'&&assets.has(pathname)){
   const asset=assets.get(pathname);response.writeHead(200,{'Content-Type':asset.type,'Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'none'; font-src 'none'; frame-ancestors 'none'",'X-Content-Type-Options':'nosniff'});return response.end(asset.bytes);
  }
  if(pathname!=='/v1/frame'||request.method!=='POST')return send(response,404,{detail:'Not found'});
  if(busy||failed||!ready())return send(response,503,{detail:'Renderer unavailable or busy'});
  if(request.headers['content-type']?.split(';')[0].trim()!=='application/json')return send(response,415,{detail:'Supply application/json'});
  if(Number(request.headers['content-length'])>MAX_BODY){request.resume();return send(response,413,{detail:'Request too large'});}
  busy=true;let timer;
  try{
   let payload;try{payload=JSON.parse(await body(request));}catch(error){return send(response,error.status===413?413:422,{detail:'Invalid frame request'});}
   if(!valid(payload))return send(response,422,{detail:'Invalid frame request'});
   const started=performance.now();
   const output=await Promise.race([Promise.resolve().then(()=>capture(payload)),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('capture timeout')),timeoutMs);})]);
   if(failed||!ready())throw Error('Renderer failed during capture');
   const png=output?.png;
   if(!Buffer.isBuffer(png)||png.length<24||png.length>MAX_PNG||png.subarray(0,8).toString('hex')!=='89504e470d0a1a0a'||png.readUInt32BE(16)!==640||png.readUInt32BE(20)!==360)throw Error('Invalid captured PNG');
   return send(response,200,{observation_id:payload.observation_id,tick:payload.tick,image_base64:png.toString('base64'),frame_sha256:hash(png),renderer_version:RENDERER_VERSION,renderer_sha256:rendererHash,browser_version:typeof browserVersion==='function'?browserVersion():browserVersion,graphics_backend:output.graphicsBackend??'unavailable',width:640,height:360,camera:'follow',hud:false,capture_seconds:(performance.now()-started)/1000});
  }catch{
   send(response,503,{detail:'Frame capture unavailable'});fail();
  }finally{clearTimeout(timer);busy=false;}
 });
 server.requestTimeout=5000;server.headersTimeout=5000;server.maxRequestsPerSocket=100;
 return {server,fail,async close(){failed=true;server.closeAllConnections();await new Promise(resolve=>server.close(resolve));await release();return fatal?1:0;}};
}
async function bakedAssets(directory){
 const assets=new Map(),digest=createHash('sha256');
 async function visit(relative=''){
  for(const entry of (await readdir(path.join(directory,relative),{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){
   const name=path.posix.join(relative,entry.name);
   if(entry.isDirectory())await visit(name);
   else if(entry.isFile()){
    const bytes=await readFile(path.join(directory,name));digest.update(name).update('\0').update(bytes);
    const type=name.endsWith('.html')?'text/html; charset=utf-8':name.endsWith('.js')?'text/javascript; charset=utf-8':name.endsWith('.css')?'text/css; charset=utf-8':'application/octet-stream';
    assets.set(`/game/${name}`,{bytes,type});
   }
  }
 }
 await visit();digest.update(await readFile(fileURLToPath(import.meta.url)));
 return {assets,rendererHash:digest.digest('hex')};
}
export async function start(){
 const {chromium}=await import('playwright-core');
 const {assets,rendererHash}=await bakedAssets(fileURLToPath(new URL('./public/',import.meta.url)));
 let browser,context,page,browserCapture=false,graphicsBackend='unavailable';
 const instance=createFrameServer({assets,rendererHash,onFatal:code=>process.exit(code),ready:()=>browserCapture,browserVersion:()=>browser?.version()??'unavailable',graphicsBackend:()=>graphicsBackend,
  capture:async payload=>{
   await page.evaluate(pose=>window.racingCapture.render(pose),payload.pose);
   const png=await page.screenshot({type:'png',animations:'disabled',timeout:10000});
   return {png,graphicsBackend:await page.evaluate(()=>window.racingCapture.graphicsBackend)};
  },closeCapture:async()=>{browserCapture=false;await context?.close().catch(()=>{});await browser?.close().catch(()=>{});}});
 const port=Number(process.env.PORT??8080);
 await new Promise(resolve=>instance.server.listen(port,'0.0.0.0',resolve));
 try{
  browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,timeout:20000,chromiumSandbox:false,args:['--no-sandbox','--no-zygote','--renderer-process-limit=1','--disable-extensions','--disable-crash-reporter','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  browser.on('disconnected',()=>{browserCapture=false;instance.fail();});
  context=await browser.newContext({viewport:{width:640,height:360},deviceScaleFactor:1,serviceWorkers:'block'});
  const origin=`http://127.0.0.1:${instance.server.address().port}`;
  await context.route('**/*',route=>{const url=new URL(route.request().url());return url.origin===origin&&assets.has(url.pathname)&&route.request().method()==='GET'?route.continue():route.abort();});
  page=await context.newPage();page.setDefaultTimeout(10000);
  await page.goto(`${origin}/game/capture.html`,{waitUntil:'load',timeout:20000});
  await page.waitForFunction(()=>window.racingCapture?.ready===true);
  graphicsBackend=await page.evaluate(()=>window.racingCapture.graphicsBackend);
  browserCapture=true;
  const stop=()=>{void instance.close().then(code=>process.exit(code),()=>process.exit(1));};
  process.once('SIGTERM',stop);process.once('SIGINT',stop);
  return instance;
 }catch(error){await instance.close();throw error;}
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))start().catch(()=>{process.stderr.write('Capture runtime failed to initialize.\n');process.exitCode=1;});
