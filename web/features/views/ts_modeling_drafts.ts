/** Editable qLPV draft shapes, matrix initialization and fresh didactic presets. */
import type { FemtMeshKind, TsHull } from "../../bridge/ts_modeling.ts";
import { expandSectorMatrixToDirect } from "../ts_modeling/symbolic_qlpv_ast.ts";

export type TsVia = "sector" | "tpmt" | "femt";
export type TsPresetId =
  | "pendulum_16"
  | "pendulum_2d"
  | "nonseparable_benchmark"
  | "external_lpv";
export const TS_VIAS: readonly TsVia[] = ["sector", "tpmt", "femt"];
export const TS_HULLS: readonly TsHull[] = ["CNO", "RNO-INO", "SN-NN", "MGK"];

export interface TsStateVarRow {
  name: string;
  min: number;
  max: number;
  unit: string;
  measured: boolean;
}

export interface TsExternalVarRow {
  name: string;
  min: number;
  max: number;
  measured: boolean;
}

export interface TsPremiseDraftRow {
  name: string;
  expression: string;
  measured: boolean;
  userMin: string;
  userMax: string;
  computedMin: number | null;
  computedMax: number | null;
  activeVariables: string[];
}

export interface TsAxisDraftConfig {
  gridPoints: number;
  rank: string;
  hull: TsHull;
  resamplePoints: string;
}

export interface TsSymbolicSystemMatrices {
  A: string[][];
  B: string[][];
  C: string[][];
  D: string[][];
  Bw: string[][];
  Dyw: string[][];
  Cz: string[][];
  Dzu: string[][];
  Dzw: string[][];
}

export interface TsQlpvDraft {
  modelId: string;
  presetSource: TsPresetId | "custom";
  timeDomain: "continuous" | "discrete";
  dt: number;
  n: number;
  m: number;
  p: number;
  enableGeneralized: boolean;
  nw: number;
  nz: number;
  states: TsStateVarRow[];
  externals: TsExternalVarRow[];
  premises: TsPremiseDraftRow[];
  sectorMatrices: TsSymbolicSystemMatrices;
  directMatrices: TsSymbolicSystemMatrices;
  axisSettings: Record<string, TsAxisDraftConfig>;
  tpmtDecomposition: "hosvd" | "hooi";
  svdTol: number;
  snTol: number;
  resampleMethod: "linear" | "pchip";
  hooiMaxIter: number;
  hooiConvTol: number;
  femtGlobalRank: string;
  femtHull: TsHull;
  femtMeshKind: FemtMeshKind;
  valPoints: number;
}

export interface TsPresetSpec {
  id: TsPresetId;
  label: string;
  description: string;
  defaultVia: TsVia;
  buildDraft: () => TsQlpvDraft;
}

export function zeroMatrix(rows: number, cols: number, diagOne = false): string[][] {
  return Array.from({ length: rows }, (_, r) =>
    Array.from({ length: cols }, (__, c) => (diagOne && r === c ? "1" : "0")),
  );
}

export function resizeMatrix(prev: string[][], rows: number, cols: number, fill = "0"): string[][] {
  return Array.from({ length: rows }, (_, r) =>
    Array.from({ length: cols }, (__, c) => prev[r]?.[c] ?? fill),
  );
}

export function baseSymbolicMatrices(
  n: number,
  m: number,
  p: number,
  nw = 1,
  nz = 1,
): TsSymbolicSystemMatrices {
  return {
    A: zeroMatrix(n, n),
    B: zeroMatrix(n, m),
    C: zeroMatrix(p, n, true),
    D: zeroMatrix(p, m),
    Bw: zeroMatrix(n, nw),
    Dyw: zeroMatrix(p, nw),
    Cz: zeroMatrix(nz, n, true),
    Dzu: zeroMatrix(nz, m),
    Dzw: zeroMatrix(nz, nw),
  };
}

export function defaultAxisConfig(gridPoints = 15): TsAxisDraftConfig {
  return {
    gridPoints,
    rank: "",
    hull: "CNO",
    resamplePoints: "",
  };
}

