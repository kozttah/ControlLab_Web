export const MIMO_ROBUST_PROGRESS_STAGES = ["validating", "computing", "completed"] as const;

export type MimoRobustProgressStage = typeof MIMO_ROBUST_PROGRESS_STAGES[number];

export interface MimoRobustProgressEvent {
  request_id: string;
  progress: { stage: MimoRobustProgressStage; elapsed_ms: number };
}

export function isMimoRobustOperation(operation: string): boolean {
  return operation === "mimo.analyze_uncertainty" || operation === "mimo.synthesize_uncertainty";
}
