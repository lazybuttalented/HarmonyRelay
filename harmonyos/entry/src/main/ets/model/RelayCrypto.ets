import { cryptoFramework } from '@kit.CryptoArchitectureKit';
import { fileIo } from '@kit.CoreFileKit';
import { util } from '@kit.ArkTS';

const STREAM_MAGIC: string = 'HRENC1';
const STREAM_MAGIC_BYTES: Uint8Array = new Uint8Array([72, 82, 69, 78, 67, 49]); // "HRENC1"
const JSON_AAD_BYTES: Uint8Array = new Uint8Array([72, 82, 74, 83, 79, 78, 49]); // "HRJSON1"
const FILE_CHUNK_SIZE: number = 1024 * 1024; // 1 MB
const GCM_TAG_LEN: number = 16;

export interface EncryptedJsonEnvelope {
  v: number;
  alg: string;
  iv: string;
  ct: string;
}

const textEncoder = new util.TextEncoder();
const textDecoder = util.TextDecoder.create('utf-8');
const base64Helper = new util.Base64Helper();

function concatBytes(a: Uint8Array, b: Uint8Array): Uint8Array {
  const out = new Uint8Array(a.length + b.length);
  out.set(a, 0);
  out.set(b, a.length);
  return out;
}

function uint32ToBe(val: number): Uint8Array {
  const out = new Uint8Array(4);
  out[0] = (val >>> 24) & 0xff;
  out[1] = (val >>> 16) & 0xff;
  out[2] = (val >>> 8) & 0xff;
  out[3] = val & 0xff;
  return out;
}

function beToUint32(bytes: Uint8Array, offset: number = 0): number {
  return (
    ((bytes[offset] << 24) >>> 0) |
    ((bytes[offset + 1] << 16) >>> 0) |
    ((bytes[offset + 2] << 8) >>> 0) |
    (bytes[offset + 3] >>> 0)
  ) >>> 0;
}

function bytesToHex(bytes: Uint8Array): string {
  let hex = '';
  for (let i = 0; i < bytes.length; i++) {
    hex += bytes[i].toString(16).padStart(2, '0');
  }
  return hex;
}

async function randomBytes(length: number): Promise<Uint8Array> {
  const rand = cryptoFramework.createRandom();
  const blob = await rand.generateRandom(length);
  return blob.data;
}

export async function sha256Bytes(input: Uint8Array): Promise<Uint8Array> {
  const md = cryptoFramework.createMd('SHA256');
  await md.update({ data: input });
  const digest = await md.digest();
  return digest.data;
}

export async function computeTokenFingerprint(token: string): Promise<string> {
  const clean = token.trim();
  if (!clean) {
    return '';
  }
  const digest = await sha256Bytes(textEncoder.encodeInto(`hr-fp:${clean}`));
  return bytesToHex(digest).substring(0, 16);
}

export async function computeKeyFingerprint(encodedKey: string): Promise<string> {
  const clean = encodedKey.trim();
  if (!clean) {
    return '';
  }
  const digest = await sha256Bytes(textEncoder.encodeInto(`hr-kfp:${clean}`));
  return bytesToHex(digest).substring(0, 12);
}

export async function deriveTokenKey(token: string): Promise<Uint8Array> {
  const clean = token.trim();
  return await sha256Bytes(textEncoder.encodeInto(`hr-e2ee-v1:${clean}`));
}

export function decodeE2eeKey(encoded: string): Uint8Array | null {
  const clean = encoded.trim();
  if (!clean) {
    return null;
  }
  try {
    let std = clean.replace(/-/g, '+').replace(/_/g, '/');
    const pad = (4 - (std.length % 4)) % 4;
    if (pad > 0) {
      std += '='.repeat(pad);
    }
    const decoded = base64Helper.decodeSync(std);
    if (decoded.length === 32) {
      return decoded;
    }
    return null;
  } catch (_e) {
    return null;
  }
}

async function createAesKey(keyBytes: Uint8Array): Promise<cryptoFramework.SymKey> {
  const gen = cryptoFramework.createSymKeyGenerator('AES256');
  return await gen.convertKey({ data: keyBytes });
}

