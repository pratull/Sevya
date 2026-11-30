from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.bookings.router import router as bookings_router
from app.modules.employee_applications.router import router as employee_applications_router
from app.modules.employees.router import router as employees_router
from app.modules.location.router import router as location_router
from app.modules.notifications.router import router as notifications_router
from app.modules.organizations.router import router as organizations_router
from app.modules.payments.router import router as payments_router
from app.modules.services.router import router as services_router
from app.modules.storage.router import router as storage_router
from app.modules.users.router import router as users_router


api_router = APIRouter()

api_router.include_router(
    auth_router,
    prefix="/auth",
    tags=["Authentication"],
)

api_router.include_router(
    users_router,
    prefix="/users",
    tags=["Users"],
)

api_router.include_router(
    employees_router,
    prefix="/employees",
    tags=["Employees"],
)

api_router.include_router(
    services_router,
    prefix="/services",
    tags=["Services"],
)

api_router.include_router(
    bookings_router,
    prefix="/bookings",
    tags=["Bookings"],
)

api_router.include_router(
    payments_router,
    prefix="/payments",
    tags=["Payments"],
)

api_router.include_router(
    employee_applications_router,
    prefix="/employee-applications",
    tags=["Employee Applications"],
)

api_router.include_router(
    storage_router,
    prefix="/storage",
    tags=["Storage"],
)

api_router.include_router(
    location_router,
    prefix="/location",
    tags=["Location & Tracking"],
)

api_router.include_router(
    notifications_router,
    prefix="/notifications",
    tags=["Notifications"],
)

api_router.include_router(
    organizations_router,
    prefix="/organizations",
    tags=["Organizations"],
)