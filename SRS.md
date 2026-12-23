# SRS: PBO Grader

Dashboard penilaian praktikum PBO dengan deteksi kemiripan. Python, Streamlit, deploy lewat GitHub ke Streamlit Community Cloud. Versi 1.0, ditulis untuk dipakai sebagai konteks vibe coding.

---

## 1. Pendahuluan

### 1.1 Tujuan

Dokumen ini menjadi acuan membangun **PBO Grader**, aplikasi web untuk asisten praktikum (asprak) dengan tiga fungsi utama:

1. Menilai submission praktikum PBO mahasiswa berdasarkan **indeks penilaian laporan praktikum yang diatur sendiri** oleh asprak.
2. Menampilkan **total nilai** tiap mahasiswa berdasarkan indeks itu.
3. Mendeteksi **kemiripan** (indikasi plagiarisme) antar submission.

Asprak cukup mengunggah Excel penilaian (dibuat dari absensi) dan ZIP submission mahasiswa, lalu mengatur indeks penilaiannya. Dokumen ini dipecah menjadi tahap kecil yang bisa diuji satu per satu (bagian 9) supaya cocok untuk vibe coding.

### 1.2 Lingkup

| Termasuk | Tidak termasuk |
|---|---|
| Upload Excel penilaian dan membaca daftar mahasiswa | Akun untuk mahasiswa atau banyak pengguna |
| Pengaturan indeks penilaian (komponen, bobot, batas huruf) | Database permanen |
| Upload ZIP submission dan pencocokan ke NIM | Menjalankan (eksekusi) kode mahasiswa |
| Penilaian per mahasiswa per praktikum dan total nilai | Integrasi dengan LMS kampus |
| Deteksi kemiripan antar submission | Pembanding ke internet atau repositori publik |
| Ekspor Excel, CSV, dan laporan kemiripan | Deteksi kode buatan AI |

### 1.3 Pengguna

Satu pengguna: asprak sebagai admin. Mahasiswa tidak membuka aplikasi ini.

### 1.4 Istilah

| Istilah | Arti |
|---|---|
| Roster | Daftar mahasiswa (No, NIM, Nama) dari Excel penilaian |
| Praktikum | Satu pertemuan penilaian, mengikuti nomor modul: 2, 3, 4, 5, 6, 7, lalu 9 sampai 14. Modul 8 tidak ada karena minggu UTS |
| Submission | Berkas yang dikumpulkan satu mahasiswa untuk satu praktikum (kode dan laporan) |
| Indeks penilaian | Aturan penilaian: komponen, bobot, aturan keterlambatan, batas huruf |
| Kemiripan | Persentase kesamaan dua submission. Ini indikasi, bukan bukti plagiarisme |
| Baseline | Kode contoh dari modul yang tidak boleh dihitung sebagai kemiripan |

---

## 2. Deskripsi Umum

### 2.1 Konteks kelas

Aplikasi dibuat untuk kelas SS1DS-04-REG-01 (PBO, S1 Sains Data Kampus Surabaya, Ganjil 2026/2027, 36 mahasiswa), tetapi dirancang bisa dipakai untuk kelas lain dengan Excel berformat sama. Excel penilaian dibuat dari absensi kelas, berisi satu sheet bernama `Nilai Praktikum` dengan struktur berikut:

| Bagian | Letak |
|---|---|
| Info kelas | B1:C5 (Mata Kuliah, Kode Kelas, Program Studi, Semester/TA, Ruang) |
| Baris judul | Baris 7 (`Praktikum 2` dan seterusnya) dan baris 8 (judul modul) |
| Data mahasiswa | Mulai baris 9. Kolom A: No, B: NIM (teks), C: Nama Mahasiswa |
| Kolom nilai | D sampai O: 12 praktikum (2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14). Sel input berwarna kuning muda |
| Kolom hitung | P: Jumlah Dinilai, Q: Total, R: Rata-rata (yang dinilai), S: Rata-rata (12 praktikum). Berisi rumus |
| Baris bawah | Rata-rata kelas |

Aplikasi harus menemukan kolom lewat **teks judul** (`NIM`, `Nama Mahasiswa`, `Praktikum N`), bukan lewat posisi tetap. NIM dan nama dibaca apa adanya: tidak boleh diubah, dipotong, atau dihilangkan.

### 2.2 Alur kerja

