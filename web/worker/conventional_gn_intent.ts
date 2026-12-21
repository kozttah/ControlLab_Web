import { isPlainObject, MESHLESS_OPERATIONS } from "../bridge/protocol.ts";

/** Coarse transport signal only. Python owns model, route, resource and profile validation. */
export function wantsExplicitConventionalGnBatches(operation: string, payload: Record<string, unknown>): boolean {
  const problem = payload.problem;
  return operation === MESHLESS_OPERATIONS.train && payload.engine === "rust_wasm" &&
    payload.phase === undefined && isPlainObject(problem) &&
    (problem.training_method === undefined || problem.training_method === "gpi") &&
    problem.use_gauss_newton === true;
}
