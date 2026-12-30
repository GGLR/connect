"""Run with python -m app.create_admin on a trusted machine."""

import asyncio
from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import _get_session_factory
from app.models.portal import AdminFactor
from app.models.user import User
from app.services.admin_mfa import code_hash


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
        activation = getpass(
            "Kod pengaktifan 2FA rawak daripada pengurus kata laluan (32+ aksara): "
        )
        if len(activation.strip().replace("-", "").replace(" ", "")) < 32:
            raise SystemExit("Kod terlalu pendek.")
        user = User(email=email, password_hash=hash_password(password), role="admin")
        db.add(user)
        await db.flush()
        db.add(AdminFactor(user_id=user.id, activation_hash=code_hash(activation)))
        await db.commit()
        print("Akaun admin berjaya dicipta.")


if __name__ == "__main__":
    asyncio.run(main())
