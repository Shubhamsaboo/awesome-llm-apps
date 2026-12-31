import crypto from "node:crypto";
import fsp from "node:fs/promises";
import path from "node:path";

function checkFailed(what, targetPath, err) {
  const wrapped = new Error(`Cannot check ${what} ${targetPath}: ${err.message}`, { cause: err });
  wrapped.code = err.code;
  return wrapped;
}

async function outputStat(outputPath) {
  try {
    return await fsp.stat(outputPath, { bigint: true });
  } catch (err) {
    if (err.code === "ENOENT") return null;
    throw checkFailed("render output", outputPath, err);
  }
}

async function canonicalPath(filePath) {
  try {
    return await fsp.realpath(filePath);
  } catch (err) {
    throw checkFailed("canonical path for", filePath, err);
  }
}

/** Compare the normalized paths used for rendering. Only a missing output is safe to skip. */
export async function assertOutputIsNotSource(sourcePath, outputPath) {
  let source;
  try {
    source = await fsp.stat(sourcePath, { bigint: true });
  } catch (err) {
    if (err?.code === "ENOENT" || err?.code === "ENOTDIR") {
      throw new Error(`Video file not found: ${sourcePath}`);
    }
    throw checkFailed("source recording", sourcePath, err);
  }

  const target = await outputStat(outputPath);
  if (!target) return;
  if (target.isDirectory()) {
    throw new Error(`Render output path is a directory: ${outputPath}`);
  }

  // A zero inode is not a usable file id. Still check canonical paths on those filesystems.
  const sameFile = source.ino !== 0n && source.dev === target.dev && source.ino === target.ino;
  if (sameFile || (await canonicalPath(sourcePath)) === (await canonicalPath(outputPath))) {
    throw new Error(`Render output must not overwrite the source recording: ${sourcePath}`);
  }
}

/** A sibling of `outputPath` to encode into. It keeps a media extension so ffmpeg can pick the muxer. */
export function partialOutputPath(outputPath, format) {
  const unique = `${process.pid}-${crypto.randomBytes(6).toString("hex")}`;
  return path.join(path.dirname(outputPath), `.open-capture-${unique}.partial.${format}`);
}

/**
 * Refuses an existing output file the user may not write to. Renaming needs only directory
 * access, so without this a finished render would replace a read-only file.
 */
export async function assertOutputWritable(outputPath) {
  try {
    await fsp.access(outputPath, fsp.constants.W_OK);
  } catch (err) {
    if (err?.code === "ENOENT") return;
    throw checkFailed("render output", outputPath, err);
  }
}

/**
 * Moves a finished render onto its output path. `rename` replaces the directory entry and never
 * writes into the file that was there, so a hard link to the source cannot be written through,
 * and readers see the old file or the new one, never a partial one.
 */
export async function publishOutput(partialPath, outputPath) {
  const existing = await outputStat(outputPath);
  if (existing && process.platform !== "win32") {
    await fsp.chmod(partialPath, Number(existing.mode & 0o7777n));
  }
  // On Windows a scanner or indexer can hold a just-written file for a moment.
  const attempts = process.platform === "win32" ? 5 : 1;
  for (let attempt = 1; ; attempt++) {
    try {
      await fsp.rename(partialPath, outputPath);
      return;
    } catch (err) {
      const busy = err?.code === "EBUSY" || err?.code === "EPERM" || err?.code === "EACCES";
      if (!busy || attempt >= attempts) throw err;
      await new Promise((resolve) => setTimeout(resolve, 100 * attempt));
    }
  }
}
