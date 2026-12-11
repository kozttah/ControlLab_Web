/** Descritores e validação estrutural de tensores. */
import {
  ControlLabBridgeError,
  isPlainObject,
} from "./json.ts";
import {
  assertNonEmptyString,
  productOfShape,
  validateFiniteNumberArray,
  validateShape,
} from "./scalar_checks.ts";

export const REAL_DTYPES = [
  "float64",
  "float32",
  "int64",
  "int32",
  "bool",
] as const;

export type RealDType = (typeof REAL_DTYPES)[number];

export const COMPLEX_DTYPES = ["complex128", "complex64"] as const;

export type ComplexDType = (typeof COMPLEX_DTYPES)[number];

export type TensorDType = RealDType | ComplexDType;

export const MEMORY_ORDERS = ["C", "F"] as const;

export type MemoryOrder = (typeof MEMORY_ORDERS)[number];

export const REAL_DTYPE_SET = new Set<string>(REAL_DTYPES);

export const COMPLEX_DTYPE_SET = new Set<string>(COMPLEX_DTYPES);

export const MEMORY_ORDER_SET = new Set<string>(MEMORY_ORDERS);

export interface RealTensor {
  shape: number[];
  dtype: RealDType;
  order: MemoryOrder;
  data: number[];
}

export interface ComplexTensor {
  shape: number[];
  dtype: ComplexDType;
  order: MemoryOrder;
  real: number[];
  imag: number[];
}

export interface ComplexVectorPair {
  real: number[];
  imag: number[];
}

export interface BufferTensorRef {
  shape: number[];
  dtype: TensorDType;
  order: MemoryOrder;
  buffer_ref: string;
}

export type TensorDescriptor =
  | RealTensor
  | ComplexTensor
  | ComplexVectorPair
  | BufferTensorRef;

export interface PackedSparseCooPayload {
  k_idx: Int32Array | number[] | TensorDescriptor | BufferTensorRef;
  rows: Int32Array | number[] | TensorDescriptor | BufferTensorRef;
  cols: Int32Array | number[] | TensorDescriptor | BufferTensorRef;
  vals: Float64Array | number[] | TensorDescriptor | BufferTensorRef;
}

export function validateTensorDescriptor(
  tensor: unknown,
  path = "$.tensor",
): TensorDescriptor {
  if (!isPlainObject(tensor)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path} deve ser um objeto JSON.`,
      { parameters: { path } },
    );
  }

  const keys = Object.keys(tensor);

  if ("buffer_ref" in tensor) {
    const allowed = new Set(["shape", "dtype", "order", "buffer_ref"]);
    for (const k of keys) {
      if (!allowed.has(k)) {
        throw new ControlLabBridgeError(
          "VALIDATION_ERROR",
          `Chave não permitida em BufferTensorRef (${path}): ${k}`,
          { parameters: { path, key: k } },
        );
      }
    }
    const shape = validateShape(tensor.shape, path);
    const dtype = tensor.dtype;
    if (
      typeof dtype !== "string" ||
      (!REAL_DTYPE_SET.has(dtype) && !COMPLEX_DTYPE_SET.has(dtype))
    ) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `dtype inválido em ${path}: ${String(dtype)}`,
        { parameters: { path, dtype: String(dtype) } },
      );
    }
    const order = tensor.order;
    if (typeof order !== "string" || !MEMORY_ORDER_SET.has(order)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `order inválido em ${path}: ${String(order)}`,
        { parameters: { path, order: String(order) } },
      );
    }
    const buffer_ref = assertNonEmptyString(tensor.buffer_ref, `${path}.buffer_ref`);
    return {
      shape,
      dtype: dtype as TensorDType,
      order: order as MemoryOrder,
      buffer_ref,
    };
  }

  if ("real" in tensor && "imag" in tensor && !("shape" in tensor)) {
    if (keys.length !== 2) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `ComplexVectorPair (${path}) deve conter apenas 'real' e 'imag'.`,
        { parameters: { path, keys } },
      );
    }
    const real = validateFiniteNumberArray(tensor.real, `${path}.real`);
    const imag = validateFiniteNumberArray(tensor.imag, `${path}.imag`);
    if (real.length !== imag.length) {
      throw new ControlLabBridgeError(
        "DIMENSION_MISMATCH",
        `Comprimento de real (${real.length}) difere de imag (${imag.length}) em ${path}.`,
        { parameters: { path, real_len: real.length, imag_len: imag.length } },
      );
    }
    return { real, imag };
  }

  const shape = validateShape(tensor.shape, path);
  const dtype = tensor.dtype;
  const order = tensor.order;
  if (typeof order !== "string" || !MEMORY_ORDER_SET.has(order)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `order inválido em ${path}: ${String(order)}`,
      { parameters: { path, order: String(order) } },
    );
  }
  const expectedLen = productOfShape(shape);

  if (typeof dtype === "string" && COMPLEX_DTYPE_SET.has(dtype)) {
    const allowed = new Set(["shape", "dtype", "order", "real", "imag"]);
    if (keys.length !== allowed.size || keys.some((k) => !allowed.has(k))) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Chaves inválidas em ComplexTensor (${path}).`,
        { parameters: { path, keys } },
      );
    }
    const real = validateFiniteNumberArray(tensor.real, `${path}.real`);
    const imag = validateFiniteNumberArray(tensor.imag, `${path}.imag`);
    if (real.length !== expectedLen || imag.length !== expectedLen) {
      throw new ControlLabBridgeError(
        "DIMENSION_MISMATCH",
        `Comprimento de ComplexTensor (${real.length}, ${imag.length}) incompatível com shape [${shape.join(",")}] em ${path}.`,
        { parameters: { path, shape, expectedLen } },
      );
    }
    return {
      shape,
      dtype: dtype as ComplexDType,
      order: order as MemoryOrder,
      real,
      imag,
    };
  }

  if (typeof dtype === "string" && REAL_DTYPE_SET.has(dtype)) {
    const allowed = new Set(["shape", "dtype", "order", "data"]);
    if (keys.length !== allowed.size || keys.some((k) => !allowed.has(k))) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `Chaves inválidas em RealTensor (${path}).`,
        { parameters: { path, keys } },
      );
    }
    const data = validateFiniteNumberArray(tensor.data, `${path}.data`);
    if (data.length !== expectedLen) {
      throw new ControlLabBridgeError(
        "DIMENSION_MISMATCH",
        `Comprimento de RealTensor.data (${data.length}) incompatível com shape [${shape.join(",")}] (esperado ${expectedLen}) em ${path}.`,
        { parameters: { path, shape, actualLen: data.length, expectedLen } },
      );
    }
    return {
      shape,
      dtype: dtype as RealDType,
      order: order as MemoryOrder,
      data,
    };
  }

  throw new ControlLabBridgeError(
    "VALIDATION_ERROR",
    `dtype inválido em tensor (${path}): ${String(dtype)}`,
    { parameters: { path, dtype: String(dtype) } },
  );
}
