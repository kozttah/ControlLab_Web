/** Transferência, detecção de destacamento e reidratação de tensores binários. */
import {
  isArrayBufferDetached,
  markBufferTransferred,
} from "./buffer_state.ts";
import {
  ControlLabBridgeError,
  isPlainObject,
  PACKED_SPARSE_FLOAT64_FIELDS,
  PACKED_SPARSE_INT32_FIELDS,
  validatePackedTypedArray,
} from "./json.ts";
import {
  assertNonEmptyString,
  productOfShape,
  validateShape,
} from "./scalar_checks.ts";
import {
  COMPLEX_DTYPE_SET,
  MEMORY_ORDER_SET,
  REAL_DTYPE_SET,
} from "./tensors.ts";
import type {
  BufferTensorRef,
  ComplexDType,
  ComplexTensor,
  MemoryOrder,
  RealDType,
  RealTensor,
  TensorDType,
} from "./tensors.ts";

export interface WireBinaryBuffer {
  buffer_ref: string;
  shape: number[];
  dtype: TensorDType;
  order: MemoryOrder;
  buffer: ArrayBuffer;
  byte_length: number;
  imag_buffer?: ArrayBuffer;
  imag_byte_length?: number;
  packed_sparse?: boolean;
}

export interface BinaryTensorInput {
  shape: number[];
  dtype: TensorDType;
  order?: MemoryOrder;
  buffer: ArrayBuffer;
  byteOffset?: number;
  byteLength?: number;
  imagBuffer?: ArrayBuffer;
  imagByteOffset?: number;
  imagByteLength?: number;
}

export interface ExtractedTransferables {
  descriptors: Record<string, BufferTensorRef>;
  binaryEntries: Record<string, WireBinaryBuffer>;
  transferList: ArrayBuffer[];
  sourceBuffers: Array<{
    buffer_ref: string;
    buffer: ArrayBuffer;
    expectedByteLength: number;
  }>;
  preservedSenderCopy: boolean;
}

