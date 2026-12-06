/** Private, pose-only capture entry. No simulation, telemetry, HUD or animation. */
import {createRacingScene} from './racingScene';
type CapturePose={x:number;z:number;heading:number};
declare global {
 interface Window {
  racingCapture:{ready:true;graphicsBackend:string;render(pose:CapturePose):void};
 }
}
const canvas=document.getElementById('capture');
if(!(canvas instanceof HTMLCanvasElement))throw Error('Capture canvas is unavailable');
const scene=createRacingScene(canvas,{deterministicCapture:true});
window.racingCapture={ready:true,graphicsBackend:scene.graphicsBackend,render(pose){
 if(!pose||Object.values(pose).some(value=>!Number.isFinite(value)))throw Error('Invalid capture pose');
 scene.render(pose,false,undefined,{mode:'follow',target:0});
}};
window.addEventListener('pagehide',()=>scene.dispose(),{once:true});
