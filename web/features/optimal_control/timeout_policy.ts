import type { TimeoutPolicy } from "../../bridge/protocol/envelope.ts";
import { MESHLESS_OPERATIONS, OPTIMAL_CONTROL_OPERATIONS } from "../../bridge/protocol/optimal_control.ts";
import { webgpuOps } from "./webgpu_product.ts";
import { isPlainObject } from "../../bridge/protocol/json.ts";

/** Allow cooperative return of a retained adaptive policy before the existing hard guard. */
export function optimalTimeoutPolicy(operation: string, payload: Record<string, unknown>): TimeoutPolicy {
  if (operation === OPTIMAL_CONTROL_OPERATIONS.prepare || operation === MESHLESS_OPERATIONS.prepare || operation===webgpuOps.prepare)
    return { hard_timeout_ms: 30_000 };
  if (operation === MESHLESS_OPERATIONS.train || operation===webgpuOps.train)
    return { hard_timeout_ms: 900_000 };
  if (operation === OPTIMAL_CONTROL_OPERATIONS.solve &&
      isPlainObject(payload.problem) && isPlainObject(payload.problem.grid) && payload.problem.grid.kind === "adaptive")
    return { hard_timeout_ms: 120_000, soft_timeout_ms: 105_000 };
  return { hard_timeout_ms: 120_000 };
}
