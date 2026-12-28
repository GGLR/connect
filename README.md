# MERU Connect

Sistem pengurusan komuniti untuk Program Komuniti Taman Meru Indah dan Meru, Klang (tempoh perancangan 2027–2029).

## Stack

- Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic
- Jinja2 + HTMX + Tailwind, Chart.js
- Vercel (runtime Python), Vercel Blob (fail), PostgreSQL (Neon)
- pytest, ruff, GitHub Actions

## Langkah setup

1. Salin repositori ini:

   ```bash
   git clone <repo-url>
   cd meru-connect
   ```

2. Buat environnement virtual dan nyalakan:

   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. Pasang dependensi:

   ```bash
   pip install -r requirements.txt
   ```

4. Salin `.env.example` menjadi `.env` dan isi nilai yang betul:

   ```bash
   copy .env.example .env
   ```

   Isikan `DATABASE_URL`, `DATABASE_URL_DIRECT`, `SECRET_KEY`, `TURNSTILE_SECRET_KEY`, dan `VERCEL_BLOB_READ_WRITE_TOKEN`.

5. Jalankan migrasi basis data:

   ```bash
   alembic upgrade head
   ```

6. Jalankan aplikasi secara tempatan:

   ```bash
   uvicorn app.main:app --reload
   ```

7. Buka `http://localhost:8000` dalam pelayar.

## Perkhidmatan

- Aplikasi: FastAPI di Vercel (Python 3.12)
- Fail: Vercel Blob (akses swasta)
- Basis data: Postgrerol Neon (cabang pembangunan untuk pratonton, cabang produksi untuk produksi)

## Ujian

```bash
pytest
```

## Lisensi

Swasta — jangan naikkan data resident sebenar atau rahsia.
