"""Seed default accounts and a baseline batch rule so the API is usable."""
from sqlalchemy import select

from app import config
from app.database import SessionLocal
from app.models import BatchRule, Crew, User
from app.security import hash_password


def seed_defaults() -> None:
    db = SessionLocal()
    try:
        # default crew for kitchen staff
        crew = db.scalars(select(Crew).where(Crew.code == "CREW-A")).first()
        if crew is None:
            crew = Crew(name="甲班组", code="CREW-A", leader="张组长", handling_timeout_hours=12)
            db.add(crew)
            db.flush()

        defaults = [
            {"username": "admin", "password": "admin123", "role": config.ROLE_ADMIN,
             "full_name": "系统管理员", "crew_id": None},
            {"username": "kitchen", "password": "kitchen123", "role": config.ROLE_KITCHEN,
             "full_name": "后厨员工", "crew_id": crew.id},
            {"username": "inspector", "password": "inspector123", "role": config.ROLE_INSPECTOR,
             "full_name": "抽检员", "crew_id": None},
        ]
        for d in defaults:
            exists = db.scalars(select(User).where(User.username == d["username"])).first()
            if exists is None:
                db.add(User(
                    username=d["username"],
                    hashed_password=hash_password(d["password"]),
                    role=d["role"],
                    full_name=d["full_name"],
                    crew_id=d["crew_id"],
                ))

        # baseline batch rule / hygiene standard
        rule = db.scalars(select(BatchRule)).first()
        if rule is None:
            db.add(BatchRule(
                name="默认标准",
                number_pattern=r"^[A-Z]{2}-\d{8}-\d{3}$",
                number_description="两位线别-8位日期-3位流水, 例如 AA-20260724-001",
                min_disinfection_minutes=30,
                min_inspection_ratio=0.1,
                max_breakage_ratio=0.05,
                crew_timeout_hours=12,
            ))

        db.commit()
    finally:
        db.close()
