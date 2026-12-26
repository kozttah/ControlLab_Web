/** Bounded, request-local accounting for copies and completed Rust kernels. */
export class MeshlessTrace {
  private readonly records = new Map<string, Record<string, number>>();
  private stage: "critic" | "actor" = "critic";
  private readonly frames: Array<{ child: number }> = [];

  markActor(): void { this.stage = "actor"; }

  withStage<T>(stage: "critic" | "actor", action: () => T): T {
    const previous = this.stage;
    this.stage = stage;
    try { return action(); }
    finally { this.stage = previous; }
  }

  track<T>(name: string, rows: number, bytes: number | (() => number), action: () => T): T {
    const stage = this.stage;
    const frame = { child: 0 };
    this.frames.push(frame);
    const now = performance.now();
    let successful = false;
    try {
      const result = action();
      successful = true;
      return result;
    } finally {
      const elapsed = performance.now() - now;
      this.frames.pop();
      const parent = this.frames.at(-1);
      if (parent) parent.child += elapsed;
      if (successful) {
        const record = this.records.get(stage) ?? {};
        const add = (key: string, value: number) => { record[key] = (record[key] ?? 0) + value; };
        add(`bridge_${name}_calls`, 1);
        add(`bridge_${name}_rows`, rows);
        add("bridge_copy_bytes", typeof bytes === "number" ? bytes : bytes());
        add("bridge_measured_us", Math.max(0, Math.round((elapsed - frame.child) * 1000)));
        this.records.set(stage, record);
      }
    }
  }

  /** Experimental bridge diagnostics only, never a scientific operation count.
   * Peak fields are maxima within a stage, not sums of allocation events. */
  resident(prefix: string, fields: Record<string, number>, peaks: readonly string[] = []): void {
    const record = this.records.get(this.stage) ?? {};
    for (const [key, value] of Object.entries(fields)) {
      const name = `bridge_actor_resident_${prefix}${key}`;
      record[name] = peaks.includes(key) ? Math.max(record[name] ?? 0, value) : (record[name] ?? 0) + value;
    }
    this.records.set(this.stage, record);
  }

  /** Calibrated per-operation phase diagnostics (packing/parse/copy/grow/validation/stages).
   * Callers must only invoke this after a completed native call, never on aborted attempts. */
  phase(prefix: string, fields: Record<string, number>, peaks: readonly string[] = []): void {
    const record = this.records.get(this.stage) ?? {};
    for (const [key, value] of Object.entries(fields)) {
      const name = `bridge_${prefix}_${key}`;
      record[name] = peaks.includes(key)
        ? Math.max(record[name] ?? 0, value)
        : (record[name] ?? 0) + value;
    }
    this.records.set(this.stage, record);
  }

  counts(stage: "critic" | "actor"): Readonly<Record<string, number>> {
    return { ...this.records.get(stage) };
  }
}
