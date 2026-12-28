import { NextRequest, NextResponse } from "next/server";



type RouteContext = {
  params: Promise<{ path: string[] }>;
};

const UUID =
  "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";

const allowedRoutes: Record<string, RegExp[]> = {
  GET: [
    /^health$/,
    /^workflows$/,
    new RegExp(`^workflows/${UUID}$`),
    /^connections$/,
    new RegExp(`^artifacts/${UUID}/download$`),
  ],
  POST: [
    /^workflows$/,
    new RegExp(`^workflows/${UUID}/run-next$`),
    new RegExp(
      `^workflows/${UUID}/actions/${UUID}/approval-preview$`
    ),
    new RegExp(
      `^workflows/${UUID}/actions/${UUID}/approval$`
    ),
    /^connections\/google\/authorize$/,
    /^voice\/transcribe$/,
    /^voice\/synthesize$/,
  ],
  DELETE: [
    new RegExp(`^connections/${UUID}$`),
  ],
};

const allowedOrigins = new Set([
  "http://localhost:3000",
  "http://127.0.0.1:3000",
]);

const allowedHosts = new Set([
  "localhost:3000",
  "127.0.0.1:3000",
]);

const MAX_BODY_BYTES = 11 * 1024 * 1024;

function failure(
  status: number,
  code: string,
  message: string
) {
  return NextResponse.json(
    { detail: { code, message } },
    {
      status,
      headers: { "Cache-Control": "no-store" },
    }
  );
}

async function proxy(
  request: NextRequest,
  context: RouteContext
) {
  if (
    process.env.NODE_ENV !== "development" ||
    process.env.KARYA_LOCAL_PROXY_ENABLED !== "true"
  ) {
    return failure(404, "NOT_FOUND", "Not found.");
  }

  if (!allowedHosts.has(request.headers.get("host") || "")) {
    return failure(403, "INVALID_HOST", "Local access only.");
  }

  const origin = request.headers.get("origin");
  const fetchSite = request.headers.get("sec-fetch-site");

  if (
    (origin && !allowedOrigins.has(origin)) ||
    (fetchSite && !["same-origin", "none"].includes(fetchSite))
  ) {
    return failure(403, "INVALID_ORIGIN", "Request blocked.");
  }

  if (
    request.method !== "GET" &&
    (!origin || !allowedOrigins.has(origin))
  ) {
    return failure(403, "INVALID_ORIGIN", "Origin required.");
  }

  const token = process.env.KARYA_DEV_API_TOKEN;
  const backend = process.env.KARYA_BACKEND_URL;

  if (
    !token ||
    !/^[a-f0-9]{64}$/.test(token) ||
    backend !== "http://127.0.0.1:8000/api/v1"
  ) {
    return failure(
      503,
      "BACKEND_CONFIGURATION_ERROR",
      "Local backend configuration is missing."
    );
  }

  const { path } = await context.params;
  const endpoint = path.join("/");

  const rules = allowedRoutes[request.method] || [];

  if (!rules.some((rule) => rule.test(endpoint))) {
    return failure(404, "NOT_FOUND", "Endpoint not allowed.");
  }

  const target = new URL(`${backend}/${endpoint}`);

  if (endpoint === "workflows" && request.method === "GET") {
    for (const key of ["limit", "offset"]) {
      const value = request.nextUrl.searchParams.get(key);

      if (value !== null) {
        if (!/^\d{1,8}$/.test(value)) {
          return failure(400, "INVALID_QUERY", "Invalid pagination.");
        }
        target.searchParams.set(key, value);
      }
    }
  }

  const headers = new Headers({
    Authorization: `Bearer ${token}`,
  });

  let body: ArrayBuffer | undefined;

  try {
    if (request.method === "POST") {
      const length = Number(
        request.headers.get("content-length") || "0"
      );

      if (length > MAX_BODY_BYTES) {
        return failure(413, "BODY_TOO_LARGE", "Request too large.");
      }

      body = await request.arrayBuffer();

      if (body.byteLength > MAX_BODY_BYTES) {
        return failure(413, "BODY_TOO_LARGE", "Request too large.");
      }

      const contentType = request.headers.get("content-type");

      if (contentType) {
        headers.set("Content-Type", contentType);
      }
    }

    const response = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(180000),
    });

    if (response.status >= 300 && response.status < 400) {
      return failure(502, "UNEXPECTED_REDIRECT", "Unexpected backend redirect.");
    }

    const outputHeaders = new Headers({
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    });

    for (const name of [
      "content-type",
      "content-disposition",
      "x-karya-model",
      "x-karya-language",
      "x-karya-speaker",
      "x-karya-latency-ms",
    ]) {
      const value = response.headers.get(name);
      if (value) outputHeaders.set(name, value);
    }

    if (endpoint === "connections/google/authorize") {
      for (const cookie of response.headers.getSetCookie()) {
        outputHeaders.append("Set-Cookie", cookie);
      }
    }

    return new Response(response.body, {
      status: response.status,
      headers: outputHeaders,
    });

  } catch {
    return failure(
      502,
      "BACKEND_UNAVAILABLE",
      "Backend request failed. Refresh workflow status before retrying."
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