1. Asprak masuk dengan password.
2. Mengunggah Excel penilaian. Roster tampil untuk dicek.
3. Mengatur indeks penilaian, atau memuat konfigurasi yang tersimpan.
4. Memilih praktikum, lalu mengunggah ZIP submission.
5. Memeriksa hasil pencocokan ZIP ke mahasiswa dan memperbaiki yang tidak cocok.
6. Menilai tiap mahasiswa dengan bantuan pemeriksaan otomatis.
7. Menjalankan deteksi kemiripan untuk praktikum itu.
8. Melihat rekap dan total nilai, lalu mengunduh Excel yang sudah terisi.

### 2.3 Batasan platform (Streamlit Community Cloud)

- Penyimpanan dianggap **tidak permanen**. Data bisa hilang saat aplikasi restart, jadi semua hasil harus bisa diunduh dan dimuat ulang (FR-03, FR-82).
- Batas upload bawaan `st.file_uploader` adalah 200 MB per berkas. Dapat diubah lewat `server.maxUploadSize` di `.streamlit/config.toml`.
- Sumber daya server terbatas. Proses ZIP dan kemiripan harus hemat memori: baca berkas bertahap, jangan memuat semuanya sekaligus.
- Alamat aplikasi bisa dibuka siapa pun yang mengetahuinya, jadi akses wajib dilindungi password (FR-01).

### 2.4 Asumsi

- Nama berkas atau folder submission memuat **NIM 12 digit**, misalnya `103102400001_NamaMahasiswa.zip`.
- Satu ZIP utama per praktikum, berisi satu ZIP atau satu folder per mahasiswa.
- Kode yang dinilai: `.java`, `.jsp`, `.html`, `.sql`. Laporan: `.pdf`, `.docx`, `.md`.
- Antarmuka berbahasa Indonesia.

---

## 3. Persyaratan Fungsional

Prioritas memakai MoSCoW: **M** wajib, **S** sebaiknya ada, **C** opsional.

### 3.1 Akses dan sesi

| ID | Kebutuhan | P |
|---|---|---|
| FR-01 | Halaman awal meminta password yang dibaca dari `st.secrets["APP_PASSWORD"]`. Tanpa password benar, halaman lain tidak tampil | M |
| FR-02 | Tombol Keluar menghapus `st.session_state` dan folder sementara | M |
| FR-03 | Seluruh sesi kerja (indeks, nilai, pencocokan, penandaan kemiripan) bisa diunduh sebagai satu JSON dan dimuat ulang | M |

### 3.2 Excel penilaian dan roster

| ID | Kebutuhan | P |
|---|---|---|
| FR-10 | Upload `.xlsx`, dibaca dengan openpyxl | M |
| FR-11 | Menemukan baris judul dan kolom otomatis (`NIM`, `Nama Mahasiswa`, `Praktikum N`). Bila tidak ketemu, tampilkan pesan yang menyebut apa yang dicari | M |
| FR-12 | Pratinjau roster dan jumlah mahasiswa. NIM selalu diperlakukan sebagai teks | M |
| FR-13 | Validasi: NIM ganda, NIM bukan 12 digit, nama kosong. Tampilkan peringatan, jangan hapus atau ubah data diam-diam | M |
| FR-14 | Daftar praktikum diambil dari kolom judul, sehingga Modul 8 otomatis tidak muncul | M |
| FR-15 | Nilai yang sudah ada di Excel dimuat sebagai nilai awal | S |

### 3.3 Indeks penilaian

| ID | Kebutuhan | P |
|---|---|---|
| FR-20 | Komponen penilaian: nama, bobot (persen), nilai maksimum. Bisa tambah, ubah, hapus. Total bobot harus 100. Bila tidak, tampilkan peringatan dan nonaktifkan perhitungan | M |
| FR-21 | Preset komponen laporan praktikum yang bisa diedit. Contoh awal: Pendahuluan dan tujuan, Implementasi kode, Hasil dan tangkapan layar, Analisis, Kesimpulan. Bobot awal hanya contoh, asprak yang menentukan | M |
| FR-22 | Indeks diatur umum untuk semua praktikum, lalu bisa ditimpa per praktikum | M |
| FR-23 | Bobot tiap praktikum terhadap nilai akhir. Awalnya sama rata, bisa diubah | M |
| FR-24 | Aturan keterlambatan: tanpa denda, atau denda persen per hari dengan batas maksimal, dengan tenggat per praktikum. Waktu pengumpulan dibaca dari tanggal berkas di ZIP bila ada dan bisa diubah manual (tanggal berkas tidak selalu akurat) | S |
| FR-25 | Mahasiswa tanpa submission: pilih dinilai 0 atau dikosongkan | M |
| FR-26 | Batas nilai huruf yang bisa diedit. Isi awal hanyalah contoh, sesuaikan dengan ketentuan perkuliahan | M |
| FR-27 | Konfigurasi indeks bisa diunduh dan dimuat sebagai JSON (contoh di bagian 6.2) | M |

