# MERU Connect · Pengaktifan portal

## Pangkalan data

Gunakan Python 3.12 dan pasang kebergantungan dengan `python -m pip install -r requirements.txt`.
Sediakan DATABASE_URL (pooled) dan DATABASE_URL_UNPOOLED (direct) untuk pangkalan data Neon yang sama. DATABASE_URL_DIRECT juga diterima untuk migrasi dan diutamakan. Gunakan branch pembangunan untuk ujian. Jangan masukkan rahsia dalam GitHub.

Jalankan `python -m alembic current` terlebih dahulu. Skema baharu menggunakan `python -m alembic upgrade head` untuk mencipta jadual dan lima kategori. Jika jadual lama wujud tanpa sejarah Alembic, semak dan selaraskan dahulu. Semak `python -m alembic current` untuk mc001. Uji dengan `python -m pytest tests/test_portal.py`. Ujian menggunakan data sementara dan e-mel simulasi.

## Pentadbir pertama

1. Tetapkan ADMIN_EMAIL di Vercel. Gunakan pengurus kata laluan untuk menjana ADMIN_SETUP_KEY rawak sekurang-kurangnya 32 aksara. Simpan sebagai Sensitive pada persekitaran sasaran dan deploy semula.
2. Buka /admin/setup melalui HTTPS pada domain deployment tersebut. Masukkan alamat e-mel yang ditetapkan, kunci dan kata laluan baharu sekurang-kurangnya 14 aksara. Hanya akaun pertama boleh diaktifkan melalui portal.
3. Buang ADMIN_SETUP_KEY dan deploy semula. Gunakan /admin/login. Sesi tamat selepas 30 minit. Alternatif pada komputer dipercayai dengan DATABASE_URL yang betul ialah `python -m app.create_admin`.
4. Portal menggunakan kuki sesi peranti dan semakan Origin. API lama /api/auth dan bacaan atau perubahan melalui token lama tidak didaftarkan. Gunakan portal untuk pentadbiran. POST /api/complaints/ dan POST /api/complaints/status kekal tersedia.

## Notifikasi Gmail

1. Log masuk ke https://script.google.com dengan akaun penghantar. Buat projek, salin integrations/Meru.gs dan simpan. Dalam Project Settings → Script Properties tambah ADMIN_EMAIL dan EMAIL_WEBHOOK_SECRET. Gunakan rahsia rawak baharu sekurang-kurangnya 32 aksara, berbeza daripada kunci pengaktifan.
2. Jalankan authorize dan benarkan penghantaran e-mel. Deploy → New deployment → Web app. Pilih Execute as Me dan akses Anyone untuk permintaan HTTPS daripada pelayan Vercel. Skrip menyemak rahsia dan mengehadkan penerima kepada alamat yang ditetapkan.
3. Dalam Vercel tetapkan GOOGLE_SCRIPT_URL kepada URL deployment berakhir /exec dan EMAIL_WEBHOOK_SECRET yang sama sebagai Sensitive. Pastikan ADMIN_EMAIL sepadan. Deploy semula.
4. Hantar satu aduan ujian tanpa data peribadi. Pastikan nombor rujukan wujud dalam dashboard dan semak peti masuk. Jika gagal, buka rekod dan tekan Cuba hantar semula. Status Dihantar bermaksud MailApp menerima permintaan. Semak peti masuk untuk mengesahkan penerimaan. Tiada penghantaran semula berjadual. Cache membantu mengurangkan pendua tetapi tidak menjamin penghantaran sekali sahaja.

Foto pilihan sehingga 4 MB dan 20 MP ditukar kepada JPEG sehingga 1400 piksel dan disimpan dalam Neon. Pantau saiz storan. Paparan Aktiviti masih menggunakan data contoh. Gunakan data ujian sahaja dalam Preview.