export function assertBufferUsable(
  buffer: ArrayBuffer,
  expectedMinByteLength = 1,
  label = "ArrayBuffer",
): void {
  if (!(buffer instanceof ArrayBuffer)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label} não é uma instância válida de ArrayBuffer.`,
    );
  }
  if (isArrayBufferDetached(buffer)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label} já foi transferido/destacado (detached, byteLength=${buffer.byteLength}) e não pode ser reutilizado.`,
      {
        parameters: { label, byteLength: buffer.byteLength, detached: true },
        next_step: "Use preserveSenderCopy: true se precisar manter acesso ao buffer após postMessage.",
      },
    );
  }
  if (expectedMinByteLength > 0 && buffer.byteLength === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${label} possui byteLength === 0 após transferência (buffer destacado).`,
      {
        parameters: { label, byteLength: 0 },
        next_step: "Use preserveSenderCopy: true para preservar uma cópia local no remetente.",
      },
    );
  }
}

export function dtypeByteSize(dtype: TensorDType): number {
  switch (dtype) {
    case "float64":
    case "int64":
      return 8;
    case "float32":
    case "int32":
      return 4;
    case "bool":
      return 1;
    case "complex128":
      return 8; // por plano (real e imag têm 8 bytes/elem cada)
    case "complex64":
      return 4; // por plano (real e imag têm 4 bytes/elem cada)
  }
}

function sliceArrayBuffer(
  buffer: ArrayBuffer,
  byteOffset = 0,
  byteLength?: number,
): ArrayBuffer {
  const start = byteOffset;
  const end = byteLength !== undefined ? byteOffset + byteLength : buffer.byteLength;
  if (start < 0 || end > buffer.byteLength || end < start) {
    throw new ControlLabBridgeError(
      "DIMENSION_MISMATCH",
      `Faixa de bytes inválida [${start}, ${end}) para ArrayBuffer de tamanho ${buffer.byteLength}.`,
    );
  }
  return buffer.slice(start, end);
}

function validateTypedArrayFinite(
  buffer: ArrayBuffer,
  dtype: TensorDType,
  expectedElements: number,
  label: string,
): void {
  const elemBytes = dtypeByteSize(dtype);
  const expectedBytes = expectedElements * elemBytes;
  if (buffer.byteLength !== expectedBytes) {
    throw new ControlLabBridgeError(
      "DIMENSION_MISMATCH",
      `Tamanho do buffer binário '${label}' (${buffer.byteLength} bytes) incompatível com shape (${expectedElements} elementos × ${elemBytes} bytes = ${expectedBytes} bytes).`,
      { parameters: { label, actualBytes: buffer.byteLength, expectedBytes } },
    );
  }
  if (dtype === "float64" || dtype === "complex128") {
    const view = new Float64Array(buffer);
    for (let i = 0; i < view.length; i += 1) {
      if (!Number.isFinite(view[i])) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Buffer binário '${label}' contém NaN/Infinity na posição ${i}.`,
          { parameters: { label, index: i, value: String(view[i]) } },
        );
      }
    }
  } else if (dtype === "float32" || dtype === "complex64") {
    const view = new Float32Array(buffer);
    for (let i = 0; i < view.length; i += 1) {
      if (!Number.isFinite(view[i])) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Buffer binário '${label}' contém NaN/Infinity na posição ${i}.`,
          { parameters: { label, index: i, value: String(view[i]) } },
        );
      }
    }
  }
}

export function extractTransferableBuffers(
  inputs: Record<string, BinaryTensorInput>,
  options?: { preserveSenderCopy?: boolean },
): ExtractedTransferables {
  const preserveSenderCopy = options?.preserveSenderCopy === true;
  const descriptors: Record<string, BufferTensorRef> = {};
  const binaryEntries: Record<string, WireBinaryBuffer> = {};
  const transferSet = new Set<ArrayBuffer>();
  const sourceBuffers: Array<{
    buffer_ref: string;
    buffer: ArrayBuffer;
    expectedByteLength: number;
  }> = [];

  for (const [buffer_ref, item] of Object.entries(inputs)) {
    assertNonEmptyString(buffer_ref, "buffer_ref");
    const shape = validateShape(item.shape, `$.buffers['${buffer_ref}']`);
    const order: MemoryOrder = item.order ?? "C";
    if (!MEMORY_ORDER_SET.has(order)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Ordem de memória inválida em buffer '${buffer_ref}': ${String(order)}`,
      );
    }
    const dtype = item.dtype;
    if (!REAL_DTYPE_SET.has(dtype) && !COMPLEX_DTYPE_SET.has(dtype)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Dtype inválido em buffer '${buffer_ref}': ${String(dtype)}`,
      );
    }

    const expectedElements = productOfShape(shape);
    const expectedMinBytes = expectedElements > 0 ? 1 : 0;
    assertBufferUsable(item.buffer, expectedMinBytes, `buffer['${buffer_ref}']`);

    const offset = item.byteOffset ?? 0;
    const len = item.byteLength ?? (item.buffer.byteLength - offset);
    const isSubSlice = offset !== 0 || len !== item.buffer.byteLength;

    let wireBuffer: ArrayBuffer;
    if (preserveSenderCopy || isSubSlice) {
      wireBuffer = sliceArrayBuffer(item.buffer, offset, len);
    } else {
      wireBuffer = item.buffer;
      sourceBuffers.push({
        buffer_ref,
        buffer: item.buffer,
        expectedByteLength: len,
      });
    }

    validateTypedArrayFinite(wireBuffer, dtype, expectedElements, buffer_ref);
    transferSet.add(wireBuffer);

    const entry: WireBinaryBuffer = {
      buffer_ref,
      shape,
      dtype,
      order,
      buffer: wireBuffer,
      byte_length: wireBuffer.byteLength,
    };

    if (COMPLEX_DTYPE_SET.has(dtype)) {
      if (!(item.imagBuffer instanceof ArrayBuffer)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Tensor complexo '${buffer_ref}' exige imagBuffer ArrayBuffer explícito.`,
        );
      }
      assertBufferUsable(
        item.imagBuffer,
        expectedMinBytes,
        `imagBuffer['${buffer_ref}']`,
      );
      const imOffset = item.imagByteOffset ?? 0;
      const imLen = item.imagByteLength ?? (item.imagBuffer.byteLength - imOffset);
      const imSubSlice = imOffset !== 0 || imLen !== item.imagBuffer.byteLength;
      const wireImag =
        preserveSenderCopy || imSubSlice
          ? sliceArrayBuffer(item.imagBuffer, imOffset, imLen)
          : item.imagBuffer;
      if (!preserveSenderCopy && !imSubSlice) {
        sourceBuffers.push({
          buffer_ref: `${buffer_ref}.imag`,
          buffer: item.imagBuffer,
          expectedByteLength: imLen,
        });
      }
      validateTypedArrayFinite(wireImag, dtype, expectedElements, `${buffer_ref}.imag`);
      transferSet.add(wireImag);
      entry.imag_buffer = wireImag;
      entry.imag_byte_length = wireImag.byteLength;
    }

    descriptors[buffer_ref] = {
      shape,
      dtype,
      order,
      buffer_ref,
    };
    binaryEntries[buffer_ref] = entry;
  }

  return {
    descriptors,
    binaryEntries,
    transferList: Array.from(transferSet),
    sourceBuffers,
    preservedSenderCopy: preserveSenderCopy,
  };
}

