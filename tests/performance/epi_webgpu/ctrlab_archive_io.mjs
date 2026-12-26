/**
 * Persistência `.ctrlab` (ZIP padrão v1.0.0) para arquivo congelado `epi-mono-archive/1`
 * (WP-EPI-23 / N6).
 *
 * Conforme `contracts/schemas/ctrlab_manifest.schema.json` v1.0.0:
 *  - `manifest.json` com `format: "ctrlab"`, `schema_version: "1.0.0"`, `app_version`,
 *    `created_at`, `project_id`, `project_revision`, `hashes` (SHA-256 hex de 64 chars
 *    para cada membro), `capabilities.required_features`, `contents`, `provenance`;
 *  - ZIP padrão sem compressão (método STORE=0, CRC-32 IEEE, compatível com `zipfile`
 *    do Python, `unzip` e navegadores sem dependências externas);
 *  - Validação fail-closed na reabertura: integridade CRC-32, schema do manifesto,
 *    SHA-256 de todos os membros e recarga estrita via `deserializeArchive`.
 */
import { ARCHIVE_SCHEMA, serializeArchive, deserializeArchive } from "./mono_archive.mjs";

const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", { fatal: true });

// Tabela CRC-32 IEEE 802.3
const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i++) {
  let c = i;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  CRC_TABLE[i] = c >>> 0;
}

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

export async function sha256Hex(bytes) {
  const buf = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
}

function writeU16(view, off, val) {
  view.setUint16(off, val & 0xffff, true);
}
function writeU32(view, off, val) {
  view.setUint32(off, val >>> 0, true);
}

/**
 * Empacota um dicionário `{ path: Uint8Array }` em ZIP padrão (STORE).
 */
export function buildZipStore(entriesMap) {
  const names = Object.keys(entriesMap).sort();
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const name of names) {
    const nameBytes = encoder.encode(name);
    const data = entriesMap[name];
    const crc = crc32(data);
    const size = data.length;

    const lfh = new Uint8Array(30 + nameBytes.length);
    const lv = new DataView(lfh.buffer);
    writeU32(lv, 0, 0x04034b50); // local file header signature
    writeU16(lv, 4, 20); // version needed
    writeU16(lv, 6, 0x0800); // UTF-8 flag
    writeU16(lv, 8, 0); // STORE
    writeU16(lv, 10, 0);
    writeU16(lv, 12, 0);
    writeU32(lv, 14, crc);
    writeU32(lv, 18, size);
    writeU32(lv, 22, size);
    writeU16(lv, 26, nameBytes.length);
    writeU16(lv, 28, 0);
    lfh.set(nameBytes, 30);

    const cdh = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(cdh.buffer);
    writeU32(cv, 0, 0x02014b50); // central dir header
    writeU16(cv, 4, 20);
    writeU16(cv, 6, 20);
    writeU16(cv, 8, 0x0800);
    writeU16(cv, 10, 0);
    writeU16(cv, 12, 0);
    writeU16(cv, 14, 0);
    writeU32(cv, 16, crc);
    writeU32(cv, 20, size);
    writeU32(cv, 24, size);
    writeU16(cv, 28, nameBytes.length);
    writeU16(cv, 30, 0);
    writeU16(cv, 32, 0);
    writeU16(cv, 34, 0);
    writeU16(cv, 36, 0);
    writeU32(cv, 38, 0);
    writeU32(cv, 42, offset);
    cdh.set(nameBytes, 46);

    localParts.push(lfh, data);
    centralParts.push(cdh);
    offset += lfh.length + size;
  }

  const centralSize = centralParts.reduce((s, p) => s + p.length, 0);
  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  writeU32(ev, 0, 0x06054b50);
  writeU16(ev, 4, 0);
  writeU16(ev, 6, 0);
  writeU16(ev, 8, names.length);
  writeU16(ev, 10, names.length);
  writeU32(ev, 12, centralSize);
  writeU32(ev, 16, offset);
  writeU16(ev, 20, 0);

  const total = offset + centralSize + eocd.length;
  const out = new Uint8Array(total);
  let cursor = 0;
  for (const part of localParts) {
    out.set(part, cursor);
    cursor += part.length;
  }
  for (const part of centralParts) {
    out.set(part, cursor);
    cursor += part.length;
  }
  out.set(eocd, cursor);
  return out;
}

/**
 * Extrai e verifica um ZIP (STORE) checando assinaturas, limites e CRC-32.
 */