### 3.4 Upload dan pencocokan submission

| ID | Kebutuhan | P |
|---|---|---|
| FR-30 | Pilih praktikum, lalu unggah satu ZIP | M |
| FR-31 | Ekstrak aman ke folder sementara: tolak path traversal (`../`, path absolut), batasi jumlah berkas, total ukuran setelah ekstrak, dan kedalaman ZIP bersarang. Semua batas bisa diatur dan punya nilai awal | M |
| FR-32 | Dukung ZIP di dalam ZIP sampai kedalaman yang dibatasi | M |
| FR-33 | Abaikan `__MACOSX`, `.DS_Store`, `.git`, `target`, `nbproject`, dan berkas biner yang tidak dinilai | M |
| FR-34 | Cocokkan tiap submission ke mahasiswa lewat NIM 12 digit di nama berkas atau folder. Bila gagal, coba kecocokan nama (rapidfuzz) dan tandai **perlu konfirmasi** | M |
| FR-35 | Tabel pencocokan dengan status Cocok, Perlu konfirmasi, Tidak cocok, Ganda. Asprak bisa menetapkan manual lewat dropdown | M |
| FR-36 | Daftar mahasiswa yang belum mengumpulkan | M |
| FR-37 | Submission ganda untuk satu NIM: asprak memilih yang dipakai | M |
| FR-38 | Hasil ekstrak hanya hidup selama sesi dan dihapus saat Keluar | M |

### 3.5 Penilaian

| ID | Kebutuhan | P |
|---|---|---|
| FR-40 | Ringkasan per submission: daftar berkas, jumlah baris kode, ada atau tidaknya laporan | M |
| FR-41 | Pemeriksaan kelengkapan otomatis dari daftar kata kunci atau berkas wajib per praktikum yang diatur asprak. Contoh Modul 10: `try`, `catch`, `Scanner`. Hasilnya saran, bukan nilai final | S |
| FR-42 | Penampil berkas: kode dengan penyorotan sintaks (`st.code`), laporan PDF dan DOCX diambil teksnya (pypdf, python-docx) | M |
| FR-43 | Form nilai: isi nilai tiap komponen (0 sampai nilai maksimum), catatan, tombol Simpan dan Lanjut ke mahasiswa berikutnya | M |
| FR-44 | Skor praktikum dihitung otomatis dari komponen, bobot, dan denda (rumus di bagian 8) | M |
| FR-45 | Tabel penilaian cepat (`st.data_editor`) untuk mengisi banyak mahasiswa sekaligus | S |
| FR-46 | Status per mahasiswa: Belum dinilai, Sudah dinilai, Tidak mengumpulkan, Perlu ditinjau (dari kemiripan) | M |
| FR-47 | Kompilasi Java untuk memeriksa error sintaks. Hanya compile dengan batas waktu, **tidak pernah menjalankan** kode mahasiswa. Butuh JDK lewat `packages.txt` | C |

### 3.6 Total nilai dan rekap

| ID | Kebutuhan | P |
|---|---|---|
| FR-50 | Nilai akhir per mahasiswa = rata-rata berbobot skor praktikum (bagian 8), ditampilkan bersama huruf | M |
| FR-51 | Tabel rekap mahasiswa x praktikum yang bisa disortir dan difilter | M |
| FR-52 | Statistik: rata-rata, median, tertinggi, terendah, sebaran huruf. Per praktikum dan keseluruhan | M |
| FR-53 | Grafik: histogram sebaran nilai dan rata-rata per praktikum | S |
| FR-54 | Kartu detail satu mahasiswa: skor tiap praktikum, komponen, catatan, status kemiripan | S |
| FR-55 | Perlakuan praktikum kosong mengikuti pilihan di FR-25 | M |

### 3.7 Deteksi kemiripan