export function makePendulum16Draft(): TsQlpvDraft {
  const premises: TsPremiseDraftRow[] = [
    {
      name: "z1",
      expression: "1 / (1.0 + 0.2 * sin(x3)^2)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x3"],
    },
    {
      name: "z2",
      expression: "cos(x3)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x3"],
    },
    {
      name: "z3",
      expression: "sinc_rad(x3)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x3"],
    },
    {
      name: "z4",
      expression: "x4 * sin(x3)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x3", "x4"],
    },
  ];
  const sec = baseSymbolicMatrices(4, 1, 2);
  sec.A = [
    ["0", "1", "0", "0"],
    ["0", "0", "-1.962 * z1 * z2 * z3", "0.1 * z1 * z4"],
    ["0", "0", "0", "1"],
    ["0", "0", "23.544 * z1 * z3", "-0.2 * z1 * z2 * z4"],
  ];
  sec.B = [["0"], ["z1"], ["0"], ["-2.0 * z1 * z2"]];
  sec.C = [
    ["1", "0", "0", "0"],
    ["0", "0", "1", "0"],
  ];
  sec.D = [["0"], ["0"]];

  const dir = baseSymbolicMatrices(4, 1, 2);
  dir.A = expandSectorMatrixToDirect(sec.A, premises);
  dir.B = expandSectorMatrixToDirect(sec.B, premises);
  dir.C = structuredClone(sec.C);
  dir.D = structuredClone(sec.D);

  return {
    modelId: "ts-pendulum-16",
    presetSource: "pendulum_16",
    timeDomain: "continuous",
    dt: 0.01,
    n: 4,
    m: 1,
    p: 2,
    enableGeneralized: false,
    nw: 1,
    nz: 1,
    states: [
      { name: "x1", min: -2.0, max: 2.0, unit: "m", measured: true },
      { name: "x2", min: -3.0, max: 3.0, unit: "m/s", measured: true },
      { name: "x3", min: -0.6, max: 0.6, unit: "rad", measured: true },
      { name: "x4", min: -2.0, max: 2.0, unit: "rad/s", measured: true },
    ],
    externals: [],
    premises,
    sectorMatrices: sec,
    directMatrices: dir,
    axisSettings: {
      x3: defaultAxisConfig(15),
      x4: defaultAxisConfig(15),
    },
    tpmtDecomposition: "hosvd",
    svdTol: 1e-6,
    snTol: 1e-6,
    resampleMethod: "linear",
    hooiMaxIter: 50,
    hooiConvTol: 1e-9,
    femtGlobalRank: "",
    femtHull: "CNO",
    femtMeshKind: "kuhn_delaunay",
    valPoints: 128,
  };
}

function makePendulum2DDraft(): TsQlpvDraft {
  const premises: TsPremiseDraftRow[] = [
    {
      name: "z1",
      expression: "sinc_rad(x1)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1"],
    },
    {
      name: "z2",
      expression: "cos(x1)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1"],
    },
  ];
  const sec = baseSymbolicMatrices(2, 1, 1);
  sec.A = [
    ["0", "1"],
    ["-9.81 * z1", "-0.4 - 0.15 * z2"],
  ];
  sec.B = [["0"], ["1.0 + 0.2 * z2"]];
  sec.C = [["1", "0"]];
  sec.D = [["0"]];

  const dir = baseSymbolicMatrices(2, 1, 1);
  dir.A = expandSectorMatrixToDirect(sec.A, premises);
  dir.B = expandSectorMatrixToDirect(sec.B, premises);
  dir.C = structuredClone(sec.C);
  dir.D = structuredClone(sec.D);

  return {
    modelId: "ts-pendulum-2d",
    presetSource: "pendulum_2d",
    timeDomain: "continuous",
    dt: 0.01,
    n: 2,
    m: 1,
    p: 1,
    enableGeneralized: false,
    nw: 1,
    nz: 1,
    states: [
      { name: "x1", min: -1.0, max: 1.0, unit: "rad", measured: true },
      { name: "x2", min: -2.5, max: 2.5, unit: "rad/s", measured: true },
    ],
    externals: [],
    premises,
    sectorMatrices: sec,
    directMatrices: dir,
    axisSettings: { x1: defaultAxisConfig(25) },
    tpmtDecomposition: "hosvd",
    svdTol: 1e-6,
    snTol: 1e-6,
    resampleMethod: "linear",
    hooiMaxIter: 50,
    hooiConvTol: 1e-9,
    femtGlobalRank: "",
    femtHull: "CNO",
    femtMeshKind: "kuhn_delaunay",
    valPoints: 128,
  };
}

