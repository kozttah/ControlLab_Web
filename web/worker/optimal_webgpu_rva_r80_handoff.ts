/** Private R80 profile binding; no duplicated compactor or native math. */
import {ResidentTeacherHandoff,r80HandoffProfile} from "./optimal_webgpu_rva_actor_handoff.ts";
import type {FinalTeacherLease} from "./optimal_webgpu_rvi_selective_train.ts";
export {r80HandoffProfile};
export function createR80Handoff(lease:FinalTeacherLease,seed:number,maxBytes:number,audit:boolean){return new ResidentTeacherHandoff(lease,maxBytes,audit,seed);}
