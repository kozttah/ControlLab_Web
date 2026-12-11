"""Contextual JSON decoding for the passive file adapters."""

from typing import Any

from control_lab.diagnostics import ValidationError, strict_json_loads


def _load_document_json(raw: str | bytes | bytearray | memoryview, *, context: str) -> Any:
    """Decode UTF-8 with file context, then apply the common strict JSON parser."""
    if isinstance(raw, (bytes, bytearray, memoryview)):
        try:
            text = bytes(raw).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(
                message=f"Conteúdo {context} não é UTF-8 válido: {exc}",
                parameters={"context": context},
            ) from exc
        return strict_json_loads(text)
    return strict_json_loads(raw)
