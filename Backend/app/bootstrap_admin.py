"""Create the first administrator interactively; run only on a trusted host."""
from getpass import getpass
from sqlalchemy import select
from .db import Base, SessionLocal, engine
from .models import Role, User
from .security import hash_password

Base.metadata.create_all(bind=engine)
email = input("Admin email: ").strip().lower()
name = input("Admin full name: ").strip()
password = getpass("Initial password (12+ chars): ")
with SessionLocal() as db:
    if db.scalar(select(User).where(User.role == Role.ADMIN)):
        raise SystemExit("An administrator already exists; refusing to create another bootstrap admin.")
    user = User(email=email, full_name=name, role=Role.ADMIN, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    print(f"Created admin account {user.email}. Sign in immediately and enroll MFA.")
