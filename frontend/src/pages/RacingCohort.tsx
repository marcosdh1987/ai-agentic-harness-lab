import {useEffect,useRef,useState} from 'react';
import {SESSION_EXPIRED_EVENT} from '../api';
import {formatMeasurement as fmt} from '../gameplay/racingAnalysis.mjs';
import './RacingCohort.css';
type Stats={sample_count:number;total_seconds:number|null;p50_seconds:number|null;p95_seconds:number|null};
type Group={group_key:string;condition_fingerprint:string;treatment_fingerprint:string;condition:Record<string,unknown>;treatment:Record<string,unknown>;episode_ids:string[];episode_count:number;completion_rate:{numerator:number;denominator:number;value:number|null};finish_time_seconds:Stats&{finished_episode_count:number;coverage:number|null};status_counts:Record<string,number>;failure_stage_counts:Record<string,number>;outcome_counts:Record<string,number>;model_outcome_counts:Record<string,number>;model_attempts:number;invalid_action_rate:{numerator:number;denominator:number;value:number|null};inference:Record<'recorded_provider_phase'|'decision_duration_proxy',Stats>};
type Cohort={schema_version:string;selection:{episode_count:number;requested_episode_count?:number;included_episode_count:number;excluded_episode_count:number};denominator_scope:string;groups:Group[];excluded:{episode_id:string;code:string;missing_fields?:string[];reason?:string}[];uncertainty:{available:boolean;reason:string};limitations:string[]};
const reasons:Record<string,string>={missing_model_configuration:'Served model settings or model facts were not recorded.',missing_recording:'The recording is missing or has not finalized.',invalid_recording:'The recording is corrupt or inconsistent.',recording_read_error:'The recording could not be read.',non_model_controller:'Human or scripted controller; outside model groups.',unknown_model_identity:'Provider or requested model identity was not recorded.',invalid_treatment_provenance:'Model configuration provenance cannot be grouped.',missing_condition_fingerprint:'Required condition facts are missing.',recording_unavailable:'The finalized recording is unavailable.',recording_not_finalized:'The recording is still in progress.'};
function Counts({values}:{values:Record<string,number>}){return Object.keys(values).length?<ul>{Object.entries(values).map(([key,count])=><li key={key}>{key}: {count}</li>)}</ul>:<p>None recorded.</p>;}
export function RacingCohort({episodeIds,selectionLabel,onClose}:{episodeIds:string[];selectionLabel:string;onClose:()=>void}){
 const [snapshot]=useState(()=>[...new Set(episodeIds)]);
 const [data,setData]=useState<Cohort|null>(null),[error,setError]=useState(''),[retry,setRetry]=useState(0),[download,setDownload]=useState('');
 const panel=useRef<HTMLElement>(null);
 useEffect(()=>{panel.current?.scrollIntoView({block:'start',behavior:'smooth'});},[]);
 useEffect(()=>{
  const controller=new AbortController();let active=true,objectUrl='';setData(null);setError('');setDownload('');
  const expire=()=>{controller.abort();if(active){setData(null);setDownload('');setError('Session expired. Sign in to inspect these recordings.');}};
  window.addEventListener(SESSION_EXPIRED_EVENT,expire);
  const load=async()=>{
   if(snapshot.length===0||snapshot.length>16)throw Error('Choose between 1 and 16 recordings.');
   const response=await fetch('/api/gameplay/racing/comparisons/analysis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({episode_ids:snapshot}),credentials:'same-origin',signal:controller.signal});
   if(response.status===401){window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));return;}
   if(!response.ok){const body=await response.json().catch(()=>({}));throw Error(typeof body.detail==='string'?body.detail:`Recording summary unavailable (${response.status}).`);}
   const result:Cohort=await response.json();
   if(!active||controller.signal.aborted)return;
   if(result.schema_version!=='racing-cohort.v1'||!Array.isArray(result.groups)||!Array.isArray(result.excluded))throw Error('Unsupported recording-summary format. Update the app to inspect it.');
   objectUrl=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));setDownload(objectUrl);setData(result);
  };
  void load().catch(e=>{if(active&&e.name!=='AbortError')setError(e.message);});
  return()=>{active=false;controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);window.removeEventListener(SESSION_EXPIRED_EVENT,expire);};
 },[snapshot,retry]);
 return <section ref={panel} className="racing-analysis racing-cohort" aria-label="Selected recording analysis">
  <header><div><p className="race-eyebrow">DESCRIPTIVE RECORDING GROUPS / NO MODEL RANKING</p><h2>Analyze selected recordings.</h2><p>Frozen selection: {selectionLabel} · {snapshot.length} recording IDs. Changes to ghost selection do not update this report. Use the analysis button again to request a new snapshot.</p></div><button onClick={onClose}>Close summary</button></header>
  <details><summary>Requested recording IDs</summary><ul>{snapshot.map(id=><li key={id}><code>{id}</code></li>)}</ul></details>
  {error?<div role="alert"><p>{error}</p><button onClick={()=>setRetry(value=>value+1)}>Retry summary</button></div>:!data?<p role="status">Summarizing the selected recorded evidence…</p>:<>
   <p>{data.selection.included_episode_count} included / {data.selection.requested_episode_count??data.selection.episode_count} requested recordings · {data.selection.excluded_episode_count} excluded · {data.groups.length} condition-and-configuration groups.</p><p>{data.denominator_scope}</p><p>{data.uncertainty.reason} No independence assumption, automatic confidence intervals or ranking is applied.</p>
   {download&&<a href={download} download="racing-selected-recordings-analysis.json">Download this summary JSON ↓</a>}
   {!data.groups.length&&<p>No selected recordings have sufficient condition and model provenance for a group. Inspect exclusions below.</p>}
   <div className="cohort-groups">{data.groups.map((group,index)=><article className="cohort-group" key={group.group_key}>
    <h3>Group {index+1} · {String(group.treatment.requested_model??'Model unavailable')}</h3><p>{String(group.condition.observation_mode??'Modality unavailable')} · provider {String(group.treatment.provider??'Unavailable')} · {group.episode_count} recorded episodes</p>
    <p>Condition: <code>{group.condition_fingerprint}</code><br/>Model/configuration: <code>{group.treatment_fingerprint}</code></p>
    <h4>Recorded completion · failure-inclusive denominator</h4><p><strong>{group.completion_rate.numerator} / {group.completion_rate.denominator} episodes · {fmt(group.completion_rate.value==null?null:group.completion_rate.value*100,1,'%')}</strong></p><p>Every included recording counts, including errors, cancellations and budget stops. Launches without recordings are outside this denominator.</p>
    <h4>Finish time · conditional on a reported completed lap</h4><p>Median {fmt(group.finish_time_seconds.p50_seconds,2,'s')} · p95 {fmt(group.finish_time_seconds.p95_seconds,2,'s')}. Time samples: {group.finish_time_seconds.sample_count} / {group.finish_time_seconds.finished_episode_count} recorded finishers · coverage {fmt(group.finish_time_seconds.coverage==null?null:group.finish_time_seconds.coverage*100,1,'%')}. Missing times remain unavailable.</p>
    <h4>Inference samples · pooled decisions, seconds</h4><div className="analysis-table-wrap"><table><thead><tr><th>Source</th><th>Samples</th><th>Median (s)</th><th>p95 (s)</th><th>Total (s)</th></tr></thead><tbody>{([['recorded_provider_phase','Measured provider phase'],['decision_duration_proxy','Legacy decision-duration proxy']] as const).map(([key,label])=>{const stat=group.inference[key];return <tr key={key}><th>{label}</th><td>{stat.sample_count}</td><td>{fmt(stat.p50_seconds)}</td><td>{fmt(stat.p95_seconds)}</td><td>{fmt(stat.total_seconds)}</td></tr>;})}</tbody></table></div>
    <p>Invalid replies: {group.invalid_action_rate.numerator} / {group.invalid_action_rate.denominator} model attempts · {fmt(group.invalid_action_rate.value==null?null:group.invalid_action_rate.value*100,2,'%')}. Provider and capture failures are separate outcomes.</p>
    <div className="analysis-result-grid"><div><h4>Episode statuses (episodes)</h4><Counts values={group.status_counts}/></div><div><h4>Failure stages (non-applied decisions)</h4><Counts values={group.failure_stage_counts}/></div></div>
    <details><summary>Group conditions, model configuration and member IDs</summary><pre>{JSON.stringify({condition:group.condition,treatment:group.treatment,episode_ids:group.episode_ids},null,2)}</pre></details><details><summary>Decision outcome counts</summary><Counts values={group.outcome_counts}/><h4>Model-call outcomes</h4><Counts values={group.model_outcome_counts}/></details>
   </article>)}</div>
   <h3>Excluded recordings · {data.excluded.length}</h3>{data.excluded.length?<div className="analysis-table-wrap"><table><thead><tr><th>Recording ID</th><th>Code</th><th>Reason / missing facts</th></tr></thead><tbody>{data.excluded.map(item=><tr key={item.episode_id}><td><code>{item.episode_id}</code></td><td>{item.code}</td><td>{item.reason??reasons[item.code]??'This recording is ineligible for the descriptive groups.'}{!!item.missing_fields?.length&&<small>Missing: {item.missing_fields.join(', ')}</small>}</td></tr>)}</tbody></table></div>:<p>No selected recordings excluded.</p>}
   <details open><summary>Scope and limitations</summary><ul>{data.limitations.map(item=><li key={item}>{item}</li>)}</ul><p>Groups are shown descriptively, without a winner or global model ranking. Percentiles use nearest rank; medians use the middle sample or mean of the two middle samples.</p></details>
  </>}
 </section>;
}
