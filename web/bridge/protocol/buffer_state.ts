/** Estado de buffers transferidos, compartilhado pela validação e pelo transporte. */

const transferredBufferRegistry = new WeakSet<ArrayBuffer>();

export function isArrayBufferDetached(buffer: ArrayBuffer): boolean {
  if (!(buffer instanceof ArrayBuffer)) {
    return true;
  }
  const maybeDetached = (buffer as ArrayBuffer & { readonly detached?: boolean }).detached;
  if (typeof maybeDetached === "boolean") {
    return maybeDetached;
  }
  return transferredBufferRegistry.has(buffer);
}

export function markBufferTransferred(buffer: ArrayBuffer): void {
  transferredBufferRegistry.add(buffer);
}
