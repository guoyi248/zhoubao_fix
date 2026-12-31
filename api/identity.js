import { getIdentity } from "../cursor/identity.js";

export async function GET(request) {
  const identity = await getIdentity(request);
  const headers = { "cache-control": "private, no-store" };
  if (!identity.verified || identity.kind !== "person") {
    return Response.json({ verified: false }, { status: 401, headers });
  }
  return Response.json(
    { verified: true, name: identity.name || "" },
    { headers },
  );
}