export function verifyPostTransferDetachment(
  extracted: ExtractedTransferables,
): void {
  if (extracted.preservedSenderCopy) {
    return;
  }
  for (const src of extracted.sourceBuffers) {
    markBufferTransferred(src.buffer);
    if (src.expectedByteLength > 0 && src.buffer.byteLength !== 0) {
      throw new ControlLabBridgeError(
        "INTERNAL_ERROR",
        `Falha de transferência: buffer '${src.buffer_ref}' ainda possui byteLength=${src.buffer.byteLength} após postMessage.`,
      );
    }
  }
}

export function validateWireBinaryBuffer(entry: WireBinaryBuffer): void {
  const expectedElements = productOfShape(entry.shape);
  assertBufferUsable(
    entry.buffer,
    expectedElements > 0 ? 1 : 0,
    `wireBuffer['${entry.buffer_ref}']`,
  );
  validateTypedArrayFinite(
    entry.buffer,
    entry.dtype,
    expectedElements,
    entry.buffer_ref,
  );
  if (COMPLEX_DTYPE_SET.has(entry.dtype)) {
    if (!(entry.imag_buffer instanceof ArrayBuffer)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Complex WireBinaryBuffer '${entry.buffer_ref}' sem imag_buffer.`,
      );
    }
    assertBufferUsable(
      entry.imag_buffer,
      expectedElements > 0 ? 1 : 0,
      `wireImagBuffer['${entry.buffer_ref}']`,
    );
    validateTypedArrayFinite(
      entry.imag_buffer,
      entry.dtype,
      expectedElements,
      `${entry.buffer_ref}.imag`,
    );
  }
}

export function rehydrateBinaryBufferToTensor(
  entry: WireBinaryBuffer,
): RealTensor | ComplexTensor {
  validateWireBinaryBuffer(entry);

  if (COMPLEX_DTYPE_SET.has(entry.dtype)) {
    const imagBuffer = entry.imag_buffer as ArrayBuffer;
    const realArr =
      entry.dtype === "complex128"
        ? Array.from(new Float64Array(entry.buffer))
        : Array.from(new Float32Array(entry.buffer));
    const imagArr =
      entry.dtype === "complex128"
        ? Array.from(new Float64Array(imagBuffer))
        : Array.from(new Float32Array(imagBuffer));
    return {
      shape: [...entry.shape],
      dtype: entry.dtype as ComplexDType,
      order: entry.order,
      real: realArr,
      imag: imagArr,
    };
  }

  let data: number[];
  switch (entry.dtype) {
    case "float64":
      data = Array.from(new Float64Array(entry.buffer));
      break;
    case "float32":
      data = Array.from(new Float32Array(entry.buffer));
      break;
    case "int32":
      data = Array.from(new Int32Array(entry.buffer));
      break;
    case "int64": {
      const view = new BigInt64Array(entry.buffer);
      data = Array.from(view, (v) => Number(v));
      break;
    }
    case "bool":
      data = Array.from(new Uint8Array(entry.buffer), (v) => (v ? 1 : 0));
      break;
    default:
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Dtype inesperado na reidratação binária: ${String(entry.dtype)}`,
      );
  }

  return {
    shape: [...entry.shape],
    dtype: entry.dtype as RealDType,
    order: entry.order,
    data,
  };
}