async function gcmEncrypt(
  plain: Uint8Array,
  keyBytes: Uint8Array,
  iv: Uint8Array,
  aad: Uint8Array
): Promise<Uint8Array> {
  const symKey = await createAesKey(keyBytes);
  const cipher = cryptoFramework.createCipher('AES256|GCM|NoPadding');
  const params: cryptoFramework.GcmParamsSpec = {
    iv: { data: iv },
    aad: { data: aad },
    authTag: { data: new Uint8Array(GCM_TAG_LEN) },
    algName: 'GcmParamsSpec'
  };
  await cipher.init(cryptoFramework.CryptoMode.ENCRYPT_MODE, symKey, params);
  const part = await cipher.update({ data: plain });
  const tag = await cipher.doFinal(null);
  const ctBytes = part && part.data ? part.data : new Uint8Array(0);
  const tagBytes = tag && tag.data ? tag.data : new Uint8Array(0);
  return concatBytes(ctBytes, tagBytes);
}

async function gcmDecrypt(
  ctWithTag: Uint8Array,
  keyBytes: Uint8Array,
  iv: Uint8Array,
  aad: Uint8Array
): Promise<Uint8Array> {
  if (ctWithTag.length < GCM_TAG_LEN) {
    throw new Error('Ciphertext shorter than GCM tag');
  }
  const ctOnly = ctWithTag.slice(0, ctWithTag.length - GCM_TAG_LEN);
  const tagBytes = ctWithTag.slice(ctWithTag.length - GCM_TAG_LEN);

  const symKey = await createAesKey(keyBytes);
  const cipher = cryptoFramework.createCipher('AES256|GCM|NoPadding');
  const params: cryptoFramework.GcmParamsSpec = {
    iv: { data: iv },
    aad: { data: aad },
    authTag: { data: tagBytes },
    algName: 'GcmParamsSpec'
  };
  await cipher.init(cryptoFramework.CryptoMode.DECRYPT_MODE, symKey, params);
  const part = ctOnly.length > 0 ? await cipher.update({ data: ctOnly }) : null;
  const tail = await cipher.doFinal(null);
  const p1 = part && part.data ? part.data : new Uint8Array(0);
  const p2 = tail && tail.data ? tail.data : new Uint8Array(0);
  return concatBytes(p1, p2);
}

export async function encryptJsonString(plainJson: string, keyBytes: Uint8Array): Promise<string> {
  const iv = await randomBytes(12);
  const plainBytes = textEncoder.encodeInto(plainJson);
  const ctWithTag = await gcmEncrypt(plainBytes, keyBytes, iv, JSON_AAD_BYTES);
  const env: EncryptedJsonEnvelope = {
    v: 1,
    alg: 'AES-256-GCM',
    iv: base64Helper.encodeToStringSync(iv),
    ct: base64Helper.encodeToStringSync(ctWithTag)
  };
  return JSON.stringify(env);
}

export async function decryptJsonString(envelopeJson: string, keyBytes: Uint8Array): Promise<string> {
  const env = JSON.parse(envelopeJson) as EncryptedJsonEnvelope;
  if (!env || env.v !== 1 || !env.iv || !env.ct) {
    throw new Error('Invalid encrypted JSON envelope');
  }
  const iv = base64Helper.decodeSync(env.iv);
  const ctWithTag = base64Helper.decodeSync(env.ct);
  const plain = await gcmDecrypt(ctWithTag, keyBytes, iv, JSON_AAD_BYTES);
  return textDecoder.decodeToString(plain);
}

function chunkNonce(baseIv: Uint8Array, idx: number): Uint8Array {
  const out = new Uint8Array(12);
  out.set(baseIv.slice(0, 8), 0);
  const tail = (beToUint32(baseIv, 8) ^ (idx >>> 0)) >>> 0;
  out.set(uint32ToBe(tail), 8);
  return out;
}

function chunkAad(idx: number): Uint8Array {
  return concatBytes(STREAM_MAGIC_BYTES, uint32ToBe(idx));
}

