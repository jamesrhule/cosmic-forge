/**
 * A stand-in Supabase project for the live Playwright stack: enough of Auth
 * (password sign-in, refresh, JWKS) for the browser's supabase-js and the
 * compute API to use it as the real thing. The API verifies the ES256 tokens
 * it signs against its JWKS, exactly as in production, and reads roles from
 * its `user_roles`. The keys live as long as the process. Users: users.json,
 * which scripts/live_stack.py also puts in the scratch database.
 *
 *   bun e2e/live/mock-supabase.ts
 */
import { generateKeyPairSync, randomUUID, sign } from "node:crypto";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import USERS from "./users.json";
import { LIVE_SUPABASE_URL } from "./urls";

type User = (typeof USERS)[number];
const KID = randomUUID();
const { publicKey, privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
const JWKS = {
  keys: [{ ...publicKey.export({ format: "jwk" }), kid: KID, alg: "ES256", use: "sig" }],
};
const refreshTokens = new Map<string, User>();

const b64 = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");

/** The claims a Supabase access token has (no `email_verified`, no app role). */
function accessToken(user: User, expiresAt: number): string {
  const body = `${b64({ alg: "ES256", typ: "JWT", kid: KID })}.${b64({
    iss: `${LIVE_SUPABASE_URL}/auth/v1`,
    aud: "authenticated",
    role: "authenticated",
    sub: user.id,
    email: user.email,
    iat: Math.floor(Date.now() / 1000),
    exp: expiresAt,
    session_id: randomUUID(),
  })}`;
  const signature = sign("sha256", Buffer.from(body), {
    key: privateKey,
    dsaEncoding: "ieee-p1363",
  });
  return `${body}.${signature.toString("base64url")}`;
}

const userObject = (user: User) => ({
  id: user.id,
  aud: "authenticated",
  role: "authenticated",
  email: user.email,
  email_confirmed_at: "2026-01-01T00:00:00Z",
  app_metadata: { provider: "email" },
  user_metadata: {},
  created_at: "2026-01-01T00:00:00Z",
});

function session(user: User) {
  const refresh = randomUUID();
  refreshTokens.set(refresh, user);
  const expiresAt = Math.floor(Date.now() / 1000) + 3600;
  return {
    access_token: accessToken(user, expiresAt),
    token_type: "bearer",
    expires_in: 3600,
    expires_at: expiresAt,
    refresh_token: refresh,
    user: userObject(user),
  };
}

/** Who sent this request, by its (unverified: this is the issuer) bearer token. */
function caller(req: IncomingMessage): User | undefined {
  const payload = req.headers.authorization?.split(".")[1];
  if (!payload) return undefined;
  try {
    const { sub } = JSON.parse(Buffer.from(payload, "base64url").toString()) as { sub: string };
    return USERS.find((u) => u.id === sub);
  } catch {
    return undefined;
  }
}

async function body(req: IncomingMessage): Promise<Record<string, string>> {
  let text = "";
  for await (const chunk of req) text += chunk;
  return text ? JSON.parse(text) : {};
}

async function answer(req: IncomingMessage, url: URL): Promise<[status: number, body: unknown]> {
  const user = caller(req);
  switch (url.pathname) {
    case "/auth/v1/.well-known/jwks.json":
      return [200, JWKS];
    case "/auth/v1/token": {
      const sent = await body(req);
      const known =
        url.searchParams.get("grant_type") === "refresh_token"
          ? refreshTokens.get(sent.refresh_token)
          : USERS.find((u) => u.email === sent.email && u.password === sent.password);
      return known
        ? [200, session(known)]
        : [400, { code: 400, error_code: "invalid_credentials", msg: "Invalid login credentials" }];
    }
    case "/auth/v1/user":
      return user ? [200, userObject(user)] : [401, { msg: "invalid token" }];
    case "/auth/v1/logout":
      return [204, null];
    case "/rest/v1/user_roles":
      return [200, (user?.roles ?? []).map((role) => ({ role }))];
    default:
      // Everything else the browser stores or reads there: nothing, politely.
      return url.pathname.startsWith("/rest/v1/")
        ? [req.method === "GET" ? 200 : 201, []]
        : [404, { message: `mock Supabase has no ${url.pathname}` }];
  }
}

createServer(async (req: IncomingMessage, res: ServerResponse) => {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "GET,POST,PATCH,PUT,DELETE,OPTIONS");
  res.setHeader(
    "Access-Control-Allow-Headers",
    req.headers["access-control-request-headers"] ?? "authorization",
  );
  if (req.method === "OPTIONS") {
    res.writeHead(204).end();
    return;
  }
  const [status, payload] = await answer(req, new URL(req.url ?? "/", LIVE_SUPABASE_URL));
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(payload === null ? undefined : JSON.stringify(payload));
}).listen(Number(new URL(LIVE_SUPABASE_URL).port), "127.0.0.1", () =>
  console.log(`mock Supabase on ${LIVE_SUPABASE_URL}`),
);