| ID | Kebutuhan | P |
|---|---|---|
| FR-60 | Dijalankan per praktikum. Membandingkan semua pasangan mahasiswa yang punya submission di praktikum itu (36 mahasiswa menghasilkan 630 pasangan) | M |
| FR-61 | Yang dibandingkan hanya berkas kode (`.java`, `.jsp`, `.html`, `.sql`) dan teks laporan. Berkas biner diabaikan | M |
| FR-62 | Normalisasi kode sebelum dibandingkan: buang komentar dan spasi, samakan huruf besar kecil, ganti nama variabel dan method menjadi penanda umum (supaya sekadar ganti nama tetap terdeteksi), opsi abaikan isi string. Tokenisasi memakai pygments | M |
| FR-63 | Metode kode: sidik jari token n-gram dengan **winnowing** (k dan window bisa diatur, nilai awal k=5 dan w=4) | M |
| FR-64 | Skor pasangan = rata-rata dua arah dari proporsi sidik jari yang sama (A terhadap B dan B terhadap A), dihitung pada gabungan semua berkas kode kedua submission | M |
| FR-65 | Metode laporan teks: kemiripan TF-IDF cosine dan n-gram kata | S |
| FR-66 | Baseline: asprak bisa mengunggah kode contoh modul. Bagian yang cocok dengan baseline dikeluarkan dari perhitungan | M |
| FR-67 | Ambang bisa diatur. Nilai awal: 70 persen untuk **Perlu ditinjau**, 85 persen untuk **Sangat mirip**. Angka ini titik awal untuk disetel, bukan standar | M |
| FR-68 | Keluaran: heatmap matriks kemiripan, tabel pasangan teratas, dan grup (klaster) mahasiswa yang saling mirip di atas ambang | M |
| FR-69 | Detail pasangan: dua berkas ditampilkan berdampingan dengan blok yang cocok disorot | M |
| FR-70 | Penandaan pasangan oleh asprak: Wajar, Perlu ditindaklanjuti, Terbukti, plus catatan. Status ini muncul di halaman penilaian (FR-46) | M |
| FR-71 | Tidak ada pengurangan nilai otomatis. Asprak boleh memberi penyesuaian persen secara manual dan tercatat | S |
| FR-72 | Penafian selalu tampil di halaman kemiripan: skor adalah indikasi, keputusan ada pada asprak setelah memeriksa bukti | M |
| FR-73 | Opsional: bandingkan dengan ZIP arsip semester lalu | C |
| FR-74 | Ekspor laporan kemiripan (xlsx dan HTML) | S |

### 3.8 Ekspor

| ID | Kebutuhan | P |
|---|---|---|
| FR-80 | Unduh Excel penilaian: berkas asli diisi pada sel nilai praktikum, **rumus dan format dipertahankan**, NIM dan nama identik dengan input. Tambah sheet `Rekap Akhir` berisi nilai akhir dan huruf | M |
| FR-81 | Unduh CSV rekap | S |
| FR-82 | Unduh konfigurasi indeks (JSON) dan sesi (JSON) | M |
| FR-83 | Unduh umpan balik per mahasiswa dalam bentuk teks | C |

---

## 4. Persyaratan Non-Fungsional

| Kategori | Kebutuhan |
|---|---|
| Keamanan berkas | Tolak zip slip, batasi jumlah berkas, ukuran total, dan kedalaman ZIP (anti zip bomb). Tidak pernah mengeksekusi kode mahasiswa. Hapus folder sementara saat Keluar |
| Privasi | NIM, nama, dan kode mahasiswa hanya ada di memori atau folder sementara. Repositori tidak berisi data nyata. `.gitignore` menutup `*.xlsx`, `*.zip`, `tmp/`, dan `.streamlit/secrets.toml`. Repositori sebaiknya private |
| Performa | Target awal, diukur saat pengembangan: ekstrak dan pencocokan 36 submission, serta kemiripan 630 pasangan, selesai dengan indikator progres dan tidak membekukan halaman. Hasil berat disimpan dengan `st.cache_data` |
| Keandalan | Aksi yang menimpa data (hapus sesi, timpa nilai) meminta konfirmasi. Error ditampilkan sebagai pesan yang bisa dipahami, bukan stack trace |
| Kegunaan | UI berbahasa Indonesia. Tiap halaman punya tiga keadaan: **kosong** (apa yang harus dilakukan), **memuat** (spinner atau progres), **error** (pesan dan cara memperbaiki). Bisa dipakai dengan keyboard dan kontras teks memenuhi WCAG AA (4.5:1) |
| Kompatibilitas | Python 3.11 atau lebih baru. Versi dependensi dipatok di `requirements.txt` setelah instalasi tahap T0 berhasil |
| Pemeliharaan | Logika bisnis di `core/`, terpisah dari halaman. Uji unit dengan pytest untuk parser Excel, pencocokan, perhitungan nilai, dan kemiripan |

