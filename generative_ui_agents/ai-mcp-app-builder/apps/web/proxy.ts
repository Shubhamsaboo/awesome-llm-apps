import { NextResponse, type NextRequest } from "next/server";
import { authorize } from "./lib/gate";

export function proxy(req: NextRequest) {
  const denied = authorize(req);
  if (denied) return denied;
  const headers = new Headers(req.headers);
  headers.delete("authorization");
  headers.delete("cookie");
  return NextResponse.next({ request: { headers } });
}