export async function encryptFileToTemp(
  srcFd: number,
  totalSize: number,
  outPath: string,
  keyBytes: Uint8Array
): Promise<void> {
  const baseIv = await randomBytes(12);
  const outFile = fileIo.openSync(
    outPath,
    fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE | fileIo.OpenMode.TRUNC
  );
  try {
    const header = concatBytes(concatBytes(STREAM_MAGIC_BYTES, baseIv), uint32ToBe(FILE_CHUNK_SIZE));
    fileIo.writeSync(outFile.fd, header.buffer);

    const chunkBuf = new ArrayBuffer(Math.min(FILE_CHUNK_SIZE, Math.max(1, totalSize)));
    let offset = 0;
    let idx = 0;
    while (offset < totalSize) {
      const toRead = Math.min(chunkBuf.byteLength, totalSize - offset);
      const readLen = fileIo.readSync(srcFd, chunkBuf, { offset: offset, length: toRead });
      if (readLen <= 0) {
        break;
      }
      const plain = new Uint8Array(chunkBuf, 0, readLen);
      const ct = await gcmEncrypt(plain, keyBytes, chunkNonce(baseIv, idx), chunkAad(idx));
      const frame = concatBytes(uint32ToBe(ct.length), ct);
      fileIo.writeSync(outFile.fd, frame.buffer);
      offset += readLen;
      idx++;
    }

    // EOF sentinel frame
    fileIo.writeSync(outFile.fd, uint32ToBe(0).buffer);
  } finally {
    fileIo.closeSync(outFile);
  }
}

function readExact(fd: number, offset: number, length: number): Uint8Array | null {
  const buf = new ArrayBuffer(length);
  let got = 0;
  while (got < length) {
    const slice = new ArrayBuffer(length - got);
    const n = fileIo.readSync(fd, slice, { offset: offset + got, length: length - got });
    if (n <= 0) {
      return null;
    }
    new Uint8Array(buf, got, n).set(new Uint8Array(slice, 0, n));
    got += n;
  }
  return new Uint8Array(buf);
}

export async function decryptEncryptedFile(
  encPath: string,
  outPath: string,
  keyBytes: Uint8Array
): Promise<boolean> {
  let inFile: fileIo.File | null = null;
  let outFile: fileIo.File | null = null;
  try {
    inFile = fileIo.openSync(encPath, fileIo.OpenMode.READ_ONLY);
    const header = readExact(inFile.fd, 0, 22);
    if (!header) {
      return false;
    }
    const magic = textDecoder.decodeToString(header.slice(0, 6));
    if (magic !== STREAM_MAGIC) {
      return false;
    }
    const baseIv = header.slice(6, 18);
    const declaredChunk = beToUint32(header, 18);
    if (declaredChunk === 0 || declaredChunk > 8 * 1024 * 1024) {
      return false;
    }

    outFile = fileIo.openSync(
      outPath,
      fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE | fileIo.OpenMode.TRUNC
    );

    let pos = 22;
    let idx = 0;
    while (true) {
      const lenBytes = readExact(inFile.fd, pos, 4);
      if (!lenBytes) {
        return false;
      }
      pos += 4;
      const frameLen = beToUint32(lenBytes, 0);
      if (frameLen === 0) {
        break;
      }
      if (frameLen < GCM_TAG_LEN || frameLen > declaredChunk + GCM_TAG_LEN) {
        return false;
      }
      const ct = readExact(inFile.fd, pos, frameLen);
      if (!ct) {
        return false;
      }
      pos += frameLen;
      const plain = await gcmDecrypt(ct, keyBytes, chunkNonce(baseIv, idx), chunkAad(idx));
      if (plain.length > 0) {
        fileIo.writeSync(outFile.fd, plain.buffer);
      }
      idx++;
    }
    return true;
  } catch (_e) {
    return false;
  } finally {
    if (outFile) {
      try {
        fileIo.closeSync(outFile);
      } catch (_err) {
      }
    }
    if (inFile) {
      try {
        fileIo.closeSync(inFile);
      } catch (_err) {
      }
    }
  }
}
