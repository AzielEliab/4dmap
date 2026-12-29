/**
 * Read-only AZNEWS-DAILY-1.0 proxy. Hosted worker stays stateless.
 * Writes fail closed. GET uses the AZIEL_RUNTIME service binding only.
 * Author: Aziel Eliab only.
 */

const AZNEWS_PATHS = new Set(["/v1/aznews/events", "/v1/aznews/backfill", "/v1/aznews/issues"]);

function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, HEAD, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Accept, Authorization, X-Aziel-Runtime-Token, User-Agent",
  };
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body, null, 2), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
      ...corsHeaders(),
    },
  });
}

function normalizePath(pathname) {
  const path = String(pathname || "").replace(/\/+$/, "") || "/";
  return path.startsWith("/") ? path : `/${path}`;
}

export function isAznewsDailyPath(pathname) {
  return AZNEWS_PATHS.has(normalizePath(pathname));
}

function runtimeService(env) {
  const bind = env && env.AZIEL_RUNTIME;
  if (bind && typeof bind === "object" && typeof bind.fetch === "function") return bind;
  return null;
}

function runtimeOrigin(env) {
  const fromEnv = env && (env.AZIEL_RUNTIME_ORIGIN || env.RUNTIME_ORIGIN);
  if (typeof fromEnv === "string" && /^https:\/\//i.test(fromEnv)) {
    return fromEnv.replace(/\/+$/, "");
  }
  return "https://aziel-runtime.vibelock.workers.dev";
}

function isJsonContentType(value) {
  const ctype = String(value || "").split(";", 1)[0].trim().toLowerCase();
  return ctype === "application/json";
}

export async function handleAznewsDailyProxy(request, url, env) {
  const path = normalizePath(url.pathname);
  if (!AZNEWS_PATHS.has(path)) return null;
  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: { ...corsHeaders(), "X-Content-Type-Options": "nosniff" } });
  }
  if (request.method !== "GET" && request.method !== "HEAD") {
    return json(
      {
        ok: false,
        refused: true,
        code: "REMOTE_WRITE_OFF",
        stored: false,
        message: "Hosted AZNews daily endpoints are a read-only proxy. Writes fail closed.",
      },
      405,
    );
  }
  const bind = runtimeService(env);
  if (!bind) {
    return json(
      {
        ok: false,
        refused: true,
        code: "AZNEWS_PROXY_UNBOUND",
        stored: false,
        message: "AZIEL_RUNTIME service binding is required. Public fetch fallback is refused.",
      },
      503,
    );
  }
  const target = runtimeOrigin(env) + path + (url.search || "");
  try {
    const init = {
      method: "GET",
      headers: { Accept: "application/json", "User-Agent": "Mozilla/5.0" },
    };
    const res = await bind.fetch(target, init);
    if (!isJsonContentType(res.headers.get("Content-Type"))) {
      return json(
        {
          ok: false,
          refused: true,
          code: "AZNEWS_PROXY_FAIL",
          stored: false,
          message: "Runtime AZNews proxy failed closed.",
        },
        502,
      );
    }
    const body = await res.text();
    try {
      JSON.parse(body);
    } catch {
      return json(
        {
          ok: false,
          refused: true,
          code: "AZNEWS_PROXY_FAIL",
          stored: false,
          message: "Runtime AZNews proxy failed closed.",
        },
        502,
      );
    }
    return new Response(request.method === "HEAD" ? null : body, {
      status: res.status,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Aznews-Proxy": "AZIEL_RUNTIME",
        ...corsHeaders(),
      },
    });
  } catch {
    return json(
      {
        ok: false,
        refused: true,
        code: "AZNEWS_PROXY_FAIL",
        stored: false,
        message: "Runtime AZNews proxy failed closed.",
      },
      502,
    );
  }
}
