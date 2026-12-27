// Independent native event observer; no numerical response or extra WebGPU call.
export function splitLeanTrace(trace, expectedCommits, finalBoundary) {
  const packets = [], retainBytes = 28 * 1632 * 4;
  let start = 0, retained = false;
  for (let i = 0; i < trace.length; i++) {
    const e = trace[i];
    if (e[0] === "copy" && e[6] === retainBytes) {
      if (retained) throw Error("duplicate retain");
      retained = true;
    }
    if (retained && e[0] === "submit") {
      packets.push(trace.slice(start, i + 1));
      retained = false;
      start = i + 1;
    }
  }
  if (retained || packets.length !== expectedCommits) throw Error("retention boundary");
  if (finalBoundary) {
    if (start === trace.length) throw Error("missing final teacher");
    packets.push(trace.slice(start));
  } else if (start !== trace.length) throw Error("extra native work");
  return packets;
}
export function verifyLeanTotals(r, updates) {
  if (updates !== 40 && updates !== 2) throw Error("update roster");
  const exact = updates === 40 ? {
    buffers:21, allocatedBytes:1570148, pipelines:10, submits:1649, dispatch:4126, copies:1547,
    copyBytes:43891244, maps:322, downloadBytes:713536, writes:1700, uploadBytes:319172,
    teacherChunks:286, teacherDispatches:1716, witnessDispatches:286, validatorDispatches:82,
    minibatches:960, progressPackets:282, progressBytes:36096, checkpointReads:40,
    checkpointBytes:677440, diagnosticReads:0, diagnosticBytes:0, witnessDiagnosticReads:0,
    witnessDiagnosticBytes:0, teacherRetentions:40, frozenCopies:41
  } : null;
  if (exact && (Object.keys(r).length !== Object.keys(exact).length ||
      Object.entries(exact).some(([k,v]) => r[k] !== v))) throw Error("exact Q01 lean counts");
  if (!exact && !(r.teacherChunks === 20 && r.teacherDispatches === 120 &&
      r.witnessDispatches === 20 && r.validatorDispatches === 6 && r.minibatches === 48 &&
      r.checkpointReads === 2 && r.maps === 18 && r.diagnosticReads === 0 &&
      r.witnessDiagnosticReads === 0 && r.buffers === 21))
    throw Error("short software smoke counts");
  return r;
}
