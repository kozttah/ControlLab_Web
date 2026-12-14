/** Eliminação de Gauss–Jordan com pivoteamento parcial para a interface LMI. */
type InverseResult =
  | { ok: true; data: number[] }
  | { ok: false; column: number; pivotMagnitude: number };

export const LMI_PIVOT_TOLERANCE = 1e-13;

/** A camada chamadora mantém seus limites de ordem e mensagens de diagnóstico. */
export function invertLmiSquare(
  data: ArrayLike<number>,
  n: number,
  rejectNonFinitePivot = false,
): InverseResult {
  const augmented = Array.from({ length: n }, (_, row) => {
    const values: number[] = [];
    for (let col = 0; col < n; col += 1) values.push(data[row * n + col]);
    for (let col = 0; col < n; col += 1) values.push(row === col ? 1 : 0);
    return values;
  });
  for (let col = 0; col < n; col += 1) {
    let pivotRow = col;
    let pivotMagnitude = Math.abs(augmented[col][col]);
    for (let row = col + 1; row < n; row += 1) {
      const candidate = Math.abs(augmented[row][col]);
      if (candidate > pivotMagnitude) {
        pivotMagnitude = candidate;
        pivotRow = row;
      }
    }
    if (pivotMagnitude <= LMI_PIVOT_TOLERANCE ||
        (rejectNonFinitePivot && !Number.isFinite(pivotMagnitude))) {
      return { ok: false, column: col, pivotMagnitude };
    }
    if (pivotRow !== col) {
      [augmented[col], augmented[pivotRow]] = [augmented[pivotRow], augmented[col]];
    }
    const pivot = augmented[col][col];
    for (let j = 0; j < 2 * n; j += 1) augmented[col][j] /= pivot;
    for (let row = 0; row < n; row += 1) {
      if (row === col) continue;
      const factor = augmented[row][col];
      if (factor === 0) continue;
      for (let j = 0; j < 2 * n; j += 1) augmented[row][j] -= factor * augmented[col][j];
    }
  }

  const inverse: number[] = [];
  for (const row of augmented) {
    for (let j = n; j < 2 * n; j += 1) inverse.push(row[j]);
  }
  return { ok: true, data: inverse };
}
