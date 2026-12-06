import test from 'node:test';
import assert from 'node:assert/strict';
import {formatMeasurement,decisionPage,plotSegments,inferenceBreakdown} from './racingAnalysis.mjs';
test('missing, nonnumeric and nonfinite values stay unavailable while measured zero survives',()=>{
 for(const value of [null,undefined,NaN,Infinity,'0']) assert.equal(formatMeasurement(value),'Unavailable');
 assert.equal(formatMeasurement(0,2,'s'),'0.00 s');
});
test('decision filters retain original indices and bound page size to fifty',()=>{
 const rows=Array.from({length:123},(_,index)=>({index,outcome:index%2?'applied':'invalid_action',decision_kind:'model'}));
 const page=decisionPage(rows,'invalid_action',1);
 assert.equal(page.total,62);assert.equal(page.rows.length,12);assert.equal(page.rows[0].index,100);
 assert.equal(decisionPage(rows,'all',0).rows.length,50);
 assert.equal(decisionPage(rows,'missing',5).page,0);
});
test('chart segments preserve missing-data gaps and explicit zero samples',()=>{
 const rows=[{index:0,v:0},{index:1,v:2},{index:2,v:null},{index:3,v:4},{index:4,v:Infinity}];
 assert.deepEqual(plotSegments(rows,'v'),[[[0,0],[1,2]],[[3,4]]]);
});
test('filtered decisions never draw a line across skipped indices',()=>{
 assert.deepEqual(plotSegments([{index:0,v:1},{index:2,v:3},{index:3,v:4}],'v'),[[[0,1]],[[2,3],[3,4]]]);
});

test('measured inference and legacy proxies have independent percentile samples',()=>{
 const result=inferenceBreakdown([{inference_source:'recorded_provider_phase',inference_seconds:1},{inference_source:'recorded_provider_phase',inference_seconds:3},{inference_source:'decision_duration_proxy',inference_seconds:100},{inference_source:'recorded_provider_phase',inference_seconds:null}]);
 assert.equal(result.measured.sample_count,2);assert.equal(result.measured.p50_seconds,2);assert.equal(result.measured.p95_seconds,3);
 assert.equal(result.proxy.p50_seconds,100);assert.equal(inferenceBreakdown([]).measured.total_seconds,null);
});