function makeNonseparableBenchmarkDraft(): TsQlpvDraft {
  const premises: TsPremiseDraftRow[] = [
    {
      name: "z1",
      expression: "sin(x1 + x2)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1", "x2"],
    },
    {
      name: "z2",
      expression: "cos(x1 - x2)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1", "x2"],
    },
  ];
  const sec = baseSymbolicMatrices(2, 1, 1);
  sec.A = [
    ["-1.0 - 0.5 * z1", "0.3 * z2"],
    ["0.2 * z1", "-2.0 + 0.4 * z2"],
  ];
  sec.B = [["1.0"], ["0.5 + 0.2 * z1"]];
  sec.C = [["1", "0"]];
  sec.D = [["0"]];

  const dir = baseSymbolicMatrices(2, 1, 1);
  dir.A = expandSectorMatrixToDirect(sec.A, premises);
  dir.B = expandSectorMatrixToDirect(sec.B, premises);
  dir.C = structuredClone(sec.C);
  dir.D = structuredClone(sec.D);

  return {
    modelId: "ts-coupled-2d",
    presetSource: "nonseparable_benchmark",
    timeDomain: "continuous",
    dt: 0.01,
    n: 2,
    m: 1,
    p: 1,
    enableGeneralized: false,
    nw: 1,
    nz: 1,
    states: [
      { name: "x1", min: -1.2, max: 1.2, unit: "", measured: true },
      { name: "x2", min: -1.2, max: 1.2, unit: "", measured: true },
    ],
    externals: [],
    premises,
    sectorMatrices: sec,
    directMatrices: dir,
    axisSettings: {
      x1: defaultAxisConfig(13),
      x2: defaultAxisConfig(13),
    },
    tpmtDecomposition: "hosvd",
    svdTol: 1e-6,
    snTol: 1e-6,
    resampleMethod: "linear",
    hooiMaxIter: 50,
    hooiConvTol: 1e-9,
    femtGlobalRank: "",
    femtHull: "CNO",
    femtMeshKind: "delaunay",
    valPoints: 128,
  };
}

function makeExternalLpvDraft(): TsQlpvDraft {
  const premises: TsPremiseDraftRow[] = [
    {
      name: "z1",
      expression: "theta1",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["theta1"],
    },
    {
      name: "z2",
      expression: "tanh(x1)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1"],
    },
  ];
  const sec = baseSymbolicMatrices(2, 1, 1);
  sec.A = [
    ["0", "1"],
    ["-2.0 * z1 - 0.5 * z2", "-1.2 * z1"],
  ];
  sec.B = [["0"], ["1.0 + 0.3 * z1"]];
  sec.C = [["1", "0"]];
  sec.D = [["0"]];

  const dir = baseSymbolicMatrices(2, 1, 1);
  dir.A = expandSectorMatrixToDirect(sec.A, premises);
  dir.B = expandSectorMatrixToDirect(sec.B, premises);
  dir.C = structuredClone(sec.C);
  dir.D = structuredClone(sec.D);

  return {
    modelId: "ts-lpv-external",
    presetSource: "external_lpv",
    timeDomain: "continuous",
    dt: 0.01,
    n: 2,
    m: 1,
    p: 1,
    enableGeneralized: false,
    nw: 1,
    nz: 1,
    states: [
      { name: "x1", min: -1.5, max: 1.5, unit: "m", measured: true },
      { name: "x2", min: -2.0, max: 2.0, unit: "m/s", measured: false },
    ],
    externals: [{ name: "theta1", min: 0.5, max: 1.5, measured: true }],
    premises,
    sectorMatrices: sec,
    directMatrices: dir,
    axisSettings: {
      x1: defaultAxisConfig(15),
      theta1: defaultAxisConfig(15),
    },
    tpmtDecomposition: "hosvd",
    svdTol: 1e-6,
    snTol: 1e-6,
    resampleMethod: "linear",
    hooiMaxIter: 50,
    hooiConvTol: 1e-9,
    femtGlobalRank: "",
    femtHull: "CNO",
    femtMeshKind: "kuhn_delaunay",
    valPoints: 128,
  };
}