export function parseZipStore(zipBytes, { maxMembers = 32, maxUncompressedBytes = 16 * 1024 * 1024 } = {}) {
  if (!(zipBytes instanceof Uint8Array) || zipBytes.length < 22) {
    throw new RangeError("Contêiner .ctrlab inválido ou truncado");
  }
  const view = new DataView(zipBytes.buffer, zipBytes.byteOffset, zipBytes.byteLength);
  // Localizar EOCD a partir do fim
  let eocdOff = -1;
  for (let off = zipBytes.length - 22; off >= Math.max(0, zipBytes.length - 65557); off--) {
    if (view.getUint32(off, true) === 0x06054b50) {
      eocdOff = off;
      break;
    }
  }
  if (eocdOff < 0) throw new RangeError("Assinatura EOCD ausente no contêiner .ctrlab");

  const totalEntries = view.getUint16(eocdOff + 10, true);
  const centralSize = view.getUint32(eocdOff + 12, true);
  const centralOff = view.getUint32(eocdOff + 16, true);
  if (totalEntries === 0 || totalEntries > maxMembers) {
    throw new RangeError(`Número de membros fora de [1, ${maxMembers}]: ${totalEntries}`);
  }
  if (centralOff + centralSize > eocdOff) {
    throw new RangeError("Diretório central fora dos limites do ZIP");
  }

  const files = Object.create(null);
  let cpos = centralOff;
  let totalUncompressed = 0;

  for (let i = 0; i < totalEntries; i++) {
    if (view.getUint32(cpos, true) !== 0x02014b50) {
      throw new RangeError("Cabeçalho de diretório central corrompido");
    }
    const method = view.getUint16(cpos + 10, true);
    if (method !== 0) {
      throw new RangeError(`Método de compressão ZIP não suportado neste leitor experimental: ${method}`);
    }
    const expectedCrc = view.getUint32(cpos + 16, true);
    const compSize = view.getUint32(cpos + 20, true);
    const uncompSize = view.getUint32(cpos + 24, true);
    const nameLen = view.getUint16(cpos + 28, true);
    const extraLen = view.getUint16(cpos + 30, true);
    const commentLen = view.getUint16(cpos + 32, true);
    const localOff = view.getUint32(cpos + 42, true);
    if (compSize !== uncompSize) throw new RangeError("Inconsistência de tamanho STORE");

    const name = decoder.decode(zipBytes.subarray(cpos + 46, cpos + 46 + nameLen));
    if (
      !name ||
      name.startsWith("/") ||
      name.endsWith("/") ||
      name.includes("\\") ||
      name.includes(":") ||
      name.includes("\0") ||
      name.split("/").some((seg) => seg === "" || seg === "." || seg === "..")
    ) {
      throw new RangeError(`Caminho inválido em membro ZIP: ${name}`);
    }
    if (Object.prototype.hasOwnProperty.call(files, name)) {
      throw new RangeError(`Membro ZIP duplicado: ${name}`);
    }

    totalUncompressed += uncompSize;
    if (totalUncompressed > maxUncompressedBytes) {
      throw new RangeError("Contêiner .ctrlab excede max_uncompressed_bytes");
    }

    if (view.getUint32(localOff, true) !== 0x04034b50) {
      throw new RangeError(`Cabeçalho local corrompido para ${name}`);
    }
    const lNameLen = view.getUint16(localOff + 26, true);
    const lExtraLen = view.getUint16(localOff + 28, true);
    const dataStart = localOff + 30 + lNameLen + lExtraLen;
    if (dataStart + uncompSize > centralOff) {
      throw new RangeError(`Payload truncado para ${name}`);
    }
    const data = zipBytes.slice(dataStart, dataStart + uncompSize);
    if (crc32(data) !== expectedCrc) {
      throw new RangeError(`Falha de CRC-32 no membro ${name}`);
    }
    files[name] = data;
    cpos += 46 + nameLen + extraLen + commentLen;
  }

  return files;
}

const SHA256_RE = /^[a-fA-F0-9]{64}$/;
const SCHEMA_VER_RE = /^1\.0\.\d+$/;
const isPlainObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

