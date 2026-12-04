export function formatMeasurement(value,digits=2,unit='') {
 return typeof value==='number'&&Number.isFinite(value)?`${value.toFixed(digits)}${unit?` ${unit}`:''}`:'Unavailable';
}
export function decisionPage(rows,outcome='all',requestedPage=0) {
 const filtered=outcome==='all'?rows:rows.filter(row=>row.outcome===outcome);
 const pages=Math.max(1,Math.ceil(filtered.length/50));
 const page=Math.max(0,Math.min(pages-1,Math.floor(requestedPage)||0));
 return {rows:filtered.slice(page*50,page*50+50),total:filtered.length,page,pages};
}
export function plotSegments(rows,key) {
 const segments=[];let current=[];
 for(const row of rows){const value=row[key];if(typeof value==='number'&&Number.isFinite(value)){if(current.length&&row.index!==current.at(-1)[0]+1){segments.push(current);current=[];}current.push([row.index,value]);}else if(current.length){segments.push(current);current=[];}}
 if(current.length)segments.push(current);
 return segments;
}
export function inferenceBreakdown(rows) {
 const summarize=source=>{
  const values=rows.filter(row=>row.inference_source===source&&typeof row.inference_seconds==='number'&&Number.isFinite(row.inference_seconds)).map(row=>row.inference_seconds).sort((a,b)=>a-b);
  const n=values.length;
  return {sample_count:n,proxy_sample_count:source==='decision_duration_proxy'?n:0,total_seconds:n?values.reduce((a,b)=>a+b,0):null,p50_seconds:n?(values[Math.floor((n-1)/2)]+values[Math.floor(n/2)])/2:null,p95_seconds:n?values[Math.ceil(n*.95)-1]:null};
 };
 return {measured:summarize('recorded_provider_phase'),proxy:summarize('decision_duration_proxy')};
}
