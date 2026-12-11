/** Validação interna de campos primitivos e formas. */
import { ControlLabBridgeError } from "./json.ts";

export function assertNonEmptyString(value: unknown, field: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Campo '${field}' deve ser uma string não vazia.`,
      { parameters: { field } },
    );
  }
  return value;
}

export function assertNonNegativeInt(value: unknown, field: string): number {
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < 0 ||
    !Number.isFinite(value)
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Campo '${field}' deve ser um inteiro >= 0, recebido ${String(value)}.`,
      { parameters: { field, value: String(value) } },
    );
  }
  return value;
}

export function assertPositiveInt(value: unknown, field: string): number {
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < 1 ||
    !Number.isFinite(value)
  ) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `Campo '${field}' deve ser um inteiro >= 1, recebido ${String(value)}.`,
      { parameters: { field, value: String(value) } },
    );
  }
  return value;
}

export function validateFiniteNumberArray(arr: unknown, path: string): number[] {
  if (!Array.isArray(arr)) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path} deve ser um array numérico.`,
      { parameters: { path } },
    );
  }
  const out: number[] = new Array(arr.length);
  for (let i = 0; i < arr.length; i += 1) {
    const v = arr[i];
    if (typeof v !== "number" || !Number.isFinite(v)) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `${path}[${i}] deve ser um número finito, recebido ${String(v)}.`,
        { parameters: { path, index: i, value: String(v) } },
      );
    }
    out[i] = v;
  }
  return out;
}

export function validateShape(rawShape: unknown, path: string): number[] {
  if (!Array.isArray(rawShape) || rawShape.length < 1) {
    throw new ControlLabBridgeError(
      "VALIDATION_ERROR",
      `${path}.shape deve ser um array não vazio de inteiros >= 0.`,
      { parameters: { path } },
    );
  }
  const shape: number[] = [];
  for (let i = 0; i < rawShape.length; i += 1) {
    const d = rawShape[i];
    if (typeof d !== "number" || !Number.isInteger(d) || d < 0) {
      throw new ControlLabBridgeError(
        "VALIDATION_ERROR",
        `${path}.shape[${i}] inválido: ${String(d)}.`,
        { parameters: { path, index: i } },
      );
    }
    shape.push(d);
  }
  return shape;
}

export function productOfShape(shape: readonly number[]): number {
  let prod = 1;
  for (let i = 0; i < shape.length; i += 1) {
    prod *= shape[i];
  }
  return prod;
}
