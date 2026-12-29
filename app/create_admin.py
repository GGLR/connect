"""Run with python -m app.create_admin on a trusted machine."""

import asyncio
from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import _get_session_factory
from app.models.user import User


async def main():
    factory = _get_session_factory()
    if not factory:
        raise SystemExit("DATABASE_URL diperlukan.")
    email = TypeAdapter(EmailStr).validate_python(input("E-mel admin: ").strip().lower())
    password = getpass("Kata laluan (14–256 aksara): ")
    if not 14 <= len(password) <= 256 or getpass("Ulang kata laluan: ") != password:
        raise SystemExit("Semak kata laluan.")
    async with factory() as db:
        if await db.scalar(select(User).where(User.email == email)):
            raise SystemExit("Akaun sudah wujud.")
        db.add(User(email=email, password_hash=hash_password(password), role="admin"))
        await db.commit()
        print("Akaun admin berjaya dicipta.")


if __name__ == "__main__":
    asyncio.run(main())
