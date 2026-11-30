"""Idempotent seed script for SEVYA's core service offerings."""

from decimal import Decimal

from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.services.models import Service


OFFICIAL_SEVYA_SERVICES = [
    {
        "name": "Hospital Appointment & Assistance",
        "slug": "hospital-appointment-assistance",
        "short_description": "End-to-end hospital visit companion with dedicated driver assistance.",
        "description": (
            "Our trained, strictly interviewed SEVYA Care Partner accompanies your loved one "
            "from doorstep pickup (with dedicated driver assistance) through registration, doctor "
            "consultation, pharmacy pickup, and safe return home."
        ),
        "category": "Hospital Assistance",
        "base_price": Decimal("999.00"),
        "estimated_duration_minutes": 180,
        "includes_driver": True,
        "requires_live_tracking": True,
        "min_booking_days": 1,
        "booking_unit": "visit",
        "is_active": True,
        "is_bookable": True,
        "terms_and_conditions": "Includes dedicated driver-assisted pickup & drop within city limits.",
    },
    {
        "name": "Diagnostic Visit Support",
        "slug": "diagnostic-visit-support",
        "short_description": "Lab, scan, and diagnostic center accompaniment with driver assistance.",
        "description": (
            "Reliable accompaniment for blood tests, MRI/CT scans, X-rays, and health checkups "
            "with dedicated driver assistance, queue coordination, and report collection support."
        ),
        "category": "Diagnostic Support",
        "base_price": Decimal("849.00"),
        "estimated_duration_minutes": 150,
        "includes_driver": True,
        "requires_live_tracking": True,
        "min_booking_days": 1,
        "booking_unit": "visit",
        "is_active": True,
        "is_bookable": True,
        "terms_and_conditions": "Includes dedicated driver-assisted transport to and from the diagnostic centre.",
    },
    {
        "name": "Home Nurse Service",
        "slug": "home-nurse-service",
        "short_description": "Trained in-home nursing care with live tracking (minimum 1-week / 7-day booking).",
        "description": (
            "Verified, strictly interviewed Home Nurse stationed at your home for post-hospital "
            "recovery, vitals monitoring, medication schedules, and elderly nursing care. "
            "Includes real-time OpenStreetMap live partner tracking and requires a minimum 7-day (1 week) booking."
        ),
        "category": "Home Nurse Service",
        "base_price": Decimal("1499.00"),
        "estimated_duration_minutes": 480,
        "includes_driver": False,
        "requires_live_tracking": True,
        "min_booking_days": 7,
        "booking_unit": "day",
        "is_active": True,
        "is_bookable": True,
        "terms_and_conditions": "Minimum booking duration is 7 days (1 week). Live GPS tracking enabled with customer consent.",
    },
]


def seed_official_services() -> None:
    db = SessionLocal()
    try:
        for item in OFFICIAL_SEVYA_SERVICES:
            existing = db.scalar(select(Service).where(Service.slug == item["slug"]))
            if existing:
                for key, value in item.items():
                    setattr(existing, key, value)
            else:
                db.add(Service(**item))
        db.commit()
        print(f"Seeded {len(OFFICIAL_SEVYA_SERVICES)} official SEVYA services.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_official_services()
