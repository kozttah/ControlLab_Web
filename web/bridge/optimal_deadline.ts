import { OPTIMAL_CONTROL_OPERATIONS, isPlainObject, type RpcRequest } from "./protocol.ts";

/** Runtime soft deadline for adaptive grids only; never changes the hard guard. */
export function adaptiveSoftBudget(request: RpcRequest, payload = request.payload): number | undefined {
  const problem = payload.problem;
  const { soft_timeout_ms: soft, hard_timeout_ms: hard } = request.timeout_policy;
  if (request.operation !== OPTIMAL_CONTROL_OPERATIONS.solve ||
    !isPlainObject(problem) || !isPlainObject(problem.grid) || problem.grid.kind !== "adaptive" ||
    typeof soft !== "number" || !Number.isSafeInteger(soft) || soft <= 0 || soft >= hard) return undefined;
  return soft;
}

/** Comparable monotonic epoch across Window/Worker (High Resolution Time). */
export function adaptiveDeadlineAt(request: RpcRequest): number | undefined {
  const budget = adaptiveSoftBudget(request);
  return budget === undefined ? undefined : performance.timeOrigin + performance.now() + budget;
}

/** Include transit/Worker queue time by converting sender's epoch into a local monotonic deadline. */
export function adaptiveDeadlineCheck(
  request: RpcRequest,
  payload: Record<string, unknown>,
  started: number,
  senderDeadlineAt: unknown,
  now: () => number = () => performance.now(),
  origin = performance.timeOrigin,
): (() => boolean) | undefined {
  const budget = adaptiveSoftBudget(request, payload);
  if (budget === undefined) return undefined;
  // Direct Worker callers without a stamp get an arrival-relative soft budget.
  // A supplied stamp can only shorten, never extend, that local budget.
  const deadline = typeof senderDeadlineAt === "number" && Number.isFinite(senderDeadlineAt)
    ? Math.min(started + budget, senderDeadlineAt - origin)
    : started + budget;
  return () => now() >= deadline;
}
