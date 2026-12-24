// node pack-suite.mjs path/to/optimal_control_rust.wasm destination.html [--ref-sha <sha>]
// or: node pack-suite.mjs --epi-only destination.html [--ref-sha <sha>]
import {readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {execSync} from "node:child_process";

const args=process.argv.slice(2);
const shaIdx=args.indexOf("--ref-sha");
let refSha=null;
if(shaIdx>=0) { refSha=args[shaIdx+1]; args.splice(shaIdx,2); }
if(!refSha) {
  try { refSha=execSync("git rev-parse HEAD",{encoding:"utf8"}).trim(); }
  catch { refSha="unknown"; }
}
const [arg0,out]=args;
const epiOnly=arg0==="--epi-only";
const src=name=>readFileSync(new URL(name,import.meta.url),"utf8");
const hash=b=>createHash("sha256").update(b).digest("hex");
function prefix(text,marker) {
  if(text.split(marker).length!==2) throw Error("Rever integração de "+marker);
  return text.split(marker)[0];
}
const bare=s=>s.replace(/^import .*;\n/gm,"").replaceAll("export async function","async function")
  .replaceAll("export function","function").replaceAll("export const","const");
const parts=[];
let meta, headerPrefix="";
if(!epiOnly) {
  const bytes=readFileSync(arg0), frozen=Buffer.from(src("../webgpu/critics.json"));
  const rk=src("../webgpu/rk4.mjs"), search=src("../webgpu/search.mjs");
  if(!rk.includes(hash(bytes)) || !search.includes(hash(frozen))) throw Error("SHA incompatível");
  parts.push(prefix(rk,"export {wasmHash"),bare(prefix(search,"async function start(){")));
  meta={schema:"ControlLab-suite/4",operatorVersion:"bellman_envelope",kernelVersion:"epi16-bellman-envelope-v1",
    seed:12345,referenceSha:refSha,wasmHash:hash(bytes),weightHash:hash(frozen),
    searchSources:[hash(rk),hash(search)],epiOnly:false};
  headerPrefix="binary='"+bytes.toString("base64")+"',frozen='"+frozen.toString("base64")+"',";
} else {
  parts.push("const $=s=>document.querySelector(s); const digest=async b=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),v=>v.toString(16).padStart(2,'0')).join('');");
  meta={schema:"ControlLab-suite/4",operatorVersion:"bellman_envelope",kernelVersion:"epi16-bellman-envelope-v1",
    seed:12345,referenceSha:refSha,wasmHash:null,weightHash:null,searchSources:[],epiOnly:true};
  headerPrefix="binary='',frozen='',";
}
for(const [file,fn] of [["evaluation","evaluate"],["elite","buildElite"],["evolution","evolve"]])
  parts.push("const "+fn+"=(()=>{\n"+bare(src(file+".mjs"))+"\nreturn "+fn+";})();");
parts.push("const {diagnose,probe}=(()=>{\n"+bare(src("diagnose.mjs"))+"\nreturn {diagnose,probe};})();");
parts.push(bare(src("blocks.mjs")));
parts.push("const EPI08=(()=>{\n"+bare(src("adaptive.mjs"))+"\nreturn {PROBLEMS,solveAdaptiveEPI,verifyClosedLoopF64,ADAPTIVE_KERNEL_VERSION};})();");
parts.push("const EPI09=(()=>{\n"+bare(src("meshfree.mjs"))+"\nreturn {MESHFREE_PROBLEMS,sampleStates,solveMeshfreeEPI,evalPolicyF64,evaluateTestSetF64,MESHFREE_KERNEL_VERSION};})();");
parts.push("const EPI15=(()=>{\n"+bare(src("paper_cases.mjs"))+"\nreturn {PAPER_SPECS,solvePaperCaseEPI,verifyPaperClosedLoopF64,PAPER_KERNEL_VERSION};})();");
parts.push(src("suite.mjs"));
const script=parts.join("\n");
meta.scriptHash=hash(script);
const header="const build="+JSON.stringify(meta)+","+headerPrefix+"hasSearch="+(!epiOnly)+";\n";
const html=src("suite.html").replace("<!--bundle-->",()=>'<script type="module">'+header+script+'</script>\n<!--\n'+src("../../../LICENSE")+'\n-->');
writeFileSync(out,html,{flag:"wx"});
