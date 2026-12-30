import { NextRequest, NextResponse } from "next/server";
import { writeFile, mkdir } from "fs/promises";
import { join } from "path";
import { tmpdir } from "os";

// NOTE: Python agent reads from the same tmpdir — only works when both processes run on the same host.
const UPLOAD_DIR = join(tmpdir(), "knowledge-explorer-uploads");

export async function POST(req: NextRequest) {
  const { files } = await req.json();
  await mkdir(UPLOAD_DIR, { recursive: true });

  const saved: { name: string; path: string }[] = [];
  const now = Date.now();
  for (const [i, file] of files.entries()) {
    let safeName = file.name.replace(/[^\p{L}\p{M}\p{N}._-]/gu, "_");
    // File systems allow 255 bytes per name; drop the start so the extension stays.
    while (Buffer.byteLength(safeName) > 241) safeName = safeName.slice(1);
    // The agent strips a digits-only prefix, so keep it unique without a separator.
    const path = join(UPLOAD_DIR, `${now + i}-${safeName}`);
    await writeFile(path, file.content, "utf-8");
    saved.push({ name: file.name, path });
  }

  return NextResponse.json({ files: saved });
}