---

## 5. Arsitektur dan Teknologi

### 5.1 Pustaka

| Pustaka | Fungsi |
|---|---|
| streamlit | UI, upload, state, secrets |
| pandas, openpyxl | Membaca roster, menulis nilai ke Excel dengan rumus tetap |
| rapidfuzz | Pencocokan nama bila NIM tidak ada |
| pygments | Tokenisasi Java, JSP, HTML, SQL untuk normalisasi kode |
| scikit-learn | TF-IDF untuk laporan (boleh diganti implementasi sendiri bila terlalu berat) |
| pypdf, python-docx | Mengambil teks laporan |
| altair | Grafik (sudah ikut Streamlit) |
| pytest | Pengujian |

Pengelompokan klaster kemiripan cukup memakai union-find buatan sendiri atau networkx.

### 5.2 Struktur repositori

```
pbo-grader/
├── app.py                    # titik masuk, gerbang password
├── pages/
│   ├── 1_Setup.py            # Excel dan indeks penilaian
│   ├── 2_Submission.py       # upload ZIP dan pencocokan
│   ├── 3_Penilaian.py
│   ├── 4_Kemiripan.py
│   └── 5_Rekap_Ekspor.py
├── core/
│   ├── excel_io.py           # baca roster, tulis nilai
│   ├── rubric.py             # model indeks, hitung skor dan huruf
│   ├── ingest.py             # ekstrak ZIP aman
│   ├── matching.py           # NIM dan nama ke mahasiswa
│   ├── checks.py             # kata kunci wajib, opsional compile
│   ├── similarity.py         # normalisasi, winnowing, TF-IDF, klaster
│   ├── report_text.py        # PDF, DOCX, MD menjadi teks
│   ├── state.py              # session_state, simpan dan muat JSON
│   └── export.py
├── tools/make_sample_data.py # data contoh karangan untuk uji
├── tests/
├── .streamlit/config.toml
├── requirements.txt
├── packages.txt              # hanya bila memakai compile Java
├── .gitignore
└── README.md
```

### 5.3 Model data

| Objek | Isi |
|---|---|
| Student | no, nim (teks), nama |
| Rubric | komponen[], bobot_praktikum, aturan_terlambat, batas_huruf |
| Submission | nim, praktikum, berkas[], sumber, status_cocok |
| Score | nim, praktikum, nilai_komponen, catatan, denda, penyesuaian, skor_akhir |
| SimilarityPair | nim_a, nim_b, skor, blok_cocok, label, catatan |

---

## 6. Spesifikasi Data

### 6.1 Penamaan submission yang dikenali

| Pola | Contoh |
|---|---|
| ZIP per mahasiswa | `103102400001_NamaMahasiswa.zip` |
| Folder per mahasiswa | `103102400001_NamaMahasiswa/` |
| Dengan modul | `103102400001_NamaMahasiswa_Modul10.zip` |

NIM adalah 12 angka berurutan di dalam nama. Pola lain masuk ke jalur "Perlu konfirmasi".

### 6.2 Contoh konfigurasi indeks (JSON)

Semua angka di bawah hanya **contoh**. Ganti dengan indeks penilaian laporan praktikum yang sebenarnya.

```json
{
  "versi": 1,
  "kelas": "SS1DS-04-REG-01",
  "komponen_default": [
    {"nama": "Pendahuluan dan tujuan", "bobot": 10, "maks": 100},
    {"nama": "Implementasi kode", "bobot": 35, "maks": 100},
    {"nama": "Hasil dan tangkapan layar", "bobot": 20, "maks": 100},
    {"nama": "Analisis", "bobot": 25, "maks": 100},
    {"nama": "Kesimpulan", "bobot": 10, "maks": 100}
  ],
  "komponen_per_praktikum": {},
  "bobot_praktikum": {"2": 1, "3": 1, "4": 1, "5": 1, "6": 1, "7": 1,
                      "9": 1, "10": 1, "11": 1, "12": 1, "13": 1, "14": 1},
  "tanpa_submission": "nol",
  "terlambat": {"mode": "persen_per_hari", "persen": 10, "maks_persen": 50},
  "batas_huruf": [["A", 80], ["B", 70], ["C", 60], ["D", 50], ["E", 0]],
  "kemiripan": {"k": 5, "w": 4, "ambang_tinjau": 70, "ambang_mirip": 85,
                "normalisasi_identifier": true, "abaikan_string": false},
  "kata_kunci_wajib": {"10": ["try", "catch", "Scanner"],
                       "14": ["PreparedStatement"],
                       "15": ["getSession"]}
}
```

