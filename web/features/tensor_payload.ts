/** Construct the canonical UI payload; validation remains with the engine. */
import type { RealTensor } from "../bridge/protocol.ts";

export function makeFloat64Tensor(shape: number[], data: number[]): RealTensor {
  return { shape, dtype: "float64", order: "C", data };
}
