"""Persona pool: a stable cast of simulated employees shared by every
source generator, so the same person shows up consistently across email,
Slack and tickets."""
from __future__ import annotations

import random
import re

from faker import Faker
from sqlalchemy.orm import Session

from app.models import Persona

fake = Faker()

DEPARTMENTS_ROLES = [
    ("Platform Engineering", ["Backend Engineer", "Staff Engineer", "Tech Lead", "SRE"]),
    ("Data & RAG", ["ML Engineer", "Data Engineer", "Applied Scientist"]),
    ("Product", ["Product Manager", "Product Analyst"]),
    ("Customer Support", ["Support Engineer", "Support Lead"]),
    ("DevOps / Infra", ["DevOps Engineer", "Infrastructure Engineer"]),
    ("QA", ["QA Engineer", "Test Automation Engineer"]),
    ("Design", ["Product Designer", "UX Researcher"]),
    ("Engineering Management", ["Engineering Manager", "Director of Engineering"]),
]


def _slack_id() -> str:
    return "U" + "".join(random.choices("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=8))


def _slugify_email(name: str) -> str:
    slug = re.sub(r"[^a-z.]", "", name.lower().replace(" ", "."))
    return f"{slug}@acmecorp.example"


def generate_personas(n: int) -> list[Persona]:
    personas: list[Persona] = []
    seen_emails: set[str] = set()
    for _ in range(n):
        name = fake.unique.name()
        email = _slugify_email(name)
        while email in seen_emails:
            email = _slugify_email(fake.unique.name())
        seen_emails.add(email)
        dept, roles = random.choice(DEPARTMENTS_ROLES)
        personas.append(
            Persona(
                full_name=name,
                email=email,
                slack_handle=name.lower().replace(" ", "."),
                slack_user_id=_slack_id(),
                role=random.choice(roles),
                department=dept,
            )
        )
    return personas


def ensure_persona_pool(db: Session, target_size: int) -> list[Persona]:
    """Idempotent: tops up the pool to `target_size` without duplicating
    existing personas. Safe to call on every startup."""
    existing = db.query(Persona).all()
    if len(existing) >= target_size:
        return existing
    fake.unique.clear()
    for p in existing:
        fake.unique.name()  # not strictly needed, kept cheap; real dedupe is via seen_emails above
    new_personas = generate_personas(target_size - len(existing))
    db.add_all(new_personas)
    db.commit()
    return db.query(Persona).all()
