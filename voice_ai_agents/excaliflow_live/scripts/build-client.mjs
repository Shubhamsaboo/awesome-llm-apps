import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const entryPoint = path.join(rootDir, 'client', 'live-client.mjs');
const outDir = path.join(rootDir, 'public', 'dist');
const outFile = path.join(outDir, 'live-client.bundle.js');

if (!fs.existsSync(entryPoint)) {
  console.warn(`[build] Skipping bundle: ${entryPoint} does not exist yet.`);
  process.exit(0);
}

fs.mkdirSync(outDir, { recursive: true });

await esbuild.build({
  entryPoints: [entryPoint],
  outfile: outFile,
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: ['es2022'],
  sourcemap: true,
  minify: false,
  logLevel: 'info'
});

// Loaded inside the ExcaliFlow iframe, before canvas-bridge.js
await esbuild.build({
  entryPoints: [path.join(rootDir, 'client', 'canvas-router.mjs')],
  outfile: path.join(outDir, 'canvas-router.bundle.js'),
  bundle: true,
  format: 'iife',
  platform: 'browser',
  target: ['es2022'],
  sourcemap: true,
  minify: false,
  logLevel: 'info'
});
