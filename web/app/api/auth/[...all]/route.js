import { toNextJsHandler } from "better-auth/next-js";
import { getAuth } from "@/lib/auth.js";

export const { GET, POST } = toNextJsHandler((request) => getAuth().handler(request));