export function makeBlankCustomDraft(): TsQlpvDraft {
  const premises: TsPremiseDraftRow[] = [
    {
      name: "z1",
      expression: "cos(x1)",
      measured: true,
      userMin: "",
      userMax: "",
      computedMin: null,
      computedMax: null,
      activeVariables: ["x1"],
    },
  ];
  const sec = baseSymbolicMatrices(2, 1, 1);
  sec.A = [
    ["0", "1"],
    ["-1.0 * z1", "-0.5"],
  ];
  sec.B = [["0"], ["1"]];
  sec.C = [["1", "0"]];
  sec.D = [["0"]];

  const dir = baseSymbolicMatrices(2, 1, 1);
  dir.A = [
    ["0", "1"],
    ["-1.0 * cos(x1)", "-0.5"],
  ];
  dir.B = [["0"], ["1"]];
  dir.C = [["1", "0"]];
  dir.D = [["0"]];

  return {
    modelId: "ts-custom-qlpv",
    presetSource: "custom",
    timeDomain: "continuous",
    dt: 0.01,
    n: 2,
    m: 1,
    p: 1,
    enableGeneralized: false,
    nw: 1,
    nz: 1,
    states: [
      { name: "x1", min: -1.0, max: 1.0, unit: "", measured: true },
      { name: "x2", min: -2.0, max: 2.0, unit: "", measured: true },
    ],
    externals: [],
    premises,
    sectorMatrices: sec,
    directMatrices: dir,
    axisSettings: { x1: defaultAxisConfig(15) },
    tpmtDecomposition: "hosvd",
    svdTol: 1e-6,
    snTol: 1e-6,
    resampleMethod: "linear",
    hooiMaxIter: 50,
    hooiConvTol: 1e-9,
    femtGlobalRank: "",
    femtHull: "CNO",
    femtMeshKind: "kuhn_delaunay",
    valPoints: 128,
  };
}

export const TS_PRESETS: Readonly<Record<TsPresetId, TsPresetSpec>> = {
  pendulum_16: {
    id: "pendulum_16",
    label: "Pêndulo Invertido sobre Carro (4 est. • 4 premissas / 16 regras)",
    description:
      "Planta mecânica qLPV clássica com 4 estados e 4 termos não-lineares z1..z4 (2⁴ = 16 vértices exatos no Setor). Edite livremente qualquer premissa, limite ou célula de A, B, C, D.",
    defaultVia: "sector",
    buildDraft: makePendulum16Draft,
  },
  pendulum_2d: {
    id: "pendulum_2d",
    label: "Pêndulo Mecânico Amortecido 2D (2 est. • sinc_rad & cos)",
    description:
      "Modelo compacto de 2 estados usando sinc_rad(x1) = sin(x1)/x1 suave na origem e cos(x1) (4 regras no Setor; 1 eixo ativo na TPMT/FEMT).",
    defaultVia: "sector",
    buildDraft: makePendulum2DDraft,
  },
  nonseparable_benchmark: {
    id: "nonseparable_benchmark",
    label: "Benchmark Acoplado 2D — sin(x1+x2) & cos(x1−x2) (FEMT vs TPMT)",
    description:
      "Não-linearidades acopladas entre x1 e x2 quebram a separabilidade modal: a FEMT (SVD global + simplices Delaunay) atinge exatidão nodal com estritamente menos regras que a TPMT.",
    defaultVia: "femt",
    buildDraft: makeNonseparableBenchmarkDraft,
  },
  external_lpv: {
    id: "external_lpv",
    label: "Planta LPV/qLPV com Sinal Externo θ₁(t) + Estado Não Medido",
    description:
      "Demonstra combinação de estados (x2 não medido) e parâmetro variante externo θ₁(t) ∈ [0.5, 1.5] medido em tempo real.",
    defaultVia: "sector",
    buildDraft: makeExternalLpvDraft,
  },
};

export function isTsPresetId(value: string): value is TsPresetId {
  return Object.hasOwn(TS_PRESETS, value);
}
