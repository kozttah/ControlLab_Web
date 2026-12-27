/** Actual stock reference in pinned Node Pyodide; F1 structural proof, NOT native GPU. */
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath,pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const here=path.dirname(fileURLToPath(import.meta.url));
const root=process.argv.length===4&&process.argv[2]==='--root'?path.resolve(process.argv[3]):path.resolve(here,'../../..');
assert(process.argv.length===2 || (process.argv.length===4&&process.argv[2]==='--root'));
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const fixture=fs.readFileSync(path.join(here,'rva_canonical_q01_v1.json'));
assert.equal(sha(fixture),'25035b5e9fb2a1fbe529e8a3961865621d97bfa0031e92aacf250f2907cbeb86');
const parsed=JSON.parse(fixture);
const dist=path.join(root,'web','dist');
const pyodideDir=path.join(dist,'pyodide');
const modulePins={
 'control_lab/core/optimal_webgpu_rva_session.py':'414e78951b4172f30b771d81b5f17a1efafb42fee6b16dc6709dd55a72de6bca',
 'control_lab/core/optimal_webgpu_rva_compose_session.py':'28b08312b8297e719b864b9b27896e699f64b46bb98c6a8785e154d351a04a13',
 'control_lab/optimization/optimal_control/webgpu_rva_reference.py':'a9b7dee07c97c2a6a422dd3c8471783a57b186547f6608336fbac5bc59d05549',
};
for(const [name,expected] of Object.entries(modulePins)) assert.equal(sha(fs.readFileSync(path.join(root,name))),expected);
const {loadPyodide}=await import(pathToFileURL(path.join(pyodideDir,'pyodide.mjs')));
globalThis.require=createRequire(path.join(pyodideDir,'pyodide.asm.js'));
globalThis.__dirname=pyodideDir;
const py=await loadPyodide({indexURL:`${pyodideDir}/`});
await py.loadPackage(['numpy','scipy']);
py.FS.writeFile('/tmp/rva-portable-wheel.whl',fs.readFileSync(path.join(dist,'wheels','control_lab-1.0.0-py3-none-any.whl')));
py.runPython("import zipfile,sys\nzipfile.ZipFile('/tmp/rva-portable-wheel.whl').extractall('/tmp/rva-portable-wheel')\nsys.path.insert(0,'/tmp/rva-portable-wheel')");
for(const [name,expected] of Object.entries(modulePins)) assert.equal(sha(py.FS.readFile(`/tmp/rva-portable-wheel/${name}`)),expected);
const raw=py.toPy(parsed.raw_dto);
py.globals.set('raw_dto',raw);
try {
 py.runPython(fs.readFileSync(path.join(here,'rva_pyodide_contract.py'),'utf8'));
 const result=JSON.parse(py.runPython('run(raw_dto)'));
 assert.equal(result.scope,'actual_stock_node_pyodide_structural_synthetic_packets_no_gpu');
 assert.equal(result.critic_hash,'b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210');
 assert.equal(result.teacher64_hash,'850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a');
 assert.equal(result.teacher32_hash,parsed.identity.teacher32_hash);
 assert.equal(result.active_hash,parsed.identity.active_hash);
 assert.equal(result.orders_hash,parsed.identity.orders_hash);
 assert.equal(result.structural_epochs,2);
 assert.equal(result.source_generation,40);
 assert.equal(result.reserved,77030944);
 assert.equal(result.cleanup,true);
 console.log(JSON.stringify(result));
} finally {py.globals.delete('raw_dto'); raw.destroy();}