export function validateCtrlabManifest(manifest) {
  if (!isPlainObject(manifest)) throw new RangeError("Manifesto ausente ou não é objeto");
  const allowedKeys = new Set([
    "format",
    "schema_version",
    "app_version",
    "created_at",
    "modified_at",
    "project_id",
    "project_revision",
    "hashes",
    "capabilities",
    "contents",
    "provenance",
  ]);
  for (const k of Object.keys(manifest)) {
    if (!allowedKeys.has(k)) throw new RangeError(`Chave não permitida no manifesto: ${k}`);
  }
  if (manifest.format !== "ctrlab") throw new RangeError("manifest.format deve ser 'ctrlab'");
  if (typeof manifest.schema_version !== "string" || !SCHEMA_VER_RE.test(manifest.schema_version)) {
    throw new RangeError("manifest.schema_version inválido");
  }
  if (typeof manifest.app_version !== "string" || manifest.app_version.length < 1) {
    throw new RangeError("manifest.app_version inválido");
  }
  if (typeof manifest.created_at !== "string" || Number.isNaN(Date.parse(manifest.created_at))) {
    throw new RangeError("manifest.created_at inválido");
  }
  if (
    manifest.modified_at !== undefined &&
    (typeof manifest.modified_at !== "string" || Number.isNaN(Date.parse(manifest.modified_at)))
  ) {
    throw new RangeError("manifest.modified_at inválido");
  }
  if (typeof manifest.project_id !== "string" || manifest.project_id.length < 1) {
    throw new RangeError("manifest.project_id inválido");
  }
  if (!Number.isInteger(manifest.project_revision) || manifest.project_revision < 0) {
    throw new RangeError("manifest.project_revision inválido");
  }
  if (!isPlainObject(manifest.hashes)) {
    throw new RangeError("manifest.hashes inválido");
  }
  for (const [member, hash] of Object.entries(manifest.hashes)) {
    if (typeof hash !== "string" || !SHA256_RE.test(hash)) {
      throw new RangeError(`Hash SHA-256 inválido para ${member}`);
    }
  }
  if (!isPlainObject(manifest.capabilities)) {
    throw new RangeError("manifest.capabilities inválido");
  }
  if (
    !Array.isArray(manifest.capabilities.required_features) ||
    manifest.capabilities.required_features.some((f) => typeof f !== "string" || f.length < 1)
  ) {
    throw new RangeError("manifest.capabilities.required_features inválido");
  }
  if (
    manifest.capabilities.optional_features !== undefined &&
    (!Array.isArray(manifest.capabilities.optional_features) ||
      manifest.capabilities.optional_features.some((f) => typeof f !== "string" || f.length < 1))
  ) {
    throw new RangeError("manifest.capabilities.optional_features inválido");
  }
  if (
    manifest.capabilities.max_uncompressed_bytes !== undefined &&
    (!Number.isInteger(manifest.capabilities.max_uncompressed_bytes) ||
      manifest.capabilities.max_uncompressed_bytes < 1)
  ) {
    throw new RangeError("manifest.capabilities.max_uncompressed_bytes inválido");
  }
  if (
    manifest.capabilities.max_members !== undefined &&
    (!Number.isInteger(manifest.capabilities.max_members) || manifest.capabilities.max_members < 1)
  ) {
    throw new RangeError("manifest.capabilities.max_members inválido");
  }
  if (manifest.contents !== undefined && !isPlainObject(manifest.contents)) {
    throw new RangeError("manifest.contents inválido");
  }
  if (manifest.provenance !== undefined && !isPlainObject(manifest.provenance)) {
    throw new RangeError("manifest.provenance inválido");
  }
}

/**
 * Salva um arquivo congelado `epi-mono-archive/1` (+ críticos opcionais e metadados)
 * em um contêiner ZIP `.ctrlab` compatível com `ctrlab_manifest.schema.json` v1.0.0.
 */
