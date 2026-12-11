/**
 * Fachada pública do protocolo RPC v1.0 (CL-DIR-001, Apêndice A).
 * Consumidores da bridge, do Worker e da UI mantêm o mesmo caminho de importação.
 */

export {
  RPC_API_VERSION,
  RESULT_STATUSES,
  ERROR_CATEGORIES,
  ENGINE_LIFECYCLE_STATES,
  OPERATION_NAME_RE,
} from "./protocol/envelope.ts";
export type {
  RpcApiVersion,
  ResultStatus,
  ErrorCategory,
  EngineLifecycleState,
  WarningItem,
  WarningEntry,
  TypedError,
  Provenance,
  TimeoutPolicy,
  RpcRequest,
  RpcResponse,
  ObjectRef,
  MatrixInput,
  VectorInput,
  FeedbackSign,
  TypedRpcResponse,
  MaturityLevel,
  CapabilityDescriptor,
  ExecutionMetrics,
  SolverProgress,
  SolverProgressEvent,
} from "./protocol/envelope.ts";

export {
  REAL_DTYPES,
  COMPLEX_DTYPES,
  MEMORY_ORDERS,
  validateTensorDescriptor,
} from "./protocol/tensors.ts";
export type {
  RealDType,
  ComplexDType,
  TensorDType,
  MemoryOrder,
  RealTensor,
  ComplexTensor,
  ComplexVectorPair,
  BufferTensorRef,
  TensorDescriptor,
  PackedSparseCooPayload,
} from "./protocol/tensors.ts";

export {
  isArrayBufferDetached,
  markBufferTransferred,
} from "./protocol/buffer_state.ts";

export {
  ControlLabBridgeError,
  createTypedError,
  isPlainObject,
  isPyProxyLike,
  ensureFiniteJson,
  strictJsonStringify,
  strictJsonParse,
} from "./protocol/json.ts";

export { productOfShape } from "./protocol/scalar_checks.ts";

export {
  validateRpcRequest,
  validateTypedError,
  validateProvenance,
  validateRpcResponse,
  buildFailureRpcResponse,
} from "./protocol/rpc_validation.ts";

export {
  assertBufferUsable,
  dtypeByteSize,
  extractTransferableBuffers,
  verifyPostTransferDetachment,
  validateWireBinaryBuffer,
  rehydrateBinaryBufferToTensor,
  tensorToBinaryBuffer,
  containsExtractablePackedSparse,
  extractTensorsToBinaryBuffers,
  rehydrateBufferRefsInRecord,
} from "./protocol/binary_transfer.ts";
export type {
  WireBinaryBuffer,
  BinaryTensorInput,
  ExtractedTransferables,
} from "./protocol/binary_transfer.ts";

export {
  sha256Hex,
  computeCanonicalSha256,
  generateUuid,
} from "./protocol/canonical.ts";

export type {
  FuzzySystemRef,
  FuzzyFitAnfisPayload,
  FuzzyEvaluateSurfacePayload,
  TsUnmeasuredObserverMethod,
  DeriveTsUnmeasuredObserverSpecPayload,
  DeriveTsUnmeasuredObserverSpecResult,
  TsUnmeasuredObserverLmiPayload,
  TsUnmeasuredObserverLmiResult,
  SimulateTsUnmeasuredObserverPayload,
  SimulateTsUnmeasuredObserverResult,
} from "./protocol/fuzzy.ts";

export {
  PVM_RUNTIME_PROFILES,
  TS_PDC_TRACKING_MODES,
  PVM_TIME_DOMAINS,
} from "./protocol/pvm.ts";
export type {
  PvmRuntimeProfile,
  TsPdcTrackingMode,
  PvmTimeDomain,
  TsPdcRepresentationKind,
  PvmReferenceSignalSpec,
  PvmSimulationSettingsOverride,
  TsPdcExportScenario,
  ExportPvmBasePayload,
  ExportTsPdcPvmPayload,
  ExportPvmPayload,
  ExportPvmFileResult,
  ExportPvmDiagnostics,
  ExportPvmRpcResponse,
  ImportPvmPayload,
  ImportPvmResult,
  ExtractLtiFromPvmPayload,
  ExtractLtiFromPvmResult,
} from "./protocol/pvm.ts";

export type {
  InformationCriteriaDiagnostics,
  PersistenceOfExcitationDiagnostics,
  ResidualConfidenceDiagnostics,
  IdentificationFitMetrics,
  IdentificationPartitionMetrics,
  IdentificationReadinessChecks,
  IdentificationDiagnosticsSummary,
  SelectModelOrderCandidates,
  SelectModelOrderPayload,
  SelectModelOrderResult,
  PreprocessDatasetPayload,
  PreprocessDatasetResult,
  SplitTrainValidationPayload,
  SplitTrainValidationResult,
  CheckPersistenceOfExcitationPayload,
  CheckPersistenceOfExcitationResult,
  GeneratePrbsPayload,
  GeneratePrbsResult,
} from "./protocol/identification.ts";

export type {
  DesignPidPayload,
  DesignLeadPayload,
  DesignLagPayload,
  DesignLeadLagPayload,
  SisoCompensatorDesignResult,
} from "./protocol/siso.ts";

export type {
  ImportCtrlabPayload,
  InterconnectModelsPayload,
  InterconnectModelsResult,
  ComposePdcObserverPayload,
  ComposedPdcObserverController,
  ComposePdcObserverResult,
  NonlinearDynamicControllerDto,
  DatasetToCsvPayload,
  DatasetToCsvResult,
} from "./protocol/core_io.ts";

export {
  EXPERIMENT_OPERATIONS,
  EXPERIMENT_PROGRESS_STAGES,
  checkExperimentResponse,
} from "./protocol/experiments.ts";
export type {
  ExperimentProgressEvent,
  ExperimentObjectRef,
  ExperimentMetric,
  ExperimentStep,
  ExperimentScenario,
  ExperimentDefinitionDto,
  ExperimentCell,
  ExperimentResultDto,
  BuildExperimentPiPayload,
  BuildExperimentPiResult,
  RunExperimentPayload,
  RunExperimentResult,
} from "./protocol/experiments.ts";

export type {
  PolesInput,
  DesignPolePlacementPayload,
  DesignPolePlacementResult,
  DesignLqiPayload,
  DesignLqiResult,
  DesignKalmanPayload,
  DesignKalmanResult,
  DiscretizeZohPayload,
  DiscretizeZohResult,
  CheckPbhPayload,
  CheckPbhResult,
  ComputeGramiansPayload,
  ComputeGramiansResult,
  SolveCarePayload,
  SolveDarePayload,
  SolveRiccatiResult,
  SolveLyapunovPayload,
  SolveLyapunovResult,
  SolveSylvesterPayload,
  SolveSylvesterResult,
} from "./protocol/statespace.ts";

export * from "./protocol/optimal_control.ts";
