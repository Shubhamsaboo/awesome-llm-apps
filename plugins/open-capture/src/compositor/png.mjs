/**
 * Pure-JS PNG encoder & decoder built strictly on Node.js `node:zlib`.
 * Supports 8-bit (and 16-bit downsampled, plus 1/2/4-bit indexed/grayscale)
 * RGB, RGBA, Grayscale, Grayscale+Alpha, and Indexed (PLTE+tRNS) PNGs,
 * all 5 PNG scanline filters (None, Sub, Up, Average, Paeth), and Adam7 interlacing.
 */

import { deflateSync, inflateSync } from 'node:zlib';

const PNG_SIGNATURE = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
const MAX_PNG_DIMENSION = 16384;
const MAX_PNG_PIXELS = 67_108_864;

const ALLOWED_BIT_DEPTHS = Object.freeze({
  0: [1, 2, 4, 8, 16],
  2: [8, 16],
  3: [1, 2, 4, 8],
  4: [8, 16],
  6: [8, 16],
});

function downsample16To8(v16) {
  return (v16 * 255 + 32895) >> 16;
}

// Precomputed IEEE 802.3 CRC-32 table
const CRC_TABLE = new Uint32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) {
    c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  CRC_TABLE[n] = c >>> 0;
}

function crc32(buf, start = 0, end = buf.length) {
  let c = 0xffffffff;
  for (let i = start; i < end; i++) {
    c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function paethPredictor(a, b, c) {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  if (pb <= pc) return b;
  return c;
}

function readU32BE(buf, offset) {
  return (
    ((buf[offset] << 24) |
      (buf[offset + 1] << 16) |
      (buf[offset + 2] << 8) |
      buf[offset + 3]) >>>
    0
  );
}

function writeU32BE(buf, offset, value) {
  buf[offset] = (value >>> 24) & 0xff;
  buf[offset + 1] = (value >>> 16) & 0xff;
  buf[offset + 2] = (value >>> 8) & 0xff;
  buf[offset + 3] = value & 0xff;
}

function makeChunk(type, data) {
  const dataLen = data.length;
  const chunk = Buffer.allocUnsafe(12 + dataLen);
  writeU32BE(chunk, 0, dataLen);
  chunk[4] = type.charCodeAt(0);
  chunk[5] = type.charCodeAt(1);
  chunk[6] = type.charCodeAt(2);
  chunk[7] = type.charCodeAt(3);
  if (dataLen > 0) {
    chunk.set(data, 8);
  }
  const crc = crc32(chunk, 4, 8 + dataLen);
  writeU32BE(chunk, 8 + dataLen, crc);
  return chunk;
}

function samplesPerPixel(colorType) {
  switch (colorType) {
    case 0: // Grayscale
      return 1;
    case 2: // Truecolor (RGB)
      return 3;
    case 3: // Indexed-color (PLTE)
      return 1;
    case 4: // Grayscale + Alpha
      return 2;
    case 6: // Truecolor + Alpha (RGBA)
      return 4;
    default:
      throw new Error(`Unsupported PNG color type: ${colorType}`);
  }
}

function unfilterPass(inflated, offsetRef, passW, passH, bitDepth, colorType) {
  const spp = samplesPerPixel(colorType);
  const bitsPerPixel = spp * bitDepth;
  const bpp = Math.max(1, Math.ceil(bitsPerPixel / 8));
  const rowBytes = Math.ceil((passW * bitsPerPixel) / 8);

  const raw = new Uint8Array(passH * rowBytes);
  let prevRowOffset = -1;

  for (let y = 0; y < passH; y++) {
    const filterType = inflated[offsetRef.pos++];
    if (filterType === undefined) {
      throw new Error('Unexpected end of PNG scanline data');
    }
    const rowStart = y * rowBytes;
    const srcStart = offsetRef.pos;
    if (srcStart + rowBytes > inflated.length) {
      throw new Error('Truncated PNG scanline data');
    }
    offsetRef.pos += rowBytes;

    switch (filterType) {
      case 0: // None
        raw.set(inflated.subarray(srcStart, srcStart + rowBytes), rowStart);
        break;
      case 1: // Sub
        for (let i = 0; i < rowBytes; i++) {
          const left = i >= bpp ? raw[rowStart + i - bpp] : 0;
          raw[rowStart + i] = (inflated[srcStart + i] + left) & 0xff;
        }
        break;
      case 2: // Up
        for (let i = 0; i < rowBytes; i++) {
          const up = prevRowOffset >= 0 ? raw[prevRowOffset + i] : 0;
          raw[rowStart + i] = (inflated[srcStart + i] + up) & 0xff;
        }
        break;
      case 3: // Average
        for (let i = 0; i < rowBytes; i++) {
          const left = i >= bpp ? raw[rowStart + i - bpp] : 0;
          const up = prevRowOffset >= 0 ? raw[prevRowOffset + i] : 0;
          raw[rowStart + i] = (inflated[srcStart + i] + ((left + up) >>> 1)) & 0xff;
        }
        break;
      case 4: // Paeth
        for (let i = 0; i < rowBytes; i++) {
          const left = i >= bpp ? raw[rowStart + i - bpp] : 0;
          const up = prevRowOffset >= 0 ? raw[prevRowOffset + i] : 0;
          const upLeft = prevRowOffset >= 0 && i >= bpp ? raw[prevRowOffset + i - bpp] : 0;
          raw[rowStart + i] =
            (inflated[srcStart + i] + paethPredictor(left, up, upLeft)) & 0xff;
        }
        break;
      default:
        throw new Error(`Unsupported PNG scanline filter type: ${filterType}`);
    }
    prevRowOffset = rowStart;
  }

  return { raw, rowBytes };
}

function readSubByteSample(raw, rowStart, x, bitDepth) {
  const pixelsPerByte = 8 / bitDepth;
  const byteIndex = rowStart + Math.floor(x / pixelsPerByte);
  const shift = 8 - bitDepth - (x % pixelsPerByte) * bitDepth;
  const mask = (1 << bitDepth) - 1;
  return (raw[byteIndex] >>> shift) & mask;
}

function writePassToRgba(
  raw,
  rowBytes,
  passW,
  passH,
  bitDepth,
  colorType,
  palette,
  trns,
  rgba,
  fullW,
  startX,
  stepX,
  startY,
  stepY
) {
  const maxVal = (1 << bitDepth) - 1;

  for (let py = 0; py < passH; py++) {
    const rowStart = py * rowBytes;
    const dstY = startY + py * stepY;
    for (let px = 0; px < passW; px++) {
      const dstX = startX + px * stepX;
      const outIdx = (dstY * fullW + dstX) * 4;

      if (colorType === 6) {
        // RGBA
        if (bitDepth === 8) {
          const i = rowStart + px * 4;
          rgba[outIdx] = raw[i];
          rgba[outIdx + 1] = raw[i + 1];
          rgba[outIdx + 2] = raw[i + 2];
          rgba[outIdx + 3] = raw[i + 3];
        } else {
          // 16-bit -> exact / 257 rounding
          const i = rowStart + px * 8;
          rgba[outIdx] = downsample16To8((raw[i] << 8) | raw[i + 1]);
          rgba[outIdx + 1] = downsample16To8((raw[i + 2] << 8) | raw[i + 3]);
          rgba[outIdx + 2] = downsample16To8((raw[i + 4] << 8) | raw[i + 5]);
          rgba[outIdx + 3] = downsample16To8((raw[i + 6] << 8) | raw[i + 7]);
        }
      } else if (colorType === 2) {
        // RGB
        let r, g, b;
        let a = 255;
        if (bitDepth === 8) {
          const i = rowStart + px * 3;
          r = raw[i];
          g = raw[i + 1];
          b = raw[i + 2];
          if (trns && trns.length >= 6) {
            const tr = ((trns[0] << 8) | trns[1]) & 0xff;
            const tg = ((trns[2] << 8) | trns[3]) & 0xff;
            const tb = ((trns[4] << 8) | trns[5]) & 0xff;
            if (r === tr && g === tg && b === tb) a = 0;
          }
        } else {
          const i = rowStart + px * 6;
          const r16 = (raw[i] << 8) | raw[i + 1];
          const g16 = (raw[i + 2] << 8) | raw[i + 3];
          const b16 = (raw[i + 4] << 8) | raw[i + 5];
          r = downsample16To8(r16);
          g = downsample16To8(g16);
          b = downsample16To8(b16);
          if (trns && trns.length >= 6) {
            const tr = (trns[0] << 8) | trns[1];
            const tg = (trns[2] << 8) | trns[3];
            const tb = (trns[4] << 8) | trns[5];
            if (r16 === tr && g16 === tg && b16 === tb) a = 0;
          }
        }
        rgba[outIdx] = r;
        rgba[outIdx + 1] = g;
        rgba[outIdx + 2] = b;
        rgba[outIdx + 3] = a;
      } else if (colorType === 0) {
        // Grayscale
        let gray;
        let rawSample;
        if (bitDepth < 8) {
          rawSample = readSubByteSample(raw, rowStart, px, bitDepth);
          gray = Math.round((rawSample * 255) / maxVal);
        } else if (bitDepth === 8) {
          rawSample = raw[rowStart + px];
          gray = rawSample;
        } else {
          const i = rowStart + px * 2;
          rawSample = (raw[i] << 8) | raw[i + 1];
          gray = downsample16To8(rawSample);
        }
        let a = 255;
        if (trns && trns.length >= 2) {
          const rawTrns = (trns[0] << 8) | trns[1];
          const tGray = bitDepth < 16 ? rawTrns & ((1 << bitDepth) - 1) : rawTrns;
          if (rawSample === tGray) a = 0;
        }
        rgba[outIdx] = gray;
        rgba[outIdx + 1] = gray;
        rgba[outIdx + 2] = gray;
        rgba[outIdx + 3] = a;
      } else if (colorType === 4) {
        // Grayscale + Alpha
        if (bitDepth === 8) {
          const i = rowStart + px * 2;
          const g = raw[i];
          rgba[outIdx] = g;
          rgba[outIdx + 1] = g;
          rgba[outIdx + 2] = g;
          rgba[outIdx + 3] = raw[i + 1];
        } else {
          const i = rowStart + px * 4;
          const g = downsample16To8((raw[i] << 8) | raw[i + 1]);
          rgba[outIdx] = g;
          rgba[outIdx + 1] = g;
          rgba[outIdx + 2] = g;
          rgba[outIdx + 3] = downsample16To8((raw[i + 2] << 8) | raw[i + 3]);
        }
      } else if (colorType === 3) {
        // Indexed palette
        const idx =
          bitDepth < 8
            ? readSubByteSample(raw, rowStart, px, bitDepth)
            : raw[rowStart + px];
        if (!palette || idx * 3 + 2 >= palette.length) {
          throw new Error(`PNG palette index ${idx} out of range`);
        }
        rgba[outIdx] = palette[idx * 3];
        rgba[outIdx + 1] = palette[idx * 3 + 1];
        rgba[outIdx + 2] = palette[idx * 3 + 2];
        rgba[outIdx + 3] = trns && idx < trns.length ? trns[idx] : 255;
      }
    }
  }
}

const ADAM7_PASSES = [
  { startX: 0, stepX: 8, startY: 0, stepY: 8 },
  { startX: 4, stepX: 8, startY: 0, stepY: 8 },
  { startX: 0, stepX: 4, startY: 4, stepY: 8 },
  { startX: 2, stepX: 4, startY: 0, stepY: 4 },
  { startX: 0, stepX: 2, startY: 2, stepY: 4 },
  { startX: 1, stepX: 2, startY: 0, stepY: 2 },
  { startX: 0, stepX: 1, startY: 1, stepY: 2 },
];

/**
 * Decode a PNG buffer into an 8-bit RGBA Uint8Array.
 *
 * @param {Uint8Array | Buffer} input
 * @returns {{ width: number, height: number, rgba: Uint8Array, bitDepth: number, colorType: number }}
 */
export function decodePng(input) {
  const buf = input instanceof Uint8Array ? input : new Uint8Array(input);
  if (buf.length < 8) {
    throw new Error('Invalid PNG: buffer too short');
  }
  for (let i = 0; i < 8; i++) {
    if (buf[i] !== PNG_SIGNATURE[i]) {
      throw new Error('Invalid PNG: bad signature');
    }
  }
  if (buf.length < 33) {
    throw new Error('Invalid PNG: buffer too short');
  }

  let width = 0;
  let height = 0;
  let bitDepth = 0;
  let colorType = 0;
  let interlace = 0;
  let seenIhdr = false;
  let seenIend = false;
  let palette = null;
  let trns = null;
  const idatChunks = [];

  let offset = 8;
  while (offset + 12 <= buf.length) {
    const length = readU32BE(buf, offset);
    const type = String.fromCharCode(
      buf[offset + 4],
      buf[offset + 5],
      buf[offset + 6],
      buf[offset + 7]
    );
    const dataStart = offset + 8;
    const dataEnd = dataStart + length;
    if (dataEnd + 4 > buf.length) {
      throw new Error(`Invalid PNG: chunk ${type} extends past end of buffer`);
    }

    const expectedCrc = readU32BE(buf, dataEnd);
    const actualCrc = crc32(buf, offset + 4, dataEnd);
    if (actualCrc !== expectedCrc) {
      throw new Error(`Invalid PNG: CRC mismatch in ${type} chunk`);
    }

    if (!seenIhdr && type !== 'IHDR') {
      throw new Error(`Invalid PNG: first chunk must be IHDR, got ${type}`);
    }

    if (type === 'IHDR') {
      if (seenIhdr || offset !== 8) {
        throw new Error('Invalid PNG: duplicate or misplaced IHDR chunk');
      }
      if (length !== 13) {
        throw new Error(`Invalid PNG: IHDR length must be 13, got ${length}`);
      }
      width = readU32BE(buf, dataStart);
      height = readU32BE(buf, dataStart + 4);
      bitDepth = buf[dataStart + 8];
      colorType = buf[dataStart + 9];
      const compression = buf[dataStart + 10];
      const filterMethod = buf[dataStart + 11];
      interlace = buf[dataStart + 12];

      if (
        width < 1 ||
        height < 1 ||
        width > MAX_PNG_DIMENSION ||
        height > MAX_PNG_DIMENSION ||
        width * height > MAX_PNG_PIXELS
      ) {
        throw new Error(
          `Invalid PNG: dimensions ${width}x${height} out of allowed bounds (max ${MAX_PNG_DIMENSION}x${MAX_PNG_DIMENSION}, ${MAX_PNG_PIXELS} pixels)`
        );
      }
      if (compression !== 0 || filterMethod !== 0) {
        throw new Error(
          `Invalid PNG: unsupported compression (${compression}) or filter method (${filterMethod})`
        );
      }
      if (interlace !== 0 && interlace !== 1) {
        throw new Error(`Invalid PNG: unsupported interlace method: ${interlace}`);
      }
      if (
        !Object.hasOwn(ALLOWED_BIT_DEPTHS, colorType) ||
        !ALLOWED_BIT_DEPTHS[colorType].includes(bitDepth)
      ) {
        throw new Error(
          `Invalid PNG: unsupported colorType (${colorType}) and bitDepth (${bitDepth}) pair`
        );
      }
      seenIhdr = true;
    } else if (type === 'PLTE') {
      palette = buf.subarray(dataStart, dataEnd);
    } else if (type === 'tRNS') {
      trns = buf.subarray(dataStart, dataEnd);
    } else if (type === 'IDAT') {
      idatChunks.push(buf.subarray(dataStart, dataEnd));
    } else if (type === 'IEND') {
      if (length !== 0) {
        throw new Error(`Invalid PNG: IEND length must be 0, got ${length}`);
      }
      seenIend = true;
      break;
    }

    offset = dataEnd + 4;
  }

  if (!seenIhdr) {
    throw new Error('Invalid PNG: missing IHDR chunk');
  }
  if (!seenIend) {
    throw new Error('Invalid PNG: missing IEND chunk');
  }
  if (colorType === 3) {
    if (!palette || palette.length < 3 || palette.length % 3 !== 0 || palette.length > 768) {
      throw new Error('Invalid PNG: indexed-color PNG requires a valid PLTE chunk');
    }
  }
  if (idatChunks.length === 0) {
    throw new Error('Invalid PNG: missing IDAT chunk');
  }

  const spp = samplesPerPixel(colorType);
  const bitsPerPixel = spp * bitDepth;
  let expectedInflatedBytes = 0;
  if (interlace === 0) {
    const rowBytes = Math.ceil((width * bitsPerPixel) / 8);
    expectedInflatedBytes = height * (1 + rowBytes);
  } else {
    for (const pass of ADAM7_PASSES) {
      const passW = Math.floor((width - pass.startX + pass.stepX - 1) / pass.stepX);
      const passH = Math.floor((height - pass.startY + pass.stepY - 1) / pass.stepY);
      if (passW <= 0 || passH <= 0) continue;
      const rowBytes = Math.ceil((passW * bitsPerPixel) / 8);
      expectedInflatedBytes += passH * (1 + rowBytes);
    }
  }

  const compressed =
    idatChunks.length === 1 ? idatChunks[0] : Buffer.concat(idatChunks);
  let inflated;
  try {
    inflated = inflateSync(compressed, { maxOutputLength: expectedInflatedBytes });
  } catch (err) {
    if (
      err &&
      (err.code === 'ERR_BUFFER_TOO_LARGE' ||
        /Cannot create a Buffer larger than|maxOutputLength/i.test(String(err.message)))
    ) {
      throw new Error(
        `Invalid PNG: decompressed IDAT exceeds expected size (${expectedInflatedBytes} bytes)`
      );
    }
    throw new Error(`Invalid PNG: corrupted IDAT stream (${err?.message || err})`);
  }
  if (inflated.length !== expectedInflatedBytes) {
    throw new Error(
      `Invalid PNG: decompressed IDAT length (${inflated.length}) does not match expected size (${expectedInflatedBytes})`
    );
  }
  const rgba = new Uint8Array(width * height * 4);
  const offsetRef = { pos: 0 };

  if (interlace === 0) {
    const { raw, rowBytes } = unfilterPass(
      inflated,
      offsetRef,
      width,
      height,
      bitDepth,
      colorType
    );
    writePassToRgba(
      raw,
      rowBytes,
      width,
      height,
      bitDepth,
      colorType,
      palette,
      trns,
      rgba,
      width,
      0,
      1,
      0,
      1
    );
  } else {
    for (const pass of ADAM7_PASSES) {
      const passW = Math.floor((width - pass.startX + pass.stepX - 1) / pass.stepX);
      const passH = Math.floor((height - pass.startY + pass.stepY - 1) / pass.stepY);
      if (passW <= 0 || passH <= 0) continue;
      const { raw, rowBytes } = unfilterPass(
        inflated,
        offsetRef,
        passW,
        passH,
        bitDepth,
        colorType
      );
      writePassToRgba(
        raw,
        rowBytes,
        passW,
        passH,
        bitDepth,
        colorType,
        palette,
        trns,
        rgba,
        width,
        pass.startX,
        pass.stepX,
        pass.startY,
        pass.stepY
      );
    }
  }

  return { width, height, rgba, bitDepth, colorType };
}

const FILTER_NAME_TO_ID = {
  none: 0,
  sub: 1,
  up: 2,
  average: 3,
  paeth: 4,
};

function filterRow(src, rowStart, prevRowStart, rowBytes, bpp, filterId, out, outStart) {
  out[outStart] = filterId;
  const dst = outStart + 1;
  switch (filterId) {
    case 0: // None
      out.set(src.subarray(rowStart, rowStart + rowBytes), dst);
      break;
    case 1: // Sub
      for (let i = 0; i < rowBytes; i++) {
        const left = i >= bpp ? src[rowStart + i - bpp] : 0;
        out[dst + i] = (src[rowStart + i] - left) & 0xff;
      }
      break;
    case 2: // Up
      for (let i = 0; i < rowBytes; i++) {
        const up = prevRowStart >= 0 ? src[prevRowStart + i] : 0;
        out[dst + i] = (src[rowStart + i] - up) & 0xff;
      }
      break;
    case 3: // Average
      for (let i = 0; i < rowBytes; i++) {
        const left = i >= bpp ? src[rowStart + i - bpp] : 0;
        const up = prevRowStart >= 0 ? src[prevRowStart + i] : 0;
        out[dst + i] = (src[rowStart + i] - ((left + up) >>> 1)) & 0xff;
      }
      break;
    case 4: // Paeth
      for (let i = 0; i < rowBytes; i++) {
        const left = i >= bpp ? src[rowStart + i - bpp] : 0;
        const up = prevRowStart >= 0 ? src[prevRowStart + i] : 0;
        const upLeft = prevRowStart >= 0 && i >= bpp ? src[prevRowStart + i - bpp] : 0;
        out[dst + i] = (src[rowStart + i] - paethPredictor(left, up, upLeft)) & 0xff;
      }
      break;
  }
}

function scoreFilteredRow(buf, start, len) {
  let score = 0;
  for (let i = 0; i < len; i++) {
    const v = buf[start + i];
    score += v < 128 ? v : 256 - v;
  }
  return score;
}

/**
 * Encode an 8-bit RGBA (or RGB) pixel buffer into a valid PNG Buffer.
 *
 * @param {Uint8Array | Buffer} pixels
 * @param {number} width
 * @param {number} height
 * @param {{ channels?: 3 | 4, filter?: 'none' | 'sub' | 'up' | 'average' | 'paeth' | 'adaptive', compressionLevel?: number }} [options]
 * @returns {Buffer}
 */
export function encodePng(pixels, width, height, options = {}) {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) {
    throw new Error(`Invalid PNG dimensions: ${width}x${height}`);
  }
  const channels = options.channels ?? 4;
  if (channels !== 3 && channels !== 4) {
    throw new Error(`Unsupported channel count: ${channels} (expected 3 or 4)`);
  }
  const expectedLen = width * height * channels;
  if (!pixels || pixels.length !== expectedLen) {
    throw new Error(
      `Invalid pixel buffer length: expected ${expectedLen}, got ${pixels ? pixels.length : 0}`
    );
  }

  const src = pixels instanceof Uint8Array ? pixels : new Uint8Array(pixels);
  const colorType = channels === 4 ? 6 : 2;
  const bpp = channels;
  const rowBytes = width * bpp;
  const filtered = Buffer.allocUnsafe(height * (rowBytes + 1));

  const filterMode = options.filter ?? 'sub';
  const fixedFilterId =
    filterMode === 'adaptive'
      ? -1
      : Object.hasOwn(FILTER_NAME_TO_ID, filterMode)
        ? FILTER_NAME_TO_ID[filterMode]
        : 1;
  const scratch = filterMode === 'adaptive' ? Buffer.allocUnsafe(rowBytes + 1) : null;

  for (let y = 0; y < height; y++) {
    const rowStart = y * rowBytes;
    const prevRowStart = y > 0 ? (y - 1) * rowBytes : -1;
    const outStart = y * (rowBytes + 1);

    if (fixedFilterId >= 0) {
      filterRow(src, rowStart, prevRowStart, rowBytes, bpp, fixedFilterId, filtered, outStart);
    } else {
      let bestId = 0;
      let bestScore = Infinity;
      for (let fid = 0; fid <= 4; fid++) {
        filterRow(src, rowStart, prevRowStart, rowBytes, bpp, fid, scratch, 0);
        const s = scoreFilteredRow(scratch, 1, rowBytes);
        if (s < bestScore) {
          bestScore = s;
          bestId = fid;
          filtered.set(scratch, outStart);
        }
      }
      filtered[outStart] = bestId;
    }
  }

  const ihdrData = Buffer.allocUnsafe(13);
  writeU32BE(ihdrData, 0, width);
  writeU32BE(ihdrData, 4, height);
  ihdrData[8] = 8; // bit depth
  ihdrData[9] = colorType;
  ihdrData[10] = 0; // compression
  ihdrData[11] = 0; // filter
  ihdrData[12] = 0; // interlace

  const compressed = deflateSync(filtered, {
    level: options.compressionLevel ?? 6,
  });

  return Buffer.concat([
    Buffer.from(PNG_SIGNATURE),
    makeChunk('IHDR', ihdrData),
    makeChunk('IDAT', compressed),
    makeChunk('IEND', Buffer.alloc(0)),
  ]);
}