export async function saveEpiArchiveToCtrlab({
  archive,
  criticsW = null,
  projectId = "epi-webgpu-preview",
  projectRevision = 1,
  appVersion = "2.0.0-preview.epi-n6",
  provenance = {},
}) {
  const archivePayload = serializeArchive(archive);
  const archiveBytes = encoder.encode(JSON.stringify(archivePayload, null, 2));
  const members = {
    "optimal_control/epi_mono_archive.json": archiveBytes,
  };
  const hashes = {
    "optimal_control/epi_mono_archive.json": await sha256Hex(archiveBytes),
  };

  if (criticsW) {
    const safeCritics = Array.from(criticsW, (v) => {
      if (!Number.isFinite(v)) throw new RangeError("Peso de crítico não finito ao salvar .ctrlab");
      return v;
    });
    const criticsBytes = encoder.encode(
      JSON.stringify({
        schema: "epi-mono-critics-fp32/1",
        actorCount: archive.actorCount,
        B: archive.basis.B,
        w: safeCritics,
      })
    );
    members["optimal_control/epi_mono_critics.json"] = criticsBytes;
    hashes["optimal_control/epi_mono_critics.json"] = await sha256Hex(criticsBytes);
  }

  const nowIso = new Date().toISOString();
  const manifest = {
    format: "ctrlab",
    schema_version: "1.0.0",
    app_version: appVersion,
    created_at: nowIso,
    modified_at: nowIso,
    project_id: projectId,
    project_revision: projectRevision,
    hashes,
    capabilities: {
      required_features: ["epi_mono_archive_experimental_v1"],
      optional_features: criticsW ? ["epi_mono_critics_fp32_v1"] : [],
      max_uncompressed_bytes: 16 * 1024 * 1024,
      max_members: 32,
    },
    contents: {
      optimal_control_epi_archive: "optimal_control/epi_mono_archive.json",
      ...(criticsW ? { optimal_control_epi_critics: "optimal_control/epi_mono_critics.json" } : {}),
    },
    provenance: {
      ...provenance,
      archive_schema: ARCHIVE_SCHEMA,
      production_enabled: false,
    },
  };
  validateCtrlabManifest(manifest);

  const manifestBytes = encoder.encode(JSON.stringify(manifest, null, 2));
  members["manifest.json"] = manifestBytes;
  const zipBytes = buildZipStore(members);
  return { zipBytes, manifest, zipSha256: await sha256Hex(zipBytes) };
}

/**
 * Reabre e valida integralmente um contêiner `.ctrlab` (ZIP -> manifesto -> SHA-256 1-para-1 -> archive).
 */
export async function loadEpiArchiveFromCtrlab(zipBytes) {
  const files = parseZipStore(zipBytes);
  if (!files["manifest.json"]) {
    throw new RangeError("Contêiner .ctrlab sem manifest.json");
  }
  const manifest = JSON.parse(decoder.decode(files["manifest.json"]));
  validateCtrlabManifest(manifest);

  // Cobertura 1-para-1 obrigatória entre manifest.hashes e todos os membros não-manifesto do ZIP
  const payloadMembers = Object.keys(files).filter((k) => k !== "manifest.json").sort();
  const hashedMembers = Object.keys(manifest.hashes).sort();
  if (
    payloadMembers.length === 0 ||
    payloadMembers.length !== hashedMembers.length ||
    payloadMembers.some((m, idx) => m !== hashedMembers[idx])
  ) {
    throw new RangeError("manifest.hashes deve cobrir exatamente todos os membros de dados do ZIP");
  }

  for (const member of payloadMembers) {
    const expectedHash = manifest.hashes[member];
    const actualHash = await sha256Hex(files[member]);
    if (actualHash !== expectedHash) {
      throw new RangeError(`Hash SHA-256 divergente para ${member}`);
    }
  }

  const archivePath = manifest.contents?.optimal_control_epi_archive || "optimal_control/epi_mono_archive.json";
  if (!Object.prototype.hasOwnProperty.call(manifest.hashes, archivePath) || !files[archivePath]) {
    throw new RangeError(`Arquivo EPI ausente ou sem hash no .ctrlab: ${archivePath}`);
  }
  const archiveJson = JSON.parse(decoder.decode(files[archivePath]));
  const archive = deserializeArchive(archiveJson);

  let criticsW = null;
  const criticsPath = manifest.contents?.optimal_control_epi_critics;
  if (criticsPath !== undefined) {
    if (
      typeof criticsPath !== "string" ||
      !Object.prototype.hasOwnProperty.call(manifest.hashes, criticsPath) ||
      !files[criticsPath]
    ) {
      throw new RangeError(`Membro de críticos declarado ausente ou sem hash: ${criticsPath}`);
    }
    const critObj = JSON.parse(decoder.decode(files[criticsPath]));
    if (!Array.isArray(critObj.w) || critObj.w.length !== archive.actorCount * archive.basis.B) {
      throw new RangeError("Dimensão inválida de epi_mono_critics.json");
    }
    for (let i = 0; i < critObj.w.length; i++) {
      if (typeof critObj.w[i] !== "number" || !Number.isFinite(critObj.w[i])) {
        throw new RangeError(`Crítico não finito em [${i}]`);
      }
    }
    criticsW = Float32Array.from(critObj.w);
  }

  return { manifest, archive, criticsW };
}
