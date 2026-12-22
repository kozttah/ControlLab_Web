// node pack-search.mjs input.wasm destination.html
import {readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
const [wasm,destination]=process.argv.slice(2);
const source=name=>readFileSync(new URL(name,import.meta.url),"utf8");
const bytes=readFileSync(wasm), frozen=Buffer.from(source("critics.json"));
const code=source("rk4.mjs").split("if(document.querySelector(")[0]+"\n"+source("search.mjs").replace(/^import .*;\n/,"");
for(const data of [bytes,frozen]){
  if(!code.includes(createHash("sha256").update(data).digest("hex"))) throw Error("Hash incompatível");
}
const embedded=code.replaceAll("./optimal_control_rust.wasm","data:application/wasm;base64,"+bytes.toString("base64"))
  .replace("./critics.json","data:application/json;base64,"+frozen.toString("base64"));
const html=source("search.html").replace('<script type="module" src="search.mjs"></script>',
  ()=>'<script type="module">\n'+embedded+'\n</script>\n<!--\n'+source("../../../LICENSE")+'\n-->');
writeFileSync(destination,html,{flag:"wx"});
