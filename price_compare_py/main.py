import asyncio
import hashlib
import os
import re
from contextlib import asynccontextmanager
from typing import Optional

from dotenv import load_dotenv

load_dotenv()  # must run before local imports that read env vars at module level

from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

import database
import instant
from scrapers.amazon import scrape_amazon
from scrapers.aliexpress import scrape_aliexpress
from scrapers.jumia import scrape_jumia
from scrapers.kilimall import scrape_kilimall

# ── App setup ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    yield

app = FastAPI(title="Digital Bargain", lifespan=lifespan)

_SCRAPER_MAP = {
    "jumia":      scrape_jumia,
    "kilimall":   scrape_kilimall,
    "amazon":     scrape_amazon,
    "aliexpress": scrape_aliexpress,
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SECRET_KEY", "dev-secret-change-me"),
    max_age=60 * 60 * 24 * 7,
)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ── Helpers ───────────────────────────────────────────────────────────────────

def flash(request: Request, msg: str) -> None:
    request.session["_flash"] = msg


def pop_flash(request: Request) -> Optional[str]:
    return request.session.pop("_flash", None)


def _sanitise(q: str) -> str:
    return re.sub(r"[^\w\s\-.,']", "", q.strip())[:150]


def _admin_ok(request: Request) -> bool:
    return request.session.get("admin") is True


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    user = request.session.get("user")
    history = []
    if user:
        history = await instant.get_user_searches(user["id"])
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"user": user, "history": history, "message": pop_flash(request)},
    )


@app.get("/auth/code", response_class=HTMLResponse)
async def code_page(request: Request):
    email = request.session.get("pending_email")
    if not email:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="code.html",
        context={"email": email, "message": pop_flash(request)},
    )


# ── Compare API ───────────────────────────────────────────────────────────────

@app.get("/api/compare")
async def compare(request: Request, background_tasks: BackgroundTasks, q: str = ""):
    q = _sanitise(q)
    if not q:
        return JSONResponse({"message": "Please enter a product name."}, status_code=400)

    user = request.session.get("user")

    # Serve from cache when available
    cached = database.get_cached(q)
    if cached:
        background_tasks.add_task(
            database.log_search,
            q, cached["result_count"],
            cached["cheapest_price"], cached["cheapest_platform"],
            user.get("email") if user else None, True,
        )
        results = cached["results"]
        return JSONResponse({
            "query": q,
            "results": results,
            "cheapest": results[0] if results else {},
            "cached": True,
        })

    # Build list of scraper coroutines for enabled platforms only
    enabled = {p["slug"] for p in database.get_platforms() if p["enabled"]}
    tasks = [
        asyncio.to_thread(fn, q)
        for slug, fn in _SCRAPER_MAP.items()
        if slug in enabled
    ]
    if not tasks:
        return JSONResponse(
            {"message": "No platforms are currently enabled. Check the admin panel."},
            status_code=503,
        )

    gathered = await asyncio.gather(*tasks, return_exceptions=True)
    all_results = [item for batch in gathered if isinstance(batch, list) for item in batch]
    all_results.sort(key=lambda x: x["price"])

    if not all_results:
        return JSONResponse(
            {"message": "No results found. Try a different search term."},
            status_code=404,
        )

    cheapest = all_results[0]

    # Cache results and log search in the background
    background_tasks.add_task(database.set_cache, q, all_results)
    background_tasks.add_task(
        database.log_search,
        q, len(all_results), cheapest["price"], cheapest["platform"],
        user.get("email") if user else None, False,
    )
    if user:
        background_tasks.add_task(
            instant.save_search,
            user["id"], q, len(all_results), cheapest["price"], cheapest["platform"],
        )

    return JSONResponse({
        "query": q,
        "results": all_results,
        "cheapest": cheapest,
        "cached": False,
    })


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.post("/auth/send-code")
async def send_code(request: Request, email: str = Form(...)):
    result = await instant.send_magic_code(email.strip().lower())
    if "error" in result:
        flash(request, f"Could not send code: {result.get('message', 'Unknown error')}")
        return RedirectResponse("/", status_code=303)
    request.session["pending_email"] = email.strip().lower()
    return RedirectResponse("/auth/code", status_code=303)


@app.post("/auth/verify-code")
async def verify_code(request: Request, code: str = Form(...)):
    email = request.session.get("pending_email")
    if not email:
        return RedirectResponse("/", status_code=303)

    result = await instant.verify_magic_code(email, code.strip())

    # Error from a non-200 response — wrong or expired code
    if result.get("error") and not result.get("ok"):
        flash(request, "Invalid or expired code. Please try again.")
        return RedirectResponse("/auth/code", status_code=303)

    # InstantDB may return the user object in the body, or just 200 + empty body.
    # Either way, the code was accepted — build the session from what we have.
    user_data = result.get("user") or {}
    user_id = user_data.get("id") or hashlib.md5(email.encode()).hexdigest()
    user_email = user_data.get("email") or email

    request.session["user"] = {"id": user_id, "email": user_email}
    request.session.pop("pending_email", None)
    flash(request, f"Welcome, {user_email}!")
    return RedirectResponse("/", status_code=303)


@app.post("/auth/logout")
async def logout(request: Request):
    request.session.pop("user", None)
    return RedirectResponse("/", status_code=303)


# ── Admin ─────────────────────────────────────────────────────────────────────

@app.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "stats": database.get_stats(),
            "logs": database.get_search_logs(100),
            "platforms": database.get_platforms(),
            "message": pop_flash(request),
        },
    )


@app.get("/admin/login", response_class=HTMLResponse)
async def admin_login_page(request: Request):
    if _admin_ok(request):
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="admin_login.html",
        context={"message": pop_flash(request)},
    )


@app.post("/admin/login")
async def admin_login(request: Request, password: str = Form(...)):
    if password == os.environ.get("ADMIN_PASSWORD", "admin123"):
        request.session["admin"] = True
        return RedirectResponse("/admin", status_code=303)
    flash(request, "Incorrect password. Please try again.")
    return RedirectResponse("/admin/login", status_code=303)


@app.post("/admin/logout")
async def admin_logout(request: Request):
    request.session.pop("admin", None)
    return RedirectResponse("/", status_code=303)


@app.post("/admin/clear-cache")
async def admin_clear_cache(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    count = database.clear_cache()
    flash(request, f"Cache cleared: {count} entries removed.")
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/toggle/{slug}")
async def admin_toggle_platform(request: Request, slug: str):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    database.toggle_platform(slug)
    flash(request, f"Platform '{slug}' updated.")
    return RedirectResponse("/admin", status_code=303)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print("\n  Digital Bargain (Python) -> http://localhost:8000")
    print("  Admin panel             -> http://localhost:8000/admin\n")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
