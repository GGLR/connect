from sqlalchemy import select

from app.models.welfare import Budget, IncomeExpense


def test_finance_totals(db):
    db.add_all(
        [
            IncomeExpense(
                type="income",
                amount=1000.00,
                category="CSR",
                description="Sponsor",
                area="Taman Meru Indah",
                date="2027-01-01",
            ),
            IncomeExpense(
                type="expense",
                amount=300.00,
                category="Peralatan",
                description="Beli kerusi",
                area="Taman Meru Indah",
                date="2027-01-05",
            ),
        ]
    )
    db.commit()
    income = sum(
        e.amount
        for e in db.scalars(select(IncomeExpense).filter_by(type="income")).all()
    )
    expense = sum(
        e.amount
        for e in db.scalars(select(IncomeExpense).filter_by(type="expense")).all()
    )
    assert income == 1000.00
    assert expense == 300.00


def test_budget_2027_total(db):
    b = Budget(area="Taman Meru Indah", year=2027, total_amount=36000.00)
    db.add(b)
    db.commit()
    assert b.total_amount == 36000.00
