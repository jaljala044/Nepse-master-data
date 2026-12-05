#!/usr/bin/env python3
"""Framework-agnostic router for the security-master runtime service.

Agent-9 registers `dispatch(service, method, path, query)` on its API
surface (or mounts `asgi_app`/`wsgi_app` directly). Path templates use
`{param}` segments; query params are strings.

Every endpoint accepts optional `generation` (query param or
`X-Security-Master-Generation` header) to pin a security-master
generation; mismatches return 409 GENERATION_MISMATCH.
"""
import re
from urllib.parse import parse_qs, urlsplit

from .service import SecurityMasterService, ServiceError


def _q1(query, key, default=None):
    v = query.get(key)
    return v[0] if v else default


def _int(query, key, default, lo=1, hi=500):
    try:
        n = int(_q1(query, key, str(default)))
    except (TypeError, ValueError):
        raise ServiceError(400, "VALIDATION",
                           f"{key} must be an integer")
    return max(lo, min(hi, n))


# (method, path_template, handler)
ROUTES = [
    ("GET", "/v1/master/generation", "generation_info"),
    ("GET", "/v1/securities/identity", "identity_lookup"),
    ("GET", "/v1/securities/search", "search"),
    ("GET", "/v1/securities/{symbol}", "identity_by_symbol"),
    ("GET", "/v1/securities/{symbol}/profile", "profile_by_symbol"),
    ("GET", "/v1/securities/{symbol}/status", "status_by_symbol"),
    ("GET", "/v1/universe", "universe"),
    ("GET", "/v1/calendar", "calendar"),
]


def _match(path, template):
    tp, pp = template.strip("/").split("/"), path.strip("/").split("/")
    if len(tp) != len(pp):
        return None
    params = {}
    for t, p in zip(tp, pp):
        if t.startswith("{") and t.endswith("}"):
            params[t[1:-1]] = p
        elif t != p:
            return None
    return params


def _gen(query, headers):
    return (_q1(query, "generation")
            or (headers or {}).get("x-security-master-generation"))


def dispatch(service, method, path, query=None, headers=None):
    """Route a request. `path` may include a query string; `query` may be
    a dict of lists (parse_qs style) or flat dict. Returns
    (status:int, body:dict)."""
    query = dict(query or {})
    if isinstance(path, str) and "?" in path:
        split = urlsplit(path)
        path = split.path
        for k, vs in parse_qs(split.query).items():
            query.setdefault(k, vs)
    method = method.upper()
    for m, template, name in ROUTES:
        if m != method:
            continue
        params = _match(path, template)
        if params is None:
            continue
        q = {k: (v if isinstance(v, list) else [v])
             for k, v in query.items()}
        gen = _gen(q, {k.lower(): v for k, v in (headers or {}).items()})
        try:
            if name == "search":
                body = service.search(
                    query=_q1(q, "q"),
                    limit=_int(q, "limit", 50),
                    instrument_class=_q1(q, "instrument_class"),
                    lifecycle=_q1(q, "lifecycle"),
                    active_status=_q1(q, "status"),
                    generation=gen)
            elif name == "identity_by_symbol":
                body = service.identity(symbol=params["symbol"],
                                        generation=gen)
            elif name == "profile_by_symbol":
                body = service.profile(symbol=params["symbol"],
                                       generation=gen)
            elif name == "status_by_symbol":
                body = service.status(symbol=params["symbol"],
                                      as_of=_q1(q, "as_of"),
                                      generation=gen)
            elif name == "identity_lookup":
                body = service.identity(
                    symbol=_q1(q, "symbol"),
                    security_id=_q1(q, "security_id"),
                    isin=_q1(q, "isin"), generation=gen)
            elif name == "universe":
                body = service.universe(
                    as_of=_q1(q, "as_of"),
                    instrument=_q1(q, "instrument", "equity"),
                    certified_only=_q1(q, "certified_only") == "true",
                    limit=(_int(q, "limit", 0, 0, 100000)
                           or None),
                    generation=gen)
            elif name == "calendar":
                body = service.calendar(
                    date_from=_q1(q, "from"), date_to=_q1(q, "to"),
                    status=_q1(q, "status"), generation=gen)
            else:
                body = service.generation_info()
            return 200, body
        except ServiceError as e:
            return e.status, {"error": e.code, "message": e.message,
                              **e.extra}
        except Exception as e:  # controlled 500 — never a bare crash
            return 500, {"error": "INTERNAL_ERROR",
                         "message": "unexpected service error",
                         "detail": str(e)[:200]}
    return 404, {"error": "NOT_FOUND",
                 "message": "no route matches {} {}".format(method, path)}


def asgi_app(service):
    """Minimal ASGI wrapper — Agent-9 may mount this directly or use
    dispatch() inside its own framework."""
    async def app(scope, receive, send):
        import json
        if scope["type"] != "http":
            return
        path = scope.get("path", "")
        query = parse_qs(scope.get("query_string", b"").decode())
        headers = {k.decode(): v.decode()
                   for k, v in scope.get("headers", [])}
        status, body = dispatch(service, scope["method"], path,
                                query, headers)
        payload = json.dumps(body).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length",
                                 str(len(payload)).encode())]})
        await send({"type": "http.response.body", "body": payload})
    return app


def wsgi_app(service):
    """Minimal WSGI wrapper."""
    import json
    from urllib.parse import parse_qs as _pq

    def app(environ, start_response):
        path = environ.get("PATH_INFO", "/")
        query = _pq(environ.get("QUERY_STRING", ""))
        status, body = dispatch(service, environ.get("REQUEST_METHOD",
                                                     "GET"), path,
                                query, environ)
        payload = json.dumps(body).encode()
        start_response("{} {}".format(status, "OK" if status == 200
                                      else "ERR"),
                       [("Content-Type", "application/json"),
                        ("Content-Length", str(len(payload)))])
        return [payload]
    return app