export function tensorToBinaryBuffer(
  buffer_ref: string,
  tensor: RealTensor | ComplexTensor,
): WireBinaryBuffer {
  const shape = validateShape(tensor.shape, buffer_ref);
  const expectedLen = productOfShape(shape);
  if ("data" in tensor) {
    let ab: ArrayBuffer;
    if (tensor.dtype === "float64") {
      const f = Float64Array.from(tensor.data);
      ab = f.buffer;
    } else if (tensor.dtype === "float32") {
      const f = Float32Array.from(tensor.data);
      ab = f.buffer;
    } else if (tensor.dtype === "int32") {
      const i = Int32Array.from(tensor.data);
      ab = i.buffer;
    } else if (tensor.dtype === "int64") {
      const bi = BigInt64Array.from(tensor.data.map((n) => BigInt(Math.trunc(n))));
      ab = bi.buffer;
    } else {
      const u = Uint8Array.from(tensor.data.map((n) => (n ? 1 : 0)));
      ab = u.buffer;
    }
    validateTypedArrayFinite(ab, tensor.dtype, expectedLen, buffer_ref);
    return {
      buffer_ref,
      shape,
      dtype: tensor.dtype,
      order: tensor.order,
      buffer: ab,
      byte_length: ab.byteLength,
    };
  }
  const realBuf =
    tensor.dtype === "complex128"
      ? Float64Array.from(tensor.real).buffer
      : Float32Array.from(tensor.real).buffer;
  const imagBuf =
    tensor.dtype === "complex128"
      ? Float64Array.from(tensor.imag).buffer
      : Float32Array.from(tensor.imag).buffer;
  return {
    buffer_ref,
    shape,
    dtype: tensor.dtype,
    order: tensor.order,
    buffer: realBuf,
    byte_length: realBuf.byteLength,
    imag_buffer: imagBuf,
    imag_byte_length: imagBuf.byteLength,
  };
}

function isPackedRealTensorDescriptor(value: unknown): value is RealTensor {
  return (
    isPlainObject(value) &&
    Array.isArray(value.shape) &&
    (value.dtype === "int32" || value.dtype === "float64") &&
    typeof value.order === "string" &&
    Array.isArray(value.data)
  );
}

