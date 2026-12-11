from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from . import models
from .config import settings
from .db import Base, engine
from .api import access_codes, admin, auth, dashboard, papers, questions
from .rate_limit import limiter

app = FastAPI(title="Ghost Paper API", version="0.1.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def configured_cors_origins() -> list[str]:
    """Allow configured origins and the equivalent IPv4 loopback origin locally."""
    origins: set[str] = set()
    for configured_origin in settings.allowed_origins.split(","):
        origin = configured_origin.strip().rstrip("/")
        if not origin:
            continue
        origins.add(origin)
        parsed = urlsplit(origin)
        if parsed.hostname == "localhost":
            netloc = parsed.netloc.replace("localhost", "127.0.0.1", 1)
            origins.add(urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)))
        elif parsed.hostname == "127.0.0.1":
            netloc = parsed.netloc.replace("127.0.0.1", "localhost", 1)
            origins.add(urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)))
    return sorted(origins)


app.add_middleware(CORSMiddleware, allow_origins=configured_cors_origins(),
                   allow_credentials=True, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
app.include_router(auth.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(questions.router, prefix="/api")
app.include_router(papers.router, prefix="/api")
app.include_router(access_codes.router, prefix="/api")


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.on_event("startup")
def create_dev_schema():
    # Development convenience only. Replace with Alembic migrations for deployments.
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/")
def root():
    return {"message": "Ghost Paper API is running."}
