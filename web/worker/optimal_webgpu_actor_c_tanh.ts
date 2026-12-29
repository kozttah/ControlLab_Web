/** Shared WGSL fragment only for private C visitation and C reevaluation.
 * For finite |raw| >= 10, true tanh already rounds to an exact binary32
 * endpoint: 2/(exp(20)+1) < 2^-25. Branch before the builtin to avoid
 * nonfinite saturated results. Preserve the original caller finite guards
 * and signed zero; all interior values still use the stock builtin.
 * VJP continues to use 1-y*y on the represented output.
 */
export const ACTOR_C_TANH_WGSL=`fn actor_c_tanh(raw:f32)->f32{
 if(!finite(raw)){return raw;}
 if(raw==0.){return raw;}
 if(raw>=10.){return 1.;}
 if(raw<=-10.){return -1.;}
 return tanh(raw);
}
`;