export function containsExtractablePackedSparse(node: unknown): boolean {
  if (Array.isArray(node)) {
    for (let i = 0; i < node.length; i += 1) {
      const item = node[i];
      if (
        typeof item === "object" &&
        item !== null &&
        containsExtractablePackedSparse(item)
      ) {
        return true;
      }
    }
    return false;
  }
  if (!isPlainObject(node)) {
    return false;
  }
  for (const [k, v] of Object.entries(node)) {
    if (k === "F_k_packed" && isPlainObject(v)) {
      for (const [fk, fv] of Object.entries(v)) {
        if (
          (PACKED_SPARSE_INT32_FIELDS.has(fk) && fv instanceof Int32Array) ||
          (PACKED_SPARSE_FLOAT64_FIELDS.has(fk) && fv instanceof Float64Array) ||
          ((PACKED_SPARSE_INT32_FIELDS.has(fk) ||
            PACKED_SPARSE_FLOAT64_FIELDS.has(fk)) &&
            isPackedRealTensorDescriptor(fv))
        ) {
          return true;
        }
      }
    } else if (typeof v === "object" && v !== null) {
      if (k === "data" || k === "real" || k === "imag") {
        if (Array.isArray(v) && (v.length === 0 || typeof v[0] === "number")) {
          continue;
        }
      }
      if (containsExtractablePackedSparse(v)) {
        return true;
      }
    }
  }
  return false;
}

