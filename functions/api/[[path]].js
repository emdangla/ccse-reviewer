/* /api/* for the CCSE reviewer: Google sign-in and one progress row per person.
 *
 *   session   GET     -> { configured, clientId, signedIn, email }
 *             POST    <- Google's "Sign in with Google" redirect (form fields
 *                        credential + g_csrf_token). Verifies the ID token against
 *                        Google's published keys, sets the session cookie, and
 *                        sends the browser back to "/".
 *             DELETE  -> clears the session cookie.
 *   progress  GET     -> { marks, fails, position, updated_at } for the signed-in person
 *             PUT     <- { marks, fails, position }   whole-row replace, last write
 *                        wins. `fails` left out means "keep the stored counts",
 *                        so an older cached page cannot wipe them.
 *
 * The session is a signed cookie: base64url(JSON{sub,email,exp}) "." HMAC-SHA256
 * with SESSION_SECRET, 30 days. The person's id is Google's stable `sub`.
 *
 * Bindings (wrangler.toml + the Pages project): DB (D1), GOOGLE_CLIENT_ID (var),
 * SESSION_SECRET (secret, set on the Pages project, never in git).
 */

const COOKIE = "ccse_session";
const SESSION_SECONDS = 30 * 86400;
const GOOGLE_KEYS = "https://www.googleapis.com/oauth2/v3/certs";
const MAX_MARKS = 400;
const MAX_FAILS = 9999;

export async function onRequest({ request, env, params }) {
  const route = (params.path || []).join("/");
  try {
    if (route === "session")  return session(request, env);
    if (route === "progress") return progress(request, env);
    return json({ error: "not found" }, 404);
  } catch (err) {
    return json({ error: "server error" }, 500);
  }
}

/* ------------------------------------------------------------ session */

async function session(request, env) {
  const configured = Boolean(env.GOOGLE_CLIENT_ID && env.SESSION_SECRET && env.DB);

  if (request.method === "GET") {
    const user = env.SESSION_SECRET ? await readSession(request, env) : null;
    return json({
      configured,
      clientId: env.GOOGLE_CLIENT_ID || null,
      signedIn: Boolean(user),
      email: user ? user.email : null,
    });
  }

  if (request.method === "DELETE") {
    return new Response(null, {
      status: 204,
      headers: { "Set-Cookie": `${COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Lax`, "Cache-Control": "no-store" },
    });
  }

  if (request.method === "POST") {
    if (!configured) return redirect("/?login=unconfigured");
    const form = await request.formData().catch(() => null);
    const credential = form && form.get("credential");
    const csrfBody = form && form.get("g_csrf_token");
    const csrfCookie = cookies(request).g_csrf_token;
    // Google's double-submit check: the token in the body must match the cookie
    // the sign-in library set on this origin just before redirecting.
    if (!credential || !csrfBody || csrfBody !== csrfCookie) return redirect("/?login=error");
    const user = await verifyGoogleToken(String(credential), env.GOOGLE_CLIENT_ID);
    if (!user) return redirect("/?login=error");
    const value = await signSession(user, env.SESSION_SECRET);
    return redirect("/", {
      "Set-Cookie": `${COOKIE}=${value}; Max-Age=${SESSION_SECONDS}; Path=/; HttpOnly; Secure; SameSite=Lax`,
    });
  }

  return json({ error: "method not allowed" }, 405);
}

/* Google ID token: RS256 JWT. Check the signature against Google's current keys,
 * then issuer, audience (our client id), expiry and a verified email. */
async function verifyGoogleToken(token, clientId) {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const header = JSON.parse(fromUtf8(b64urlToBytes(parts[0])));
    const payload = JSON.parse(fromUtf8(b64urlToBytes(parts[1])));
    if (header.alg !== "RS256" || !header.kid) return null;

    const res = await fetch(GOOGLE_KEYS, { cf: { cacheTtl: 3600, cacheEverything: true } });
    if (!res.ok) return null;
    const jwks = await res.json();
    const jwk = (jwks.keys || []).find((k) => k.kid === header.kid);
    if (!jwk) return null;

    const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64urlToBytes(parts[2]), utf8(parts[0] + "." + parts[1]));
    if (!ok) return null;

    const now = Math.floor(Date.now() / 1000);
    if (payload.aud !== clientId) return null;
    if (payload.iss !== "https://accounts.google.com" && payload.iss !== "accounts.google.com") return null;
    if (typeof payload.exp !== "number" || payload.exp < now - 60) return null;
    if (typeof payload.sub !== "string" || !payload.sub) return null;
    if (payload.email_verified !== true || typeof payload.email !== "string") return null;
    return { sub: payload.sub, email: payload.email };
  } catch (err) {
    return null;
  }
}

async function signSession(user, secret) {
  const body = bytesToB64url(utf8(JSON.stringify({
    sub: user.sub,
    email: user.email,
    exp: Math.floor(Date.now() / 1000) + SESSION_SECONDS,
  })));
  const sig = await crypto.subtle.sign("HMAC", await hmacKey(secret), utf8(body));
  return body + "." + bytesToB64url(new Uint8Array(sig));
}

