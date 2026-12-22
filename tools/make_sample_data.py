"""Generator data contoh palsu lengkap untuk pengujian PBO Grader (SRS bagian 10).

Tidak menggunakan data mahasiswa nyata. Hasil disimpan di sample_data/ yang
diabaikan oleh .gitignore.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PRAKTIKUM_MODULS: list[tuple[int, str]] = [
    (2, "Pengenalan Java dan NetBeans"),
    (3, "Class dan Object"),
    (4, "Encapsulation"),
    (5, "Inheritance"),
    (6, "Polymorphism"),
    (7, "Abstract Class dan Interface"),
    (9, "Collection dan Generics"),
    (10, "Exception Handling"),
    (11, "GUI Swing Dasar"),
    (12, "Koneksi Basis Data"),
    (13, "CRUD JDBC"),
    (14, "PreparedStatement dan Keamanan"),
]

JAVA_BASE_EXACT = """\
import java.util.Scanner;

public class AplikasiKasir {
    private static double hitungDiskon(double totalBelanja, int jumlahItem) {
        if (totalBelanja >= 500000 && jumlahItem >= 5) {
            return totalBelanja * 0.15;
        } else if (totalBelanja >= 200000) {
            return totalBelanja * 0.08;
        }
        return 0.0;
    }

    private static void cetakStruk(String namaBarang, double total, double diskon) {
        double akhir = total - diskon;
        System.out.println("Barang : " + namaBarang);
        System.out.println("Total  : " + total);
        System.out.println("Diskon : " + diskon);
        System.out.println("Bayar  : " + akhir);
    }

    public static void main(String[] args) {
        Scanner scanner = new Scanner(System.in);
        try {
            System.out.print("Nama barang: ");
            String nama = scanner.nextLine();
            System.out.print("Harga satuan: ");
            double harga = scanner.nextDouble();
            System.out.print("Jumlah item: ");
            int jumlah = scanner.nextInt();
            double total = harga * jumlah;
            double diskon = hitungDiskon(total, jumlah);
            cetakStruk(nama, total, diskon);
        } catch (Exception e) {
            System.out.println("Input tidak valid: " + e.getMessage());
        } finally {
            scanner.close();
        }
    }
}
"""

JAVA_RENAMED = """\
import java.util.Scanner;

// Program kasir versi lain dengan komentar berbeda
public class ProgramTransaksi {
    /* Menghitung potongan belanja berdasarkan aturan toko */
    private static double cariPotongan(double subtotal, int qty) {
        if (subtotal >= 500000 && qty >= 5) {
            return subtotal * 0.15;
        } else if (subtotal >= 200000) {
            return subtotal * 0.08;
        }
        return 0.0;
    }

    private static void tampilkanNota(String produk, double bruto, double potongan) {
        double netto = bruto - potongan;
        System.out.println("Barang : " + produk);
        System.out.println("Total  : " + bruto);
        System.out.println("Diskon : " + potongan);
        System.out.println("Bayar  : " + netto);
    }

    public static void main(String[] args) {
        Scanner inputUser = new Scanner(System.in);
        try {
            System.out.print("Nama barang: ");
            String label = inputUser.nextLine();
            System.out.print("Harga satuan: ");
            double tarif = inputUser.nextDouble();
            System.out.print("Jumlah item: ");
            int banyak = inputUser.nextInt();
            double bruto = tarif * banyak;
            double potongan = cariPotongan(bruto, banyak);
            tampilkanNota(label, bruto, potongan);
        } catch (Exception err) {
            System.out.println("Input tidak valid: " + err.getMessage());
        } finally {
            inputUser.close();
        }
    }
}
"""

JAVA_REORDERED = """\
import java.util.Scanner;

public class AplikasiKasir {
    public static void main(String[] args) {
        Scanner scanner = new Scanner(System.in);
        try {
            System.out.print("Nama barang: ");
            String nama = scanner.nextLine();
            System.out.print("Harga satuan: ");
            double harga = scanner.nextDouble();
            System.out.print("Jumlah item: ");
            int jumlah = scanner.nextInt();
            double total = harga * jumlah;
            double diskon = hitungDiskon(total, jumlah);
            cetakStruk(nama, total, diskon);
        } catch (Exception e) {
            System.out.println("Input tidak valid: " + e.getMessage());
        } finally {
            scanner.close();
        }
    }

    private static void cetakStruk(String namaBarang, double total, double diskon) {
        double akhir = total - diskon;
        System.out.println("Barang : " + namaBarang);
        System.out.println("Total  : " + total);
        System.out.println("Diskon : " + diskon);
        System.out.println("Bayar  : " + akhir);
    }

    private static double hitungDiskon(double totalBelanja, int jumlahItem) {
        if (totalBelanja >= 500000 && jumlahItem >= 5) {
            return totalBelanja * 0.15;
        } else if (totalBelanja >= 200000) {
            return totalBelanja * 0.08;
        }
        return 0.0;
    }
}
"""

JAVA_INDEPENDENT = """\
import java.util.ArrayList;
import java.util.HashMap;

