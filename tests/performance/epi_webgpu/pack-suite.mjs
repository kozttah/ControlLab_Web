// node pack-suite.mjs path/to/optimal_control_rust.wasm destination.html
import {readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
const [wasm,out]=process.argv.slice(2);
const src=name=>readFileSync(new URL(name,import.meta.url),"utf8");
const hash=b=>createHash("sha256").update(b).digest("hex");
const bytes=readFileSync(wasm), frozen=Buffer.from(src("../webgpu/critics.json"));
const rk=src("../webgpu/rk4.mjs"), search=src("../webgpu/search.mjs");
if(!rk.includes(hash(bytes)) || !search.includes(hash(frozen))) throw Error("SHA incompatível");
function prefix(text,marker) {
  if(text.split(marker).length!==2) throw Error("Rever integração de "+marker);
  return text.split(marker)[0];
}
const bare=s=>s.replace(/^import .*;\n/m,"").replaceAll("export async function","async function");
const parts=[prefix(rk,"export {wasmHash"),bare(prefix(search,"async function start(){"))];
for(const [file,fn] of [["evaluation","evaluate"],["elite","buildElite"],["evolution","evolve"]])
  parts.push("const "+fn+"=(()=>{\n"+bare(src(file+".mjs"))+"\nreturn "+fn+";})();");
parts.push("const {diagnose,probe}=(()=>{"+bare(src("diagnose.mjs"))+"\nreturn {diagnose,probe};})();");
parts.push(bare(src("blocks.mjs")),src("suite.mjs"));
const script=parts.join("\n");
const meta={schema:"ControlLab-suite/2",wasmHash:hash(bytes),weightHash:hash(frozen),
  searchSources:[hash(rk),hash(search)],scriptHash:hash(script)};
const header="const build="+JSON.stringify(meta)+",binary='"+bytes.toString("base64")+"',frozen='"+frozen.toString("base64")+"';\n";
const html=src("suite.html").replace("<!--bundle-->",()=>'<script type="module">'+header+script+'</script>\n<!--\n'+src("../../../LICENSE")+'\n-->');
writeFileSync(out,html,{flag:"wx"});
