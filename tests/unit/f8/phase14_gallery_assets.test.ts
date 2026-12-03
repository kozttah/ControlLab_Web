/**
 * Testes de integridade dos ativos da Galeria de Exemplos Prontos (.ctrlab)
 * da Fase 14 (WP-PH14-05-F8-PHASE14-MANUAL-AND-EXAMPLES).
 *
 * Verifica:
 * 1. Existência física dos 4 projetos de `EXAMPLE_PROJECT_CATALOG` em `web/public/<path>`
 *    e espelho em `docs/manual/assets/<filename>`;
 * 2. Assinatura mágica ZIP (`PK\x03\x04`), tamanho não nulo e abaixo de `DEFAULT_MAX_GALLERY_CTRLAB_BYTES`;
 * 3. Carregamento estritamente passivo via `loadGalleryExampleProject` com `fetchImpl` local
 *    (`passive_import: true`, `code_executed: false`, SHA-256 válido e base64 preenchido).
 */

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_MAX_GALLERY_CTRLAB_BYTES,
  EXAMPLE_PROJECT_CATALOG,
  ZIP_LOCAL_FILE_HEADER_MAGIC,
  hasValidZipMagicHeader,
  loadGalleryExampleProject,
  type GalleryFetchFn,
  type PassiveCtrlabImportInput,
} from "../../../web/storage/example_gallery.ts";

const THIS_DIR = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(THIS_DIR, "..", "..", "..");
const WEB_PUBLIC_DIR = path.join(REPO_ROOT, "web", "public");
const MANUAL_ASSETS_DIR = path.join(REPO_ROOT, "docs", "manual", "assets");

function makeLocalPublicFetchImpl(publicRoot: string): GalleryFetchFn {
  return async (url: string) => {
    const cleanRel = url.replace(/^\.?\//, "");
    const absPath = path.resolve(publicRoot, cleanRel);
    if (!absPath.startsWith(publicRoot + path.sep) || !existsSync(absPath)) {
      return {
        ok: false,
        status: 404,
        statusText: "Not Found",
        async arrayBuffer() {
          return new ArrayBuffer(0);
        },
      };
    }
    const buf = readFileSync(absPath);
    const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      headers: {
        get(name: string) {
          return name.toLowerCase() === "content-length" ? String(buf.byteLength) : null;
        },
      },
      async arrayBuffer() {
        return ab;
      },
    };
  };
}

test("Fase 14 Gallery: todos os 4 projetos .ctrlab existem em web/public/ e docs/manual/assets/ com cabeçalho ZIP válido", () => {
  assert.equal(EXAMPLE_PROJECT_CATALOG.length, 4);

  for (const descriptor of EXAMPLE_PROJECT_CATALOG) {
    const publicPath = path.join(WEB_PUBLIC_DIR, descriptor.path);
    assert.equal(
      existsSync(publicPath),
      true,
      `Arquivo da galeria ausente em web/public/: ${publicPath}`,
    );

    const stat = statSync(publicPath);
    assert.ok(stat.size > 0, `Arquivo vazio: ${descriptor.path}`);
    assert.ok(
      stat.size <= DEFAULT_MAX_GALLERY_CTRLAB_BYTES,
      `Arquivo excede limite de 16 MiB: ${descriptor.path} (${stat.size} bytes)`,
    );

    const bytes = new Uint8Array(readFileSync(publicPath));
    assert.equal(
      hasValidZipMagicHeader(bytes),
      true,
      `Assinatura ZIP (PK\\x03\\x04) inválida em ${descriptor.path}`,
    );
    for (let i = 0; i < ZIP_LOCAL_FILE_HEADER_MAGIC.length; i += 1) {
      assert.equal(bytes[i], ZIP_LOCAL_FILE_HEADER_MAGIC[i]);
    }

    const filename = path.basename(descriptor.path);
    const mirrorPath = path.join(MANUAL_ASSETS_DIR, filename);
    assert.equal(
      existsSync(mirrorPath),
      true,
      `Espelho ausente em docs/manual/assets/: ${mirrorPath}`,
    );
    const mirrorBytes = new Uint8Array(readFileSync(mirrorPath));
    assert.equal(mirrorBytes.byteLength, bytes.byteLength, `Tamanho divergente no espelho ${filename}`);
  }
});

test("Fase 14 Gallery: loadGalleryExampleProject carrega passivamente todos os 4 .ctrlab via fetchImpl local", async () => {
  const fetchImpl = makeLocalPublicFetchImpl(WEB_PUBLIC_DIR);

  for (const descriptor of EXAMPLE_PROJECT_CATALOG) {
    const captured: PassiveCtrlabImportInput[] = [];
    const loaded = await loadGalleryExampleProject(descriptor.id, {
      fetchImpl,
      importCtrlab: async (input) => {
        captured.push(input);
        return {
          status: "success",
          example_id: input.descriptor.id,
          size_bytes: input.size_bytes,
          passive_import: input.passive_import,
          code_executed: input.code_executed,
        };
      },
    });

    assert.equal(loaded.descriptor.id, descriptor.id);
    assert.equal(loaded.url, descriptor.path);
    assert.equal(loaded.passive_import, true);
    assert.equal(loaded.code_executed, false);
    assert.ok(loaded.size_bytes > 0 && loaded.size_bytes <= DEFAULT_MAX_GALLERY_CTRLAB_BYTES);
    assert.match(loaded.sha256, /^[0-9a-f]{64}$/);
    assert.equal(captured.length, 1);
    assert.equal(captured[0].passive_import, true);
    assert.equal(captured[0].code_executed, false);
    assert.ok(captured[0].bytes_base64.length > 0);
    assert.equal(hasValidZipMagicHeader(captured[0].bytes), true);
  }
});