### 6.3 Excel keluaran

- Sheet `Nilai Praktikum`: sel D sampai O diisi skor akhir praktikum (dua desimal). Kolom P sampai S tetap berisi rumus asli dan terhitung saat dibuka di Excel.
- Sheet `Rekap Akhir`: No, NIM, Nama (persis seperti input), nilai akhir berbobot, huruf, jumlah praktikum dinilai, status kemiripan tertinggi.

---

## 7. Rancangan Antarmuka

Sidebar selalu menampilkan: kelas, jumlah mahasiswa, praktikum aktif, jumlah yang sudah dinilai, dan tombol Keluar.

| Halaman | Isi | Keadaan kosong | Keadaan error |
|---|---|---|---|
| 1 Setup | Uploader Excel, pratinjau roster, hasil validasi. Editor komponen dengan penunjuk total bobot. Tab per praktikum, tab huruf dan denda. Unduh dan muat konfigurasi | "Unggah Excel penilaian untuk memulai" | Kolom tidak ditemukan, NIM ganda, total bobot bukan 100 |
| 2 Submission | Pilih praktikum, uploader ZIP, progres ekstraksi, tabel pencocokan dengan dropdown, metrik Cocok, Tidak cocok, Ganda, Belum mengumpulkan | "Pilih praktikum lalu unggah ZIP" | ZIP rusak, melebihi batas, path berbahaya |
| 3 Penilaian | Kiri: daftar mahasiswa dengan status. Tengah: penampil berkas (tab Kode, tab Laporan). Kanan: form nilai komponen, skor otomatis, catatan, saran pemeriksaan. Tombol Simpan dan Berikutnya | "Belum ada submission untuk praktikum ini" | Berkas tidak terbaca, PDF tanpa teks |
| 4 Kemiripan | Pengaturan (k, w, ambang, baseline). Tombol Jalankan dengan progres. Heatmap, tabel pasangan, grup, detail berdampingan, penandaan, penafian | "Jalankan analisis untuk melihat hasil" | Submission kurang dari dua, tidak ada berkas kode |
| 5 Rekap dan Ekspor | Tabel rekap, statistik, grafik, kartu mahasiswa, tombol unduh | "Belum ada nilai yang tersimpan" | Penulisan Excel gagal |

**Arahan visual:** pemilik menulis arah desain (`DESIGN.md`) sebelum UI dipoles. Bila belum ada, bangun UI polos dengan tema bawaan Streamlit dan beri label *draft tanpa arahan desain*. Jangan menambah teks pemasaran, angka atau testimoni karangan, atau tombol yang belum berfungsi.

---

## 8. Rumus Penilaian

```
skor_praktikum        = jumlah( nilai_komponen / maks_komponen x bobot_komponen )     (skala 0 sampai 100)
skor_akhir_praktikum  = skor_praktikum x (1 - denda_terlambat) x (1 - penyesuaian_kemiripan)   (batas bawah 0)
nilai_akhir           = jumlah( skor_akhir_praktikum x bobot_praktikum ) / jumlah( bobot_praktikum )
```

Praktikum tanpa submission dihitung 0 atau dikeluarkan dari pembagi, mengikuti pilihan FR-25. Tampilkan dua desimal.

**Contoh hitung** (angka bebas, dipakai sebagai uji penerimaan AC-03):

| Komponen | Nilai | Bobot | Sumbangan |
|---|---|---|---|
| Pendahuluan dan tujuan | 80 | 10 | 8.00 |
| Implementasi kode | 90 | 35 | 31.50 |
| Hasil dan tangkapan layar | 70 | 20 | 14.00 |
| Analisis | 60 | 25 | 15.00 |
| Kesimpulan | 80 | 10 | 8.00 |
| **Skor praktikum** | | 100 | **76.50** |

