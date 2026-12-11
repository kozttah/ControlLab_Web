import assert from "node:assert/strict";
import test from "node:test";

import * as protocol from "../../../web/bridge/protocol.ts";

test("F7 protocol facade retains the RPC v1.0 runtime surface without exposing internal helpers", () => {
  for (const name of [
    "RPC_API_VERSION", "RESULT_STATUSES", "ERROR_CATEGORIES", "ENGINE_LIFECYCLE_STATES",
    "REAL_DTYPES", "COMPLEX_DTYPES", "MEMORY_ORDERS", "OPERATION_NAME_RE",
    "PVM_RUNTIME_PROFILES", "TS_PDC_TRACKING_MODES", "PVM_TIME_DOMAINS",
    "EXPERIMENT_OPERATIONS", "EXPERIMENT_PROGRESS_STAGES", "checkExperimentResponse",
    "ControlLabBridgeError", "createTypedError", "isPlainObject", "isPyProxyLike",
    "ensureFiniteJson", "strictJsonStringify", "strictJsonParse", "productOfShape",
    "validateTensorDescriptor", "validateRpcRequest", "validateTypedError", "validateProvenance",
    "validateRpcResponse", "buildFailureRpcResponse", "isArrayBufferDetached", "assertBufferUsable",
    "markBufferTransferred", "dtypeByteSize", "extractTransferableBuffers", "verifyPostTransferDetachment",
    "validateWireBinaryBuffer", "rehydrateBinaryBufferToTensor", "tensorToBinaryBuffer",
    "containsExtractablePackedSparse", "extractTensorsToBinaryBuffers", "rehydrateBufferRefsInRecord",
    "sha256Hex", "computeCanonicalSha256", "generateUuid",
  ]) {
    assert.ok(Object.keys(protocol).includes(name), name + " missing from the protocol facade");
  }
  for (const name of ["ERROR_CATEGORY_SET", "assertNonEmptyString", "sanitizeOptionalRecord", "validatePackedTypedArray"]) {
    assert.ok(!Object.keys(protocol).includes(name), name + " must remain internal");
  }
  assert.equal(protocol.RPC_API_VERSION, "1.0");
});

test("F7 protocol facade keeps a single transfer state and a single typed error boundary", () => {
  const values = new Float64Array([-1.25, 3.5]);
  const wire = protocol.extractTensorsToBinaryBuffers({
    F_k_packed: {
      k_idx: new Int32Array([0, 1]),
      rows: new Int32Array([0, 1]),
      cols: new Int32Array([0, 1]),
      vals: values,
    },
  }, "packed-sdp");
  assert.ok(wire.transferList.includes(values.buffer as ArrayBuffer));
  const incoming = structuredClone({
    payload: wire.replaced,
    buffers: wire.buffers,
  }, { transfer: wire.transferList });
  assert.equal(values.byteLength, 0);
  const restored = protocol.rehydrateBufferRefsInRecord(incoming.payload, incoming.buffers);
  assert.deepEqual(restored, {
    F_k_packed: {
      k_idx: { shape: [2], order: "C", dtype: "int32", data: [0, 1] },
      rows: { shape: [2], order: "C", dtype: "int32", data: [0, 1] },
      cols: { shape: [2], order: "C", dtype: "int32", data: [0, 1] },
      vals: { shape: [2], order: "C", dtype: "float64", data: [-1.25, 3.5] },
    },
  });

  assert.throws(
    () => protocol.ensureFiniteJson({ F_k_packed: { vals: values } }),
    (error: unknown) => error instanceof protocol.ControlLabBridgeError
      && error.code === "VALIDATION_ERROR"
      && error.typedError.parameters?.detached === true,
  );
  // The digest is the external SHA-256 of the canonical UTF-8 bytes:
  // {"a":1,"b":[true,null]}
  assert.equal(protocol.computeCanonicalSha256({ b: [true, null], a: 1 }),
    "1cc69c7fa23616ca2ec3ee70d24390a6225c8832db8a4c814c7e0e7f942f8668");
});
