import { headers } from "next/headers";
import { getAuth } from "./auth.js";

export async function getCurrentUser() {
  const requestHeaders = await headers();
  const session = await getAuth().api.getSession({ headers: requestHeaders });
  if (!session) {
    return null;
  }
  const { id, name, email, image } = session.user;
  return { id: Number(id), name, email, imageUrl: image ?? null };
}