Terlambat 1 hari dengan denda 10 persen: 76.50 x 0.9 = **68.85**. Bila ada tiga praktikum bernilai 76.50, 68.85, dan 90 dengan bobot sama, nilai akhir = (76.50 + 68.85 + 90) / 3 = **78.45**.

Kolom Rata-rata di Excel (R dan S) adalah rata-rata biasa tanpa bobot dan tanpa denda. Nilai akhir berbobot milik aplikasi ada di sheet `Rekap Akhir`.

---

## 9. Rencana Implementasi Bertahap

Aturan bagi AI coding agent: kerjakan **satu tahap sekali**. Setelah selesai, jalankan aplikasinya, tuliskan cara mengujinya, lalu tunggu konfirmasi sebelum lanjut.

| Tahap | Hasil | Selesai bila |
|---|---|---|
| T0 Kerangka | Repo, `requirements.txt`, `app.py` dengan gerbang password, deploy pertama ke Streamlit | Alamat publik meminta password dan menampilkan halaman kosong |
| T1 Excel dan roster | `excel_io.py`, halaman Setup bagian Excel | Excel kelas memuat 36 mahasiswa dengan NIM dan nama persis. Excel salah menampilkan pesan jelas |
| T2 Indeks penilaian | `rubric.py`, editor indeks, simpan dan muat JSON | Contoh di bagian 8 menghasilkan 76.50, 68.85, 78.45 lewat uji unit. Total bobot bukan 100 menonaktifkan hitung |
| T3 Ingest ZIP | `ingest.py`, `matching.py`, halaman Submission | Data contoh terbaca. ZIP berisi `../` ditolak. NIM tidak dikenal muncul di tabel |
| T4 Penilaian dan rekap | Halaman Penilaian dan Rekap, total, statistik | Nilai tersimpan di sesi dan total cocok dengan hitungan manual |
| T5 Ekspor Excel | `export.py` | Excel keluaran dibuka di Excel tanpa peringatan, rumus P sampai S berjalan, NIM dan nama identik |
| T6 Kemiripan | `similarity.py`, halaman Kemiripan | Pasangan salinan, ganti nama variabel, dan urutan method ditukar melewati ambang. Pasangan independen di bawahnya |
| T7 Pemeriksaan kelengkapan dan laporan | `checks.py`, `report_text.py` | Kata kunci wajib terdeteksi. Teks PDF dan DOCX tampil |
| T8 Opsional dan poles | Compile Java, ekspor laporan kemiripan, README, uji akhir | Seluruh AC lulus |

---

## 10. Pengujian dan Data Uji

**Jangan memakai data mahasiswa nyata di repositori atau saat uji publik.** Buat `tools/make_sample_data.py` yang menghasilkan Excel contoh (NIM dan nama karangan yang jelas palsu) dan ZIP submission contoh, termasuk kasus:

- NIM ada di nama folder, ada di nama ZIP, dan ZIP bersarang.
- NIM tidak dikenal, NIM ganda, dan mahasiswa yang tidak mengumpulkan.
- ZIP berisi jalur `../evil.txt` dan ZIP dengan jumlah berkas melebihi batas.
- Kemiripan: pasangan A dan B salinan persis, C dan D hanya beda nama variabel dan komentar, E dan F urutan method ditukar, G dan H independen.

**Uji penerimaan:**

| ID | Kriteria |
|---|---|
| AC-01 | Roster kelas terbaca 36 baris, NIM dan nama sama persis dengan Excel sumber |
| AC-02 | Total bobot bukan 100 menonaktifkan tombol hitung dan menampilkan peringatan |
| AC-03 | Contoh bagian 8 menghasilkan 76.50, 68.85, dan 78.45 |
| AC-04 | ZIP dengan `../evil.txt` ditolak dan tidak ada berkas tertulis di luar folder sementara |
| AC-05 | Pasangan salinan dan ganti nama variabel berada di atas ambang Sangat mirip. Pasangan independen berada di bawah ambang Perlu ditinjau |
| AC-06 | Excel keluaran: NIM dan nama identik, rumus tetap, tidak ada peringatan saat dibuka |
| AC-07 | Setelah Keluar, folder sementara terhapus dan sesi kosong |
| AC-08 | Tanpa password benar, tidak ada halaman selain gerbang yang tampil |

---

## 11. Deployment (GitHub ke Streamlit Community Cloud)

