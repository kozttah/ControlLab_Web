/**
 * Ponto de entrada canônico do motor EPI WebGPU compartilhado entre Worker,
 * Bancada de Controle Ótimo (prévia) e suítes de verificação/benchmark.
 *
 * Fonte única (WP-EPI-26): a aplicação nunca importa arquivos de `tests/performance/`.
 */
export {
  compileUserSystemToWGSL,
  parseSafeExpression,
} from "./ast_wgsl_compiler.mjs";
export {
  USER_PROBLEM_CONTRACT_VERSION,
  buildCostExpressionFromSpec,
  createUserProblemSpec,
  isUserAstSpec,
  normalizeState,
  normalizeStateF32,
  denormalizeState,
  denormalizeAction,
  normalizeAction,
  sampleUserStates,
  serializeUserProblemSpec,
  deserializeUserProblemSpec,
} from "./user_problem_contract.mjs";
export {
  MESHFREE_KERNEL_VERSION,
  MESHFREE_USER_AST_KERNEL_VERSION,
  MESHFREE_LIMITS,
  estimateMeshfreeBytes,
  createSharedBasis,
  solveMeshfreeEPI,
  sampleStates,
} from "./meshfree.mjs";
export {
  canEstablishNonNegativeStageCost,
  classifyOutcome,
  evaluateTrajectoryStrict,
} from "./strict_rollout.mjs";
export {
  ARCHIVE_SCHEMA,
  computeSpecHash,
  computeBasisHash,
  computeActorThetaHash,
  buildFrozenArchive,
  serializeArchive,
  deserializeArchive,
  getArchiveActorTheta,
} from "./mono_archive.mjs";
export {
  SELECTOR_MODES,
  ALL_EXACT_SELECTOR_MODES,
  RECOMMENDED_WORKBENCH_SELECTORS,
  simulateClosedLoopEpisode,
  evaluateArchiveModes,
} from "./closed_loop_selector.mjs";
export {
  CRITIC_MODES,
  fitArchiveCriticsFP32,
  simulateCriticEpisode,
  evaluateCriticModes,
} from "./critic_selector.mjs";
export {
  PRECISION_LABELS,
  describeExecutionPrecision,
  summarizeModeEpisodes,
  compareEpisodesPairwise,
  computeRawSpeedup,
  benchmarkSelectorModes,
} from "./selector_metrics.mjs";
export {
  saveEpiArchiveToCtrlab,
  loadEpiArchiveFromCtrlab,
  sha256Hex,
} from "./ctrlab_archive_io.mjs";
export {
  SCIENTIFIC_EXPORT_SCHEMA,
  SCIENTIFIC_RESEARCH_EXPORT_SCHEMA,
  buildScientificExport,
  importScientificExport,
  buildDetailedResearchExport,
  importDetailedResearchExport,
  buildResearchExportZip,
  parseResearchExportZip,
} from "./scientific_interchange.mjs";
export {
  isSoftwareAdapterInfo,
  probeEpiPreviewCapability,
} from "./workbench_preview_session.mjs";
export {
  BELLMAN_EPI_KERNEL_VERSION,
  EVALUATION_MODES,
  harmonicBellmanOp,
  createDoubleIntegratorUserSpec,
  evalCriticFromPhi,
  buildFixedPolicyTransitionCache,
  runFittedPolicyEvaluation,
  evaluateBellmanDiagnosticsOnStates,
  buildGreedyBellmanPolicy,
  solveBellmanEPI,
} from "./bellman_epi.mjs";
export {
  BELLMAN_ARCHIVE_SCHEMA,
  BELLMAN_GATING_MODES,
  ENVELOPE_SCOPES,
  buildBellmanFrozenArchive,
  selectBellmanMoeAction,
  simulateBellmanMoeEpisode,
  serializeBellmanArchive,
  deserializeBellmanArchive,
} from "./bellman_moe.mjs";
export {
  BELLMAN_SCIENTIFIC_EXPORT_SCHEMA,
  adaptBellmanArchiveForRolloutReference,
  auditBellmanMoeAgainstRollouts,
  buildBellmanScientificExport,
  importBellmanScientificExport,
} from "./bellman_validation.mjs";
export {
  GRID_EPI_KERNEL_VERSION,
  GRID_EPI_CONTROLLER_SCHEMA,
  GRID_EPI_MAX_DIM,
  GRID_EPI_ADAPTIVE_MAX_DIM,
  GRID_EPI_MAX_NODES,
  buildUniformAxis,
  computeStrides,
  estimateGridEpiBytes,
  interpScalarGridND,
  interpPolicyGridND,
  prolongGridPopulation,
  refineAdaptiveAxesND,
  solveGridEPI,
  simulateGridEpiEpisode,
  serializeGridEpiController,
  deserializeGridEpiController,
} from "./grid_epi.mjs";


