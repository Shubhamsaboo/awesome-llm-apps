import assert from 'node:assert/strict';
import test from 'node:test';

import { stitchComparisonPng } from '../src/compositor/annotate.mjs';
import { decodePng, encodePng } from '../src/compositor/png.mjs';

function solidPng(size, color) {
  const pixels = new Uint8Array(size * size * 4);
  for (let offset = 0; offset < pixels.length; offset += 4) pixels.set(color, offset);
  return encodePng(pixels, size, size);
}

function pixel(image, x, y) {
  const offset = (y * image.width + x) * 4;
  return Array.from(image.rgba.subarray(offset, offset + 4));
}

function compare(leftColor, rightColor, leftSize = 32, rightSize = 32) {
  const result = stitchComparisonPng(solidPng(leftSize, leftColor), solidPng(rightSize, rightColor), {
    background: '#204060', padding: 8, gap: 12, headerHeight: 40,
  });
  const image = decodePng(result.pngBuffer);
  const size = Math.max(leftSize, rightSize);
  return {
    image,
    left: pixel(image, 8 + size / 2, 48 + size / 2),
    right: pixel(image, 8 + size + 12 + size / 2, 48 + size / 2),
  };
}

test('transparent screenshots retain the configured comparison background', () => {
  const { image, left, right } = compare([255, 0, 0, 0], [0, 255, 0, 0]);
  assert.deepEqual(left, [32, 64, 96, 255]);
  assert.deepEqual(right, [32, 64, 96, 255]);
  for (let i = 3; i < image.rgba.length; i += 4) assert.equal(image.rgba[i], 255);
});

test('partly transparent screenshots blend with the background after height matching', () => {
  const { left, right } = compare([224, 128, 32, 128], [0, 192, 255, 64], 32, 64);
  const blend = ([r, g, b, alpha]) => [r, g, b].map((c, i) =>
    Math.round((c * alpha + [32, 64, 96][i] * (255 - alpha)) / 255)
  ).concat(255);
  assert.deepEqual(left, blend([224, 128, 32, 128]));
  assert.deepEqual(right, blend([0, 192, 255, 64]));
});

test('height matching keeps hidden RGB out of visible edges on either panel', () => {
  // Both halves should match the background, even at the scaled boundary.
  const background = [32, 64, 96, 255];
  const hiddenRed = [255, 0, 0, 0];
  const pixels = new Uint8Array(32 * 32 * 4);
  for (let i = 0; i < 32 * 32; i++) {
    pixels.set(i % 32 < 16 ? background : hiddenRed, i * 4);
  }
  const small = encodePng(pixels, 32, 32);
  const large = solidPng(64, background);
  const options = { background: '#204060', padding: 8, gap: 12, headerHeight: 40 };
  const y = options.padding + options.headerHeight + 32;
  for (const { left, right, x } of [
    { left: small, right: large, x: options.padding },
    { left: large, right: small, x: options.padding + 64 + options.gap },
  ]) {
    const image = decodePng(stitchComparisonPng(left, right, options).pngBuffer);
    assert.deepEqual(pixel(image, x + 31, y), background);
    assert.deepEqual(pixel(image, x + 32, y), background);
  }
});

test('opaque screenshots retain their original colors', () => {
  const { left, right } = compare([224, 128, 32, 255], [0, 192, 255, 255]);
  assert.deepEqual(left, [224, 128, 32, 255]);
  assert.deepEqual(right, [0, 192, 255, 255]);
});