async function readSession(request, env) {
  try {
    const raw = cookies(request)[COOKIE];
    if (!raw) return null;
    const dot = raw.lastIndexOf(".");
    if (dot < 1) return null;
    const body = raw.slice(0, dot);
    const sig = raw.slice(dot + 1);
    const ok = await crypto.subtle.verify("HMAC", await hmacKey(env.SESSION_SECRET), b64urlToBytes(sig), utf8(body));
    if (!ok) return null;
    const s = JSON.parse(fromUtf8(b64urlToBytes(body)));
    if (!s || typeof s.sub !== "string" || typeof s.exp !== "number") return null;
    if (s.exp * 1000 < Date.now()) return null;
    return { sub: s.sub, email: typeof s.email === "string" ? s.email : null };
  } catch (err) {
    return null;
  }
}

/* ------------------------------------------------------------ progress */

async function progress(request, env) {
  if (!env.DB || !env.SESSION_SECRET) return json({ error: "not configured" }, 503);
  const user = await readSession(request, env);
  if (!user) return json({ error: "signed out" }, 401);

  if (request.method === "GET") {
    const row = await env.DB.prepare("SELECT marks, fails, position, updated_at FROM progress WHERE user_id = ?")
      .bind(user.sub).first();
    return json({
      marks: row ? JSON.parse(row.marks) : {},
      fails: row && row.fails ? JSON.parse(row.fails) : {},
      position: row && row.position ? JSON.parse(row.position) : null,
      updated_at: row ? row.updated_at : null,
    });
  }

  if (request.method === "PUT") {
    const origin = request.headers.get("Origin");
    if (origin && origin !== new URL(request.url).origin) return json({ error: "forbidden" }, 403);
    const body = await request.json().catch(() => null);
    const marks = validMarks(body && body.marks);
    if (!marks) return json({ error: "bad marks" }, 400);
    const fails = validFails(body && body.fails);
    if (fails === null) return json({ error: "bad fails" }, 400);
    const failsJson = fails === undefined ? null : JSON.stringify(fails);
    const position = validPosition(body && body.position);
    const updated_at = new Date().toISOString();
    /* failsJson is bound twice: once for the insert, once for the update, so a
       null (the field was absent) means '{}' on a new row and "leave it alone"
       on an existing one. */
    await env.DB.prepare(
      "INSERT INTO progress (user_id, email, marks, fails, position, updated_at) " +
      "VALUES (?, ?, ?, COALESCE(?, '{}'), ?, ?) " +
      "ON CONFLICT(user_id) DO UPDATE SET email = excluded.email, marks = excluded.marks, " +
      "fails = COALESCE(?, progress.fails), " +
      "position = excluded.position, updated_at = excluded.updated_at"
    ).bind(user.sub, user.email, JSON.stringify(marks), failsJson,
           position ? JSON.stringify(position) : null, updated_at, failsJson).run();
    return json({ updated_at });
  }

  return json({ error: "method not allowed" }, 405);
}

/* marks: { "1001": "known", "2007": "review", ... } and nothing else */
function validMarks(m) {
  if (!m || typeof m !== "object" || Array.isArray(m)) return null;
  const keys = Object.keys(m);
  if (keys.length > MAX_MARKS) return null;
  const out = {};
  for (const k of keys) {
    if (!/^\d{4}$/.test(k)) return null;
    if (m[k] !== "known" && m[k] !== "review") return null;
    out[k] = m[k];
  }
  return out;
}

/* fails: { "1001": 3, ... } - how many times each question was marked repasar.
   Absent returns undefined, meaning "keep whatever is stored"; present and
   malformed returns null, which is a 400. */
function validFails(f) {
  if (f === undefined || f === null) return undefined;
  if (typeof f !== "object" || Array.isArray(f)) return null;
  const keys = Object.keys(f);
  if (keys.length > MAX_MARKS) return null;
  const out = {};
  for (const k of keys) {
    if (!/^\d{4}$/.test(k)) return null;
    if (!Number.isInteger(f[k]) || f[k] < 1 || f[k] > MAX_FAILS) return null;
    out[k] = f[k];
  }
  return out;
}

/* position: { tarea: 0-5, page: 1.. } or nothing */
function validPosition(p) {
  if (!p || typeof p !== "object") return null;
  const tarea = Number(p.tarea);
  const page = Number(p.page);
  if (!Number.isInteger(tarea) || tarea < 0 || tarea > 5) return null;
  if (!Number.isInteger(page) || page < 1 || page > 1000) return null;
  return { tarea, page };
}

/* ------------------------------------------------------------ helpers */

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function redirect(location, extra = {}) {
  return new Response(null, { status: 303, headers: { Location: location, "Cache-Control": "no-store", ...extra } });
}

function cookies(request) {
  const out = {};
  const header = request.headers.get("Cookie") || "";
  for (const part of header.split(";")) {
    const i = part.indexOf("=");
    if (i < 0) continue;
    out[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return out;
}

function hmacKey(secret) {
  return crypto.subtle.importKey("raw", utf8(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

const utf8 = (s) => new TextEncoder().encode(s);
const fromUtf8 = (b) => new TextDecoder().decode(b);

function b64urlToBytes(s) {
  s = String(s).replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToB64url(bytes) {
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