1. Buat repositori GitHub (lebih aman private). Komit kode tanpa data nyata.
2. Siapkan `requirements.txt` dan `.streamlit/config.toml`:

   ```toml
   [server]
   maxUploadSize = 500
   ```

3. Di share.streamlit.io pilih New app, lalu repo, branch, dan main file `app.py`.
4. Di Settings, bagian Secrets, isi `APP_PASSWORD = 'isi-password-anda'`.
5. Bila memakai FR-47, tambahkan `packages.txt` berisi `default-jdk-headless`.
6. Setiap `git push` ke branch itu memicu deploy ulang.

`.gitignore` minimal: `.streamlit/secrets.toml`, `__pycache__/`, `*.xlsx`, `*.zip`, `tmp/`.

---

## 12. Risiko dan Pertanyaan Terbuka

| Risiko | Penanganan |
|---|---|
| Mahasiswa tidak mengikuti pola penamaan ZIP | Jalur kecocokan nama dan pencocokan manual (FR-34, FR-35) |
| Kemiripan tinggi karena memang mengikuti modul | Baseline (FR-66), ambang yang bisa diatur, penandaan manual |
| Memori terbatas di server | Baca berkas bertahap, batasi ukuran, cache hasil |
| Data hilang saat restart | Simpan sesi sebagai JSON (FR-03) |
| ZIP berbahaya | Ekstraksi aman dan batas ukuran (FR-31) |
| Tuduhan plagiarisme keliru | Skor hanya indikasi, tampil bersama bukti, tanpa denda otomatis (FR-71, FR-72) |

**Perlu dijawab pemilik sebelum T2 dan T6:**

1. Indeks penilaian laporan praktikum yang resmi: komponen dan bobotnya.
2. Format penamaan ZIP yang diminta ke mahasiswa.
3. Batas nilai huruf dan aturan keterlambatan.
4. Ambang kemiripan yang dianggap perlu ditinjau.
5. Apakah aplikasi dipakai untuk kelas lain (multi-kelas).
6. Arah desain (`DESIGN.md`).

---

## 13. Prompt Pembuka untuk AI Coding Agent

```
Kamu membantu saya membangun PBO Grader sesuai SRS.md di repositori ini.

Aturan kerja:
- Kerjakan satu tahap (T0 sampai T8) sekali. Setelah selesai, jalankan aplikasinya,
  tuliskan cara mengujinya, lalu tunggu konfirmasi saya.
- Jangan mengarang data mahasiswa. Pakai tools/make_sample_data.py untuk data uji.
- Jangan pernah menjalankan kode dari submission mahasiswa.
- Logika bisnis ada di core/, bukan di pages/. Tulis uji pytest untuk parser Excel,
  perhitungan nilai, pencocokan, dan kemiripan.
- Setiap halaman punya keadaan kosong, memuat, dan error.
- Bila ada hal yang ambigu di SRS, tanyakan, jangan menebak.

Mulai dari T0.
```

---

## 14. Catatan Perubahan (Addendum)

### v1.1 (2026-12-24) — Penilaian Otomatis (Auto-Grader)
Atas permintaan pemilik proyek, ditambahkan mode **Auto-Grader statis** (`core/auto_grader.py`) sebagai perluasan dari `FR-41` dan `FR-43`:
- Penilaian seluruh submission dapat di-generate otomatis dalam satu klik tanpa input manual satu per satu.
- Tetap mematuhi batasan keamanan utama: **tidak pernah menjalankan kode mahasiswa** (opsional hanya `javac` untuk sintaks).
- Skor bersifat deterministik dan menyertakan alasan terukur per komponen (LOC, kata kunci wajib, struktur OOP, bagian laporan, deteksi gambar/screenshot di PDF/DOCX, serta kompilasi sintaks opsional).
- Tidak pernah menerapkan pengurangan nilai otomatis untuk indikasi kemiripan (`FR-71`, `FR-72` tetap berlaku).
- Asprak tetap dapat meninjau ulang atau mengubah nilai secara manual; setiap skor menyimpan penanda `sumber` (`otomatis` / `manual`).
- Laporan PDF scan (tanpa teks terbaca) diberi peringatan otomatis agar ditinjau visual.
- Pembagi nilai akhir pada halaman Rekap menyediakan opsi menghitung hanya praktikum aktif (sudah punya submission/nilai) agar praktikum minggu mendatang tidak dihitung `0`.
