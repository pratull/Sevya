"""Idempotent seed script for core Sevya MVP services."""
from decimal import Decimal
import sys

sys.path.insert(0, "/mnt/e/sevya-mvp/backend")

from app.core.database import SessionLocal
from app.modules.services.models import Service
from sqlalchemy import select


DEFAULT_SERVICES = [
    {
        "name": "Hospital & Appointment Assistance",
        "slug": "hospital-appointment-assistance",
        "short_description": "Trained companion for doctor consultations, lab tests, and hospital discharge.",
        "description": "End-to-end non-medical support for hospital visits including check-in, wheel-chair coordination, pharmacy pickup, and family updates.",
        "category": "Hospital Assistance",
        "base_price": Decimal("799.00"),
        "estimated_duration_minutes": 180,
        "terms_and_conditions": "Non-medical assistance only. Waiting beyond 3 hours is billed hourly.",
    },
    {
        "name": "Assisted Transportation",
        "slug": "assisted-transportation",
        "short_description": "Safe door-to-door accompanied travel for clinic visits, banks, and family events.",
        "description": "Accompanied travel support with a verified Sevya partner ensuring comfort, punctuality, and safe return home.",
        "category": "Travel Assistance",
        "base_price": Decimal("599.00"),
        "estimated_duration_minutes": 120,
        "terms_and_conditions": "Cab or transit fare is separate unless bundled.",
    },
    {
        "name": "Everyday Errands",
        "slug": "everyday-errands",
        "short_description": "Reliable help for grocery shopping, medicine refills, and bill payments.",
        "description": "Verified partner assists with or completes daily household errands with transparent receipts.",
        "category": "Daily Assistance",
        "base_price": Decimal("399.00"),
        "estimated_duration_minutes": 90,
        "terms_and_conditions": "Item costs are paid directly by the customer.",
    },
    {
        "name": "Home Assistance",
        "slug": "home-assistance",
        "short_description": "Respectful in-home help for organizing, light chores, and tech setup.",
        "description": "Support around the house including organizing rooms, device setup, and coordinating home maintenance.",
        "category": "Daily Assistance",
        "base_price": Decimal("499.00"),
        "estimated_duration_minutes": 120,
        "terms_and_conditions": "Includes non-clinical household assistance only.",
    },
    {
        "name": "Companionship",
        "slug": "companionship",
        "short_description": "Warm, engaging company for walks, reading, conversations, and social outings.",
        "description": "Dedicated companion for quality time, evening walks, board games, or attending community events.",
        "category": "Other",
        "base_price": Decimal("449.00"),
        "estimated_duration_minutes": 120,
        "terms_and_conditions": "Scheduled in minimum 2-hour sessions.",
    },
]


def seed() -> None:
    db = SessionLocal()
    added = 0
    for svc in DEFAULT_SERVICES:
        exists = db.scalar(select(Service).where(Service.slug == svc["slug"]))
        if not exists:
            db.add(Service(**svc, is_active=True, is_bookable=True))
            added += 1
    db.commit()
    db.close()
    print(f"Seeded {added} new Sevya service(s).")


if __name__ == "__main__":
    seed()
