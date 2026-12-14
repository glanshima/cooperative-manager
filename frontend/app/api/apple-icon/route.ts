import { getBrandIconResponse } from "../brandIcon";

/** Resolve an uploaded cooperative icon first, then Koperra's seasonal mark. */
export async function GET(request: Request) {
  return getBrandIconResponse(request, "/icons/koperra-app-icon-1024.png");
}
