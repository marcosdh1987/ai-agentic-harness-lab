export function formatMeasurement(value:unknown,digits?:number,unit?:string):string;
export function decisionPage<T extends {outcome:string}>(rows:T[],outcome?:string,requestedPage?:number):{rows:T[];total:number;page:number;pages:number};
export function plotSegments<T extends {index:number}>(rows:T[],key:keyof T):number[][][];
type InferenceStats={sample_count:number;proxy_sample_count:number;total_seconds:number|null;p50_seconds:number|null;p95_seconds:number|null};
export function inferenceBreakdown(rows:{inference_source:string|null;inference_seconds:number|null}[]):{measured:InferenceStats;proxy:InferenceStats};
