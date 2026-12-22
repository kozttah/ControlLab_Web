// node pack.mjs path/to/optimal_control_rust.wasm path/to/output.html
import {readFileSync,writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
const [wasm,destination]=process.argv.slice(2);
const source=name=>readFileSync(new URL(name,import.meta.url),"utf8");
const code=source("rk4.mjs"), bytes=readFileSync(wasm);
const hash=createHash("sha256").update(bytes).digest("hex");
if(!code.includes('const wasmHash = "'+hash+'";')) throw Error("WASM incompatível");
const embedded=code.replace("./optimal_control_rust.wasm","data:application/wasm;base64,"+bytes.toString("base64"));
const html=source("rk4.html").replace('<script type="module" src="rk4.mjs"></script>',
  ()=>'<script type="module">\n'+embedded+'\n</script>\n<!--\n'+source("../../../LICENSE")+'\n-->');
writeFileSync(destination,html,{flag:"wx"});
