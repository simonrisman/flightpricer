"""FareWatch account app.

The public dashboard remains the static site. This process adds invite-only
accounts, personal routes, and the admin-only scrape queue.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

from server import html, services
from server.db import Base, make_engine, make_session_factory
from server.errors import ServiceError
from server.mail import Mailer, build_mailer
from server.security import client_ip, current_user, end_session, password_hasher
from server.settings import Settings

SESSION_COOKIE = "fp_session"
CSRF_COOKIE = "fp_csrf"


def _exclude_ids(raw: object) -> set[str]:
    if raw is None:
        return set()
    if not isinstance(raw, list) or len(raw) > 200:
        raise ServiceError("exclude must be a list of job ids.", 400)
    found: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        if len(text) > 64:
            raise ServiceError("exclude must be a list of job ids.", 400)
        found.add(text)
    return found


class PublicFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        normalized = path.replace("\\", "/").lstrip("/")
        if normalized == "data/queue.json":
            return PlainTextResponse("Not found", status_code=404)
        return await super().get_response(path, scope)


def create_app(settings: Settings | None = None, mailer: Mailer | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    hasher = password_hasher(settings)
    dummy_hash = hasher.hash(secrets.token_urlsafe(24))
    with session_factory() as db:
        services.bootstrap_admin(db, settings, hasher)
    app = FastAPI(title="FareWatch")
    app.state.settings = settings
    app.state.SessionLocal = session_factory
    app.state.mailer = mailer or build_mailer(settings.email_backend, settings.resend_api_key, settings.email_from)
    app.state.hasher = hasher
    app.state.dummy_hash = dummy_hash
    app.state.clock = lambda: datetime.now(timezone.utc)
    app.state.docs = {}

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, exc: ServiceError):
        return JSONResponse({"error": exc.message}, status_code=exc.status)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        path = request.url.path
        if path.startswith(("/api/", "/admin", "/account", "/login", "/me", "/request", "/decide")):
            response.headers["Cache-Control"] = "no-store"
        return response

    def db():
        return app.state.SessionLocal()

    def now():
        return app.state.clock()

    def user_of(request: Request, database):
        return current_user(database, settings, request.cookies.get(SESSION_COOKIE), now())

    def check_csrf(request: Request) -> None:
        cookie = request.cookies.get(CSRF_COOKIE) or ""
        header = request.headers.get("x-csrf-token") or ""
        if not cookie or not header or not same_secret(cookie, header):
            raise ServiceError("The form expired. Reload the page and try again.", 403)

    async def payload(request: Request) -> dict:
        try:
            data = await request.json()
        except Exception as exc:
            raise ServiceError("Send a JSON object.", 400) from exc
        if not isinstance(data, dict):
            raise ServiceError("Send a JSON object.", 400)
        return data

    def same_secret(left: str, right: str) -> bool:
        if len(left) != len(right):
            return False
        return secrets.compare_digest(left, right)

    def set_session(response, raw: str) -> None:
        response.set_cookie(
            SESSION_COOKIE,
            raw,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            max_age=settings.session_ttl,
            path="/",
        )

    def clear_session(response) -> None:
        response.delete_cookie(SESSION_COOKIE, path="/", samesite="lax", secure=settings.cookie_secure, httponly=True)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/session")
    def session_info(request: Request):
        database = db()
        try:
            user = user_of(request, database)
            csrf = request.cookies.get(CSRF_COOKIE) or ""
            if len(csrf) < 20:
                csrf = secrets.token_urlsafe(32)
            response = JSONResponse({"user": services.user_payload(user), "csrf": csrf})
            response.set_cookie(
                CSRF_COOKIE,
                csrf,
                httponly=True,
                secure=settings.cookie_secure,
                samesite="lax",
                max_age=settings.session_ttl,
                path="/",
            )
            return response
        finally:
            database.close()

    @app.post("/api/access-requests")
    async def access_requests(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            status = services.request_access(
                database,
                settings,
                app.state.mailer,
                name=data.get("name"),
                email=data.get("email"),
                note=data.get("note"),
                ip=client_ip(request, settings),
                now=now(),
            )
        finally:
            database.close()
        if status == "pending":
            message = "We've already received your request. You'll get an email once it's reviewed."
        else:
            message = "Request sent — you'll get an email once it's approved."
        return {"ok": True, "status": status, "message": message}

    @app.post("/api/login")
    async def login_route(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            user, raw = services.login(
                database,
                settings,
                app.state.hasher,
                app.state.dummy_hash,
                email=data.get("email"),
                password=data.get("password"),
                ip=client_ip(request, settings),
                now=now(),
            )
            response = JSONResponse({"user": services.user_payload(user)})
            set_session(response, raw)
            return response
        finally:
            database.close()

    @app.post("/api/logout")
    def logout_route(request: Request):
        check_csrf(request)
        database = db()
        try:
            end_session(database, settings, request.cookies.get(SESSION_COOKIE))
        finally:
            database.close()
        response = JSONResponse({"ok": True})
        clear_session(response)
        return response

    @app.post("/api/account/setup")
    async def setup_route(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            user, raw = services.setup_account(
                database,
                settings,
                app.state.hasher,
                token=str(data.get("token") or ""),
                password=data.get("password"),
                confirm=data.get("confirm"),
                ip=client_ip(request, settings),
                now=now(),
            )
            response = JSONResponse({"user": services.user_payload(user)})
            set_session(response, raw)
            return response
        finally:
            database.close()

    @app.post("/api/account/forgot")
    async def forgot_route(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            services.forgot_password(
                database,
                settings,
                app.state.mailer,
                app.state.hasher,
                email=data.get("email"),
                ip=client_ip(request, settings),
                now=now(),
            )
        finally:
            database.close()
        return {"ok": True, "message": "If an account exists for that email, a reset link is on the way."}

    @app.post("/api/account/reset")
    async def reset_route(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            user, raw = services.reset_password(
                database,
                settings,
                app.state.hasher,
                token=str(data.get("token") or ""),
                password=data.get("password"),
                confirm=data.get("confirm"),
                ip=client_ip(request, settings),
                now=now(),
            )
            response = JSONResponse({"user": services.user_payload(user)})
            set_session(response, raw)
            return response
        finally:
            database.close()

    @app.post("/api/decide")
    async def decide_route(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            status = services.decide_with_token(
                database,
                settings,
                app.state.mailer,
                token=str(data.get("token") or ""),
                action=str(data.get("action") or ""),
                ip=client_ip(request, settings),
                now=now(),
            )
        finally:
            database.close()
        return {"ok": True, "status": status}

    @app.get("/api/me/routes")
    def get_routes(request: Request):
        database = db()
        try:
            user = user_of(request, database)
            if user is None:
                raise ServiceError("Sign in required.", 401)
            return services.view_routes(database, settings, user, app.state.docs)
        finally:
            database.close()

    @app.put("/api/me/routes")
    async def put_routes(request: Request):
        data = await payload(request)
        check_csrf(request)
        database = db()
        try:
            user = user_of(request, database)
            if user is None:
                raise ServiceError("Sign in required.", 401)
            return services.save_routes(database, settings, user, data, now())
        finally:
            database.close()

    def require_admin_api(request: Request, database):
        user = user_of(request, database)
        if user is None:
            raise ServiceError("Sign in required.", 401)
        if user.role != "admin":
            raise ServiceError("Admin only.", 403)
        return user

    @app.get("/api/admin/requests")
    def admin_requests_api(request: Request):
        database = db()
        try:
            require_admin_api(request, database)
            return {"requests": services.list_requests(database)}
        finally:
            database.close()

    @app.post("/api/admin/requests/{request_id}/approve")
    def admin_approve(request_id: str, request: Request):
        check_csrf(request)
        database = db()
        try:
            require_admin_api(request, database)
            services.approve_request(database, settings, app.state.mailer, request_id, now())
        finally:
            database.close()
        return {"ok": True}

    @app.post("/api/admin/requests/{request_id}/deny")
    def admin_deny(request_id: str, request: Request):
        check_csrf(request)
        database = db()
        try:
            require_admin_api(request, database)
            services.deny_request(database, settings, app.state.mailer, request_id, now())
        finally:
            database.close()
        return {"ok": True}

    @app.post("/api/admin/requests/{request_id}/resend")
    def admin_resend(request_id: str, request: Request):
        check_csrf(request)
        database = db()
        try:
            require_admin_api(request, database)
            services.resend_setup_email(database, settings, app.state.mailer, request_id, now())
        finally:
            database.close()
        return {"ok": True, "message": "Setup email sent."}

    @app.get("/api/admin/queue")
    def admin_queue(request: Request):
        database = db()
        try:
            require_admin_api(request, database)
            document = services.load_document(
                settings,
                app.state.docs,
                "queue",
                "queue.json",
                settings.queue_source_url,
            )
            return document or {"legs": []}
        finally:
            database.close()

    def scraper_ok(request: Request) -> None:
        expected = settings.scraper_token
        if not expected:
            raise ServiceError("Scraper access is not configured.", 503)
        header = request.headers.get("authorization") or ""
        if not header.startswith("Bearer ") or not same_secret(header[7:], expected):
            raise ServiceError("Unauthorized.", 401)

    @app.post("/api/internal/jobs/claim")
    async def claim(request: Request):
        scraper_ok(request)
        data = await payload(request)
        try:
            limit = int(data.get("limit") or 1)
        except (TypeError, ValueError) as exc:
            raise ServiceError("limit must be a number.", 400) from exc
        database = db()
        try:
            jobs = services.claim_jobs(
                database,
                str(data.get("origin") or ""),
                limit,
                now(),
                _exclude_ids(data.get("exclude")),
            )
        finally:
            database.close()
        return {"jobs": jobs}

    @app.post("/api/internal/jobs/{job_id}/complete")
    async def complete(job_id: str, request: Request):
        scraper_ok(request)
        data = await payload(request)
        database = db()
        try:
            services.complete_job(database, job_id, data.get("searches"), now())
        finally:
            database.close()
        return {"ok": True}

    @app.post("/api/internal/jobs/{job_id}/fail")
    async def fail(job_id: str, request: Request):
        scraper_ok(request)
        data = await payload(request)
        database = db()
        try:
            services.fail_job(database, job_id, str(data.get("error") or ""), now())
        finally:
            database.close()
        return {"ok": True}

    def gate_user(request: Request):
        database = db()
        try:
            user = user_of(request, database)
        finally:
            database.close()
        if user is None:
            return RedirectResponse("/login?next=/me", status_code=303)
        return None

    def gate_admin(request: Request, next_path: str):
        database = db()
        try:
            user = user_of(request, database)
        finally:
            database.close()
        if user is None:
            return RedirectResponse(f"/login?next={quote(next_path, safe='')}", status_code=303)
        if user.role != "admin":
            return HTMLResponse(html.forbidden_page(), status_code=403)
        return None

    @app.get("/login")
    def login_page():
        return HTMLResponse(html.login_page())

    @app.get("/request")
    def request_page():
        return HTMLResponse(html.request_page())

    @app.get("/account/forgot")
    def forgot_page():
        return HTMLResponse(html.forgot_page())

    @app.get("/account/setup")
    def setup_page():
        return HTMLResponse(html.setup_page())

    @app.get("/account/reset")
    def reset_page():
        return HTMLResponse(html.reset_page())

    @app.get("/me")
    def me_page(request: Request):
        blocked = gate_user(request)
        if blocked is not None:
            return blocked
        return HTMLResponse(html.me_page())

    @app.get("/admin")
    def admin_page(request: Request):
        blocked = gate_admin(request, "/admin")
        if blocked is not None:
            return blocked
        return HTMLResponse(html.admin_home())

    @app.get("/admin/requests")
    def admin_requests_page(request: Request):
        blocked = gate_admin(request, "/admin/requests")
        if blocked is not None:
            return blocked
        return HTMLResponse(html.admin_requests_page())

    @app.get("/admin/queue")
    def admin_queue_page(request: Request):
        blocked = gate_admin(request, "/admin/queue")
        if blocked is not None:
            return blocked
        return HTMLResponse(html.admin_queue_page())

    @app.get("/decide/{token}")
    def decide_page(token: str, request: Request):
        database = db()
        try:
            try:
                row = services.describe_decision(database, settings, token, now())
            except ServiceError as exc:
                return HTMLResponse(html.invalid_link(exc.message), status_code=exc.status)
            action = request.query_params.get("action") or ""
            return HTMLResponse(html.decide_page(row.name, row.email, row.note, token, action))
        finally:
            database.close()

    if settings.site_dir.exists():
        app.mount("/", PublicFiles(directory=str(settings.site_dir), html=True), name="site")
    return app