public class JadwalKuliah {
    private final HashMap<String, ArrayList<String>> jadwal = new HashMap<>();

    public void tambah(String hari, String matkul) {
        jadwal.putIfAbsent(hari, new ArrayList<>());
        jadwal.get(hari).add(matkul);
    }

    public boolean adaBentrok(String hari, String matkul) {
        if (!jadwal.containsKey(hari)) {
            return false;
        }
        for (String item : jadwal.get(hari)) {
            if (item.equals(matkul)) {
                return true;
            }
        }
        return false;
    }

    public static void main(String[] args) {
        JadwalKuliah app = new JadwalKuliah();
        app.tambah("Senin", "PBO");
        app.tambah("Selasa", "Basis Data");
        app.tambah("Rabu", "Statistika");
        boolean bentrok = app.adaBentrok("Senin", "PBO");
        while (bentrok) {
            System.out.println("Jadwal bentrok ditemukan");
            break;
        }
    }
}
"""

JAVA_BASELINE = """\
import java.util.Scanner;

public class TemplateModul {
    public static void main(String[] args) {
        Scanner sc = new Scanner(System.in);
        System.out.println("Starter code dari modul praktikum");
        sc.close();
    }
}
"""


def build_sample_excel(
    output_path: Path,
    student_count: int = 36,
    prefill_scores: dict[tuple[int, int], float] | None = None,
) -> Path:
    """Buat berkas Excel penilaian contoh sesuai struktur SRS bagian 2.1."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Nilai Praktikum"

    info_rows = [
        ("Mata Kuliah", "Pemrograman Berorientasi Objek (CONTOH)"),
        ("Kode Kelas", "CONTOH-01"),
        ("Program Studi", "S1 Sains Data (CONTOH)"),
        ("Semester/TA", "Ganjil 2026/2027"),
        ("Ruang", "LAB-CONTOH"),
    ]
    for idx, (label, value) in enumerate(info_rows, start=1):
        ws.cell(row=idx, column=2, value=label).font = Font(bold=True)
        ws.cell(row=idx, column=3, value=value)

    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    input_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for col_idx, text in ((1, "No"), (2, "NIM"), (3, "Nama Mahasiswa")):
        cell = ws.cell(row=7, column=col_idx, value=text)
        ws.merge_cells(start_row=7, start_column=col_idx, end_row=8, end_column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
        ws.cell(row=8, column=col_idx).border = border

    for offset, (num, title) in enumerate(PRAKTIKUM_MODULS):
        col_idx = 4 + offset
        top = ws.cell(row=7, column=col_idx, value=f"Praktikum {num}")
        sub = ws.cell(row=8, column=col_idx, value=title)
        top.font = Font(bold=True)
        top.fill = header_fill
        top.alignment = Alignment(horizontal="center", vertical="center")
        top.border = border
        sub.fill = header_fill
        sub.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sub.border = border

    summary_headers = [
        (16, "Jumlah Dinilai"),
        (17, "Total"),
        (18, "Rata-rata (Dinilai)"),
        (19, "Rata-rata (12 Praktikum)"),
    ]
    for col_idx, text in summary_headers:
        cell = ws.cell(row=7, column=col_idx, value=text)
        ws.merge_cells(start_row=7, start_column=col_idx, end_row=8, end_column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.cell(row=8, column=col_idx).border = border

    start_row = 9
    for i in range(1, student_count + 1):
        r = start_row + i - 1
        nim = f"900000000{i:03d}"
        nama = f"Mahasiswa Contoh {i:02d}"

        c_no = ws.cell(row=r, column=1, value=i)
        c_nim = ws.cell(row=r, column=2, value=nim)
        c_nim.number_format = "@"
        c_nama = ws.cell(row=r, column=3, value=nama)
        for c in (c_no, c_nim, c_nama):
            c.border = border

        for offset, (p_num, _title) in enumerate(PRAKTIKUM_MODULS):
            col_idx = 4 + offset
            cell = ws.cell(row=r, column=col_idx)
            cell.fill = input_fill
            cell.border = border
            cell.number_format = "0.00"
            if prefill_scores and (i, p_num) in prefill_scores:
                cell.value = prefill_scores[(i, p_num)]

        ws.cell(row=r, column=16, value=f"=COUNT(D{r}:O{r})").border = border
        ws.cell(row=r, column=17, value=f"=SUM(D{r}:O{r})").border = border
        ws.cell(row=r, column=18, value=f"=IFERROR(AVERAGE(D{r}:O{r}),0)").border = border
        ws.cell(row=r, column=19, value=f"=SUM(D{r}:O{r})/12").border = border

    end_row = start_row + student_count - 1
    avg_row = end_row + 1
    ws.merge_cells(start_row=avg_row, start_column=1, end_row=avg_row, end_column=3)
    ws.cell(row=avg_row, column=1, value="Rata-rata kelas").font = Font(bold=True)
    for col_idx in range(4, 20):
        col_letter = get_column_letter(col_idx)
        cell = ws.cell(
            row=avg_row,
            column=col_idx,
            value=f"=IFERROR(AVERAGE({col_letter}{start_row}:{col_letter}{end_row}),0)",
        )
        cell.font = Font(bold=True)
        cell.number_format = "0.00"
        cell.border = border

    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 28
    for col_idx in range(4, 20):
        ws.column_dimensions[get_column_letter(col_idx)].width = 15

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    wb.close()
    return output_path


def _make_nested_zip_bytes(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content.encode("utf-8"))
    return buf.getvalue()


def build_sample_submissions_zip(output_path: Path) -> Path:
    """Buat ZIP submission contoh mencakup semua kasus uji SRS bagian 10."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Junk files (harus diabaikan).
        zf.writestr("__MACOSX/._junk", b"junk")
        zf.writestr(".DS_Store", b"junk")
        zf.writestr("900000000001_MahasiswaContoh01/target/App.class", b"\xca\xfe\xba\xbe")

        # 1. Folder normal dengan NIM
        zf.writestr("900000000001_MahasiswaContoh01/AplikasiKasir.java", JAVA_BASE_EXACT)
        zf.writestr(
            "900000000001_MahasiswaContoh01/laporan.md",
            "# Laporan Praktikum 10\n\nImplementasi penanganan exception memakai try catch dan Scanner.",
        )

        # 2. ZIP bersarang
        nested = _make_nested_zip_bytes(
            {
                "Tugas.java": JAVA_INDEPENDENT,
                "laporan.md": "# Laporan Mahasiswa 02\n\nPembahasan struktur data jadwal kuliah.",
            }
        )
        zf.writestr("900000000002_MahasiswaContoh02.zip", nested)

        # 3. NIM ganda (dua submission untuk NIM 900000000003)
        zf.writestr("900000000003_MahasiswaContoh03/Main.java", JAVA_INDEPENDENT)
        zf.writestr(
            "900000000003_MahasiswaContoh03_Revisi.zip",
            _make_nested_zip_bytes({"Main.java": JAVA_INDEPENDENT}),
        )

        # 4. Tanpa NIM tapi nama mirip (fuzzy -> Perlu konfirmasi)
        zf.writestr("Mahasiswa_Contoh_04_Modul10/JadwalKuliah.java", JAVA_INDEPENDENT)

        # 5. NIM tidak dikenal di roster
        zf.writestr("999999999999_OrangAsing/Main.java", JAVA_INDEPENDENT)

        # Pasangan kemiripan: A & B salinan persis
        zf.writestr("900000000005_MahasiswaContoh05/AplikasiKasir.java", JAVA_BASE_EXACT)
        zf.writestr("900000000006_MahasiswaContoh06/AplikasiKasir.java", JAVA_BASE_EXACT)

        # Pasangan kemiripan: C & D ganti nama variabel, method, komentar
        zf.writestr("900000000007_MahasiswaContoh07/AplikasiKasir.java", JAVA_BASE_EXACT)
        zf.writestr("900000000008_MahasiswaContoh08/ProgramTransaksi.java", JAVA_RENAMED)

        # Pasangan kemiripan: E & F urutan method ditukar
        zf.writestr("900000000009_MahasiswaContoh09/AplikasiKasir.java", JAVA_BASE_EXACT)
        zf.writestr("900000000010_MahasiswaContoh10/AplikasiKasir.java", JAVA_REORDERED)

        # Pasangan independen: G & H berbeda sama sekali
        zf.writestr("900000000011_MahasiswaContoh11/AplikasiKasir.java", JAVA_BASE_EXACT)
        zf.writestr("900000000012_MahasiswaContoh12/JadwalKuliah.java", JAVA_INDEPENDENT)

    return output_path


def build_zip_slip_sample(output_path: Path) -> Path:
    """Buat ZIP berbahaya berisi ../evil.txt untuk uji keamanan AC-04."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w") as zf:
        zf.writestr("../evil.txt", "tidak boleh tertulis di luar folder sementara")
    return output_path


def build_baseline_sample_zip(output_path: Path) -> Path:
    """Buat ZIP contoh kode baseline modul (FR-66)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w") as zf:
        zf.writestr("TemplateModul.java", JAVA_BASELINE)
    return output_path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    sample_dir = root / "sample_data"
    excel_path = build_sample_excel(sample_dir / "contoh_nilai_praktikum.xlsx", student_count=36)
    zip_path = build_sample_submissions_zip(sample_dir / "contoh_submission_p10.zip")
    slip_path = build_zip_slip_sample(sample_dir / "contoh_zip_slip.zip")
    base_path = build_baseline_sample_zip(sample_dir / "contoh_baseline_p10.zip")
    print(f"Excel contoh      : {excel_path}")
    print(f"ZIP submission    : {zip_path}")
    print(f"ZIP berbahaya uji : {slip_path}")
    print(f"ZIP baseline      : {base_path}")


if __name__ == "__main__":
    main()
