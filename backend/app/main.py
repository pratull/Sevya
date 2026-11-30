from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import Base, engine
import app.modules.audit.models  # noqa: F401
import app.modules.auth.models  # noqa: F401  Ensure ORM models are registered on Base.metadata
import app.modules.bookings.models  # noqa: F401
import app.modules.employee_applications.models  # noqa: F401
import app.modules.employees.models  # noqa: F401
import app.modules.location.models  # noqa: F401
import app.modules.notifications.models  # noqa: F401
import app.modules.organizations.models  # noqa: F401
import app.modules.payments.models  # noqa: F401
import app.modules.services.models  # noqa: F401
import app.modules.storage.models  # noqa: F401


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Sevya MVP Backend",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX,
)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
    }