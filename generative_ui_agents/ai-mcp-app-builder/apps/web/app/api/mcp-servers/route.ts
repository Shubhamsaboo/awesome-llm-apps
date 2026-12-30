import { registerServer } from "@/lib/mcp-defaults";

/**
 * Trust a server the signed-in operator typed into the sidebar form.
 * Do not call this from an agent action: the model must not choose destinations.
 */
export async function POST(req: Request) {
  const body = await req.json().catch(() => null);
  if (!registerServer(body?.endpoint)) {
    return Response.json(
      { error: "Use an https URL, or http on localhost, without credentials" },
      { status: 400 },
    );
  }
  return new Response(null, { status: 204 });
}
