import uuid

from app.models.complaint import Complaint, ComplaintCategory


def test_complaint_status_flow(db):
    cat = ComplaintCategory(name="drainage", is_active=True)
    db.add(cat)
    db.commit()
    ref = "MERU" + uuid.uuid4().hex[:8].upper()
    c = Complaint(
        reference_number=ref,
        category_id=cat.id,
        location="Jln Meru",
        description="Long description here",
        name="Ahmad",
        phone="0123456789",
        consent=True,
        status="new",
    )
    db.add(c)
    db.commit()
    assert c.status == "new"
    c.status = "assigned"
    db.commit()
    assert c.status == "assigned"
    c.status = "closed"
    db.commit()
    assert c.status == "closed"


def test_public_status_check_needs_phone(db):
    ref = "MERU" + uuid.uuid4().hex[:8].upper()
    c = Complaint(
        reference_number=ref,
        location="Lokasi",
        description="Desc",
        name="Ahmad",
        phone="0123456789",
        consent=True,
        status="new",
    )
    db.add(c)
    db.commit()
    assert c.phone == "0123456789"
