import { NotFoundError } from "e2b";
import { NextRequest, NextResponse } from "next/server";
import { checkAccess, getProvider } from "@/lib/workspace";

export const maxDuration = 60;

export async function POST(req: NextRequest) {
  const denied = checkAccess(req);
  if (denied) return denied;
  try {
    const { workspaceId } = (await req.json()) as { workspaceId?: string };
    if (!workspaceId) {
      return NextResponse.json(
        { error: "workspaceId is required" },
        { status: 400 },
      );
    }

    const provider = getProvider();
    const info = await provider.getInfo(workspaceId);
    return NextResponse.json(info);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error("[workspace/info]", message);
    // 404 tells the page that the sandbox is gone and can be forgotten
    const status = err instanceof NotFoundError ? 404 : 500;
    return NextResponse.json({ error: message }, { status });
  }
}
