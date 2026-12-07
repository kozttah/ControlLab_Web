/** Observe the desired UI/store state instead of assuming a fixed worker latency. */
export async function waitForState(
  description: string, ready: () => boolean | Promise<boolean>, timeoutMs = 10_000,
): Promise<void> {
  const deadline = performance.now() + timeoutMs;
  for (;;) {
    if (await ready()) return;
    if (performance.now() >= deadline) throw new Error(`Timeout waiting for ${description} after ${timeoutMs} ms`);
    await new Promise<void>((resolve) => setTimeout(resolve, 10));
  }
}