export function extractTensorsToBinaryBuffers(
  record: Record<string, unknown>,
  prefix = "res",
  options?: {
    preserveSenderCopy?: boolean;
    packedSparseOnly?: boolean;
  },
): {
  replaced: Record<string, unknown>;
  buffers: Record<string, WireBinaryBuffer>;
  transferList: ArrayBuffer[];
} {
  const preserveSenderCopy = options?.preserveSenderCopy === true;
  const packedSparseOnly = options?.packedSparseOnly === true;
  const buffers: Record<string, WireBinaryBuffer> = {};
  const transferList: ArrayBuffer[] = [];
  const transferSet = new Set<ArrayBuffer>();
  let seq = 0;

  const pushUniqueTransfer = (ab: ArrayBuffer): ArrayBuffer => {
    if (transferSet.has(ab)) {
      const cloned = ab.slice(0);
      transferSet.add(cloned);
      transferList.push(cloned);
      return cloned;
    }
    transferSet.add(ab);
    transferList.push(ab);
    return ab;
  };

  const extractTypedArrayToPackedWireBuffer = (
    bufferRef: string,
    fieldName: string,
    arr: Int32Array | Float64Array,
    dtype: "int32" | "float64",
  ): BufferTensorRef => {
    validatePackedTypedArray(fieldName, arr, bufferRef);
    const rawBuf = arr.buffer as ArrayBuffer;
    const isSubSlice =
      arr.byteOffset !== 0 || arr.byteLength !== rawBuf.byteLength;
    const wireAb =
      preserveSenderCopy || isSubSlice
        ? sliceArrayBuffer(rawBuf, arr.byteOffset, arr.byteLength)
        : rawBuf;
    const uniqueAb = pushUniqueTransfer(wireAb);
    const shape = [arr.length];
    buffers[bufferRef] = {
      buffer_ref: bufferRef,
      shape,
      dtype,
      order: "C",
      buffer: uniqueAb,
      byte_length: uniqueAb.byteLength,
      packed_sparse: true,
    };
    return {
      shape,
      dtype,
      order: "C",
      buffer_ref: bufferRef,
    } satisfies BufferTensorRef;
  };

  const extractPackedSparseObject = (
    packed: Record<string, unknown>,
    keyPath: string,
  ): Record<string, unknown> => {
    const outPacked: Record<string, unknown> = {};
    for (const [fk, fv] of Object.entries(packed)) {
      if (PACKED_SPARSE_INT32_FIELDS.has(fk) && fv instanceof Int32Array) {
        seq += 1;
        const bufferRef = `${prefix}-${keyPath}_${fk}-${seq}`;
        outPacked[fk] = extractTypedArrayToPackedWireBuffer(
          bufferRef,
          fk,
          fv,
          "int32",
        );
      } else if (
        PACKED_SPARSE_FLOAT64_FIELDS.has(fk) &&
        fv instanceof Float64Array
      ) {
        seq += 1;
        const bufferRef = `${prefix}-${keyPath}_${fk}-${seq}`;
        outPacked[fk] = extractTypedArrayToPackedWireBuffer(
          bufferRef,
          fk,
          fv,
          "float64",
        );
      } else if (
        (PACKED_SPARSE_INT32_FIELDS.has(fk) ||
          PACKED_SPARSE_FLOAT64_FIELDS.has(fk)) &&
        isPackedRealTensorDescriptor(fv)
      ) {
        seq += 1;
        const bufferRef = `${prefix}-${keyPath}_${fk}-${seq}`;
        const wb = tensorToBinaryBuffer(bufferRef, fv);
        const uniqueAb = pushUniqueTransfer(wb.buffer);
        buffers[bufferRef] = {
          ...wb,
          buffer: uniqueAb,
          byte_length: uniqueAb.byteLength,
          packed_sparse: true,
        };
        outPacked[fk] = {
          shape: wb.shape,
          dtype: wb.dtype,
          order: wb.order,
          buffer_ref: bufferRef,
        } satisfies BufferTensorRef;
      } else {
        outPacked[fk] = walk(fv, `${keyPath}_${fk}`);
      }
    }
    return outPacked;
  };

  const walk = (node: unknown, keyPath: string): unknown => {
    if (Array.isArray(node)) {
      return node.map((item, idx) => walk(item, `${keyPath}_${idx}`));
    }
    if (isPlainObject(node)) {
      if (
        !packedSparseOnly &&
        Array.isArray(node.shape) &&
        typeof node.dtype === "string" &&
        typeof node.order === "string" &&
        (Array.isArray(node.data) ||
          (Array.isArray(node.real) && Array.isArray(node.imag)))
      ) {
        seq += 1;
        const bufferRef = `${prefix}-${keyPath}-${seq}`;
        const wb = tensorToBinaryBuffer(
          bufferRef,
          node as unknown as RealTensor | ComplexTensor,
        );
        const uniqueAb = pushUniqueTransfer(wb.buffer);
        let uniqueImag: ArrayBuffer | undefined;
        if (wb.imag_buffer) {
          uniqueImag = pushUniqueTransfer(wb.imag_buffer);
        }
        buffers[bufferRef] = {
          ...wb,
          buffer: uniqueAb,
          byte_length: uniqueAb.byteLength,
          ...(uniqueImag !== undefined
            ? { imag_buffer: uniqueImag, imag_byte_length: uniqueImag.byteLength }
            : {}),
        };
        return {
          shape: wb.shape,
          dtype: wb.dtype,
          order: wb.order,
          buffer_ref: bufferRef,
        } satisfies BufferTensorRef;
      }
      const out: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(node)) {
        if (k === "F_k_packed" && isPlainObject(v)) {
          out[k] = extractPackedSparseObject(v, "F_k_packed");
        } else {
          out[k] = walk(v, k);
        }
      }
      return out;
    }
    return node;
  };

  return {
    replaced: walk(record, "root") as Record<string, unknown>,
    buffers,
    transferList,
  };
}

export function rehydrateBufferRefsInRecord(
  record: Record<string, unknown>,
  wireBuffers: Record<string, WireBinaryBuffer>,
): Record<string, unknown> {
  const tensorMap: Record<string, RealTensor | ComplexTensor> = {};
  for (const [refName, wb] of Object.entries(wireBuffers)) {
    tensorMap[refName] = rehydrateBinaryBufferToTensor(wb);
  }
  const walk = (node: unknown): unknown => {
    if (Array.isArray(node)) {
      return node.map(walk);
    }
    if (isPlainObject(node)) {
      if (
        typeof node.buffer_ref === "string" &&
        node.buffer_ref in tensorMap &&
        Object.keys(node).length === 4
      ) {
        return tensorMap[node.buffer_ref];
      }
      const out: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(node)) {
        out[k] = walk(v);
      }
      return out;
    }
    return node;
  };
  return walk(record) as Record<string, unknown>;
}
