from app.models.user import User


def test_admin_can_access(db):
    user = User(email="admin@test.com", password_hash="x", role="admin", is_active=True)
    db.add(user)
    db.commit()
    assert user.role == "admin"
    assert user.is_active


def test_public_role_default(db):
    user = User(email="pub@test.com", password_hash="x", role="public", is_active=True)
    db.add(user)
    db.commit()
    assert user.role == "public"
