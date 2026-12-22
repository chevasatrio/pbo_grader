# PBO Grader

Dashboard penilaian praktikum Pemrograman Berorientasi Objek (PBO) berbasis Python dan Streamlit dengan rencana fitur deteksi kemiripan antar submission. Acuan spesifikasi lengkap berada di [SRS.md](SRS.md).

## Status Pengembangan

Pengembangan dilakukan bertahap (T0 sampai T8) sesuai rencana di [SRS.md](SRS.md):

| Tahap | Cakupan | Status |
|---|---|---|
| T0 | Kerangka proyek, `.venv`, konfigurasi, gerbang password, state sesi | Selesai |
| T1 | Pembaca Excel penilaian dan validasi roster | Belum dimulai |
| T2 | Indeks penilaian, rumus skor dan huruf, simpan/muat JSON | Belum dimulai |
| T3 | Ekstraksi ZIP aman dan pencocokan submission ke NIM | Belum dimulai |
| T4 | Halaman Penilaian dan Rekap | Belum dimulai |
| T5 | Ekspor ulang Excel dengan rumus asli terjaga | Belum dimulai |
| T6 | Deteksi kemiripan kode dan laporan | Belum dimulai |
| T7 | Pemeriksaan kelengkapan kata kunci dan ekstraksi teks laporan | Belum dimulai |
| T8 | Fitur opsional dan uji penerimaan akhir | Belum dimulai |

Antarmuka saat ini berstatus *draft tanpa arahan desain* (memakai tampilan bawaan Streamlit) karena file `DESIGN.md` belum ditambahkan.

## Struktur Proyek Saat Ini

```text
pbo_grader/
├── app.py                        # Titik masuk aplikasi dan gerbang password
├── core/
│   ├── __init__.py
│   ├── auth.py                   # Pembacaan secret & verifikasi password
│   └── state.py                  # State sesi dan pengelolaan folder sementara
├── tests/
│   ├── test_app_t0.py            # Uji alur UI gerbang password (AppTest)
│   └── test_state.py             # Uji unit autentikasi dan state sesi
├── .streamlit/
│   ├── config.toml               # Konfigurasi server Streamlit (batas upload 500 MB)
│   └── secrets.example.toml      # Contoh konfigurasi secret tanpa password nyata
├── LICENSE                       # Lisensi eksklusif (All Rights Reserved)
├── requirements.txt              # Daftar pustaka dengan versi terpatok
├── SRS.md                        # Dokumen spesifikasi kebutuhan perangkat lunak
└── README.md
```

## Menjalankan Secara Lokal

Prasyarat: Python 3.11 atau lebih baru (lingkungan lokal yang teruji menggunakan Python 3.14.8).

1. Buat dan aktifkan virtual environment, lalu pasang dependensi:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Salin `.streamlit/secrets.example.toml` menjadi `.streamlit/secrets.toml`, lalu isi nilai `APP_PASSWORD` milikmu sendiri. File `.streamlit/secrets.toml` diabaikan oleh `.gitignore`.

3. Jalankan aplikasi:

   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```

4. Jalankan pengujian otomatis:

   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```

## Privasi dan Keamanan

- Repositori ini **tidak boleh** memuat data mahasiswa nyata (`.xlsx`, `.zip`, NIM, nama, maupun kode submission) ataupun rahasia seperti `.streamlit/secrets.toml`.
- Aplikasi dirancang untuk **tidak pernah mengeksekusi** kode dari submission mahasiswa.
- Folder sementara per sesi dihapus ketika tombol **Keluar** ditekan.
- Penyimpanan pada Streamlit Community Cloud bersifat tidak permanen.

## Lisensi dan Hak Cipta

**Copyright (c) 2026 chevasatrio. All Rights Reserved.**

Seluruh kode sumber, dokumentasi, dan rancangan dalam repositori ini dilindungi oleh hak cipta penuh dan bersifat **eksklusif (proprietary)**. **Dilarang keras menyalin, menduplikasi, memodifikasi, mendistribusikan, memublikasikan ulang, atau menggunakan proyek ini (sebagian maupun seluruhnya) tanpa izin tertulis sebelumnya dari pemilik hak cipta.**

Lihat rincian lengkap di file [LICENSE](LICENSE).
