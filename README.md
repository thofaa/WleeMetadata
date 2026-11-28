# WleeMetadata

Aplikasi web Flask untuk **memeriksa (scan) dan menghapus metadata** dari dokumen dan gambar: **PDF, DOCX, XLSX, PPTX, PNG, JPG/JPEG**. Metadata ditampilkan dalam mode **Pretty** (terstruktur) dan **Raw** (XML/JSON asli), lalu bisa dibersihkan dengan laporan hasil: apa yang dihapus, apa yang tersisa, apa yang belum diproses, dan status validasi struktur file.

> Alur singkat: **upload → scan → pilih opsi hapus → unduh file bersih**.

- Repository: <https://github.com/thofaa/WleeMetadata.git>
- Port default: **5000**

---

## Fitur

- Scan metadata multi-format: PDF, DOCX, XLSX, PPTX, PNG, JPG/JPEG.
- Viewer **Pretty** dan **Raw** per bagian/part.
- Tombol **Salin Pretty** dan **Salin Raw** (mengikuti tab aktif).
- DOCX mendalam:
  - Core/Extended/Custom Properties, Thumbnail
  - Revision Information: RSID, Track Changes, insertions/deletions/moves, author, timestamp
  - Comments, comment references, people
  - Hidden text, Custom XML, embedded objects, footnotes, endnotes
  - OOXML relationships dan content types
- Sanitasi dengan laporan dan validasi struktur.
- Opsi sanitasi **menyesuaikan format file**.
- Riwayat scan di SQLite (maksimal 50 entri).
- Tema terang/gelap di topbar.
- Hardening ZIP: batas jumlah/ukuran part, proteksi ZIP Slip, dan validasi relationship.

---

## Format yang Didukung

| Format | Scan Metadata | Hapus Metadata | Catatan |
|---|---|---|---|
| **PDF** | Info dictionary + XMP | Info + XMP | Anotasi/komentar & lampiran dilaporkan, tidak dihapus. PDF terenkripsi ditolak. |
| **DOCX** | Lengkap (properties, revisi, komentar, hidden, relationships, dll.) | Properties, custom, thumbnail, revisi, komentar, hidden (opsional), relationship/content type | Embedded objects & Custom XML dilaporkan, belum dihapus. |
| **XLSX** | Core/Extended/Custom Properties, Thumbnail | Properties, custom, thumbnail, relationship/content type | Komentar & embedded dilaporkan, belum dihapus. |
| **PPTX** | Core/Extended/Custom Properties, Thumbnail | Properties, custom, thumbnail, relationship/content type | Komentar & embedded dilaporkan, belum dihapus. |
| **PNG** | EXIF, ICC, text chunks | Chunk `eXIf`, `tEXt`, `zTXt`, `iTXt`, `iCCP`, `tIME`, `pHYs`, `dSIG` | Lossless; piksel/palet/animasi dipertahankan. |
| **JPG/JPEG** | EXIF, GPS, ICC, XMP | EXIF/ICC/XMP/segmen metadata | Re-encode quality 95; orientasi EXIF di-bake; kualitas dapat berubah sedikit. |

Validasi bersifat **struktural** (part wajib, XML valid, relationship, content type, ZIP), bukan jaminan absolut bahwa Microsoft Word selalu membuka tanpa peringatan.

---

## Prasyarat

- **Python 3.11+** (diuji pada **Python 3.14.4**)
- Git
- pip
- Terminal/Command Prompt

Catatan: `pymupdf==2.2` menarik dependensi besar seperti `onnxruntime`, `numpy`, `pymupdf4llm`, dan `pymupdf-layout`. Instalasi bisa memakan waktu dan disk cukup besar.

### Catatan Windows

- Gunakan **Python 64-bit (x64)**, disarankan **Python 3.12 atau 3.13**.
- `pymupdf==2.2` hanya menyediakan wheel **`win_amd64`** (`cp311-abi3`). Tidak ada wheel `win32` maupun `win_arm64`, jadi **Windows 32-bit dan Windows ARM64 native tidak didukung** dengan pin ini.
- Jika butuh Windows 32-bit/ARM64 atau instalasi lebih ringan, ganti `pymupdf==2.2` menjadi `PyMuPDF==1.24.14` (tersedia wheel `win32` dan `win_amd64`, tanpa onnxruntime). Perubahan ini perlu diuji ulang.
- Wheel native lain (SQLAlchemy, Pillow, lxml, greenlet, psutil, PyYAML, numpy, onnxruntime) tersedia untuk Windows x64.
- Untuk produksi di Windows, gunakan **Waitress**, bukan Gunicorn.

---

## 1. Clone Repository

```bash
git clone https://github.com/thofaa/WleeMetadata.git
cd WleeMetadata
```

Jika tidak memakai Git, unduh ZIP repo lalu ekstrak dan masuk ke foldernya.

---

## 2. Buat Virtual Environment

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Windows (PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Jika PowerShell menolak aktivasi:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### Windows (CMD)

```bat
py -m venv .venv
.venv\Scripts\activate.bat
```

---

## 3. Install Dependensi

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt`:

```txt
Flask==3.1.3
SQLAlchemy==2.1.9
python-docx==1.2.0
pymupdf==2.2
Pillow==13.0.0
lxml==6.2.0
```

---

## 4. Migrasi / Inisialisasi Database

Tidak ada langkah migrasi manual untuk instalasi baru.

- Saat aplikasi pertama kali dijalankan, `history.init_db()` otomatis membuat **`history.db`** (SQLite) dan tabelnya.
- Jika masih ada `history.json` dari versi lama, data diimpor **sekali** ke SQLite lalu file JSON dihapus.
- `history.db` bersifat lokal dan **tidak di-track Git**.

Inisialisasi manual (opsional):

```bash
python -c "import history; history.init_db()"
```

Reset riwayat (menghapus semua riwayat):

```bash
# Linux / macOS
rm -f history.db

# Windows (PowerShell)
Remove-Item history.db -ErrorAction SilentlyContinue
```

Setelah dihapus, jalankan aplikasi lagi; database baru akan dibuat otomatis.

> Proyek ini belum memakai Alembic. Jika schema berubah di versi mendatang, perlu migrasi manual atau reset database.

---

## 5. Jalankan Aplikasi

```bash
python app.py
```

Buka:

```text
http://localhost:5000
```

Hentikan server dengan `Ctrl+C`.

### Jika port 5000 dipakai

Di macOS, **AirPlay Receiver** sering memakai port 5000. Matikan AirPlay Receiver di System Settings, atau ubah port di `app.py`:

```python
app.run(port=5000, debug=True)
```

---

## 6. Cara Pakai

1. Pilih file (PDF/DOCX/XLSX/PPTX/PNG/JPG/JPEG).
2. Klik **Scan Metadata**.
3. Lihat hasil di tab **Pretty** atau **Raw**.
4. Untuk menghapus metadata, klik **Hapus Metadata**.
5. Pilih opsi yang muncul (opsi menyesuaikan format file).
6. Klik **Konfirmasi Hapus**.
7. Periksa **Sanitization Report**, lalu klik **Unduh File Bersih**.

Riwayat scan tersedia di sidebar. Klik salah satu entri untuk melihat metadatanya di area content.

---

## Struktur Proyek

| File/Folder | Peran |
|---|---|
| `app.py` | Routing Flask, upload, scan, sanitize, download, history routes |
| `metadata.py` | Facade baca metadata semua format |
| `ooxml.py` | Utilitas ZIP/XML/relationship OOXML + hardening |
| `docx_metadata.py` | Ekstraksi metadata DOCX menjadi section viewer |
| `docx_sanitizer.py` | Sanitasi DOCX + XLSX/PPTX |
| `pdf_sanitizer.py` | Sanitasi metadata PDF (Info + XMP) |
| `image_sanitizer.py` | Sanitasi metadata PNG/JPEG |
| `sanitizer.py` | Dispatcher sanitasi berdasarkan ekstensi |
| `history.py` | Model SQLAlchemy + operasi riwayat SQLite |
| `templates/` | Template Jinja2 (`index.html`, `_sidebar.html`, `_section.html`) |
| `static/` | CSS (`style.css`) |
| `test/` | Test lokal (di-ignore Git; lihat bagian Testing) |
| `requirements.txt` | Dependensi Python |

---

## Batasan Sanitasi

- **DOCX**: embedded objects dan `customXml` dilaporkan, belum dihapus otomatis. Header/footer tidak lagi diinspeksi. Revisi hanya mendukung **Biarkan apa adanya** atau **Terima semua perubahan** di UI (backend masih toleran nilai `reject`).
- **XLSX/PPTX**: komentar, embedded objects, dan custom XML belum dihapus otomatis.
- **PDF**: anotasi/komentar dan lampiran belum dihapus otomatis; hanya dilaporkan.
- **JPEG**: re-encode menghilangkan metadata, tetapi kualitas dapat berubah sedikit.
- **Validasi**: struktural, bukan jaminan absolut kompatibilitas Microsoft Word.
- **Riwayat**: disimpan lokal di `history.db`; tidak ada autentikasi/multi-user.

---

## Testing (Opsional)

Folder `test/` saat ini masuk `.gitignore`, jadi belum tentu ada jika kamu hanya clone dari GitHub. Jika folder tersedia secara lokal:

```bash
python test/test_metadata.py
python test/test_sanitizer.py
python test/test_multi_format_sanitizer.py
```

Jika ingin tests ikut dibagikan, hapus baris `test/` dari `.gitignore`, lalu commit ulang.

---

## Troubleshooting

| Masalah | Solusi |
|---|---|
| `ModuleNotFoundError` | Pastikan virtual environment aktif dan `pip install -r requirements.txt` selesai. |
| Gagal install dependensi | Gunakan Python 3.11+ (idealnya 3.12–3.14). |
| Port 5000 sudah dipakai | Matikan proses lain / AirPlay Receiver, atau ubah port di `app.py`. |
| PowerShell tidak bisa activate | Jalankan `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. |
| Instalasi `pymupdf` lambat/besar | Normal; `pymupdf==2.2` menarik onnxruntime dkk. |
| `history.db` permission error | Jalankan dari folder proyek yang writable. |
| File hasil tidak bisa dibuka | Periksa **Sanitization Report** bagian validasi; laporkan issue yang muncul. |

---

## Deployment (Opsional)

**Vercel kurang cocok** untuk aplikasi ini karena:
- butuh filesystem untuk `history.db` dan file temp,
- batas ukuran function/body,
- dependensi PyMuPDF besar,
- `/tmp` serverless tidak persisten antar request.

Rekomendasi: **Render, Railway, atau Fly.io** dengan disk persisten.

Contoh produksi:

```bash
# Linux/macOS
pip install gunicorn
gunicorn -w 2 -b 0.0.0.0:5000 app:app

# Windows
pip install waitress
waitress-serve --port=5000 app:app
```

Untuk produksi:
- ubah `debug=True` menjadi `debug=False`,
- gunakan disk persisten untuk `history.db`,
- tambahkan autentikasi/reverse proxy jika akan diakses publik.

---

## Keamanan

- Server development (`debug=True`) **hanya untuk lokal**; jangan diekspos ke publik.
- Aplikasi ini **tidak memiliki autentikasi**.
- Batas upload: **10 MB** (`MAX_CONTENT_LENGTH`).
- File upload/download disimpan sementara dan dibersihkan otomatis setelah **1 jam**.
- ZIP diperiksa terhadap ZIP Slip, jumlah part, dan total ukuran ekstraksi.

---

## Tech Stack

- **Flask** 3.1.3 — web framework
- **SQLAlchemy** 2.1.9 + SQLite — riwayat
- **PyMuPDF** 2.2 — PDF
- **python-docx** 1.2.0 — DOCX
- **Pillow** 13.0.0 — gambar/EXIF
- **lxml** 6.2.0 — OOXML XML
- Jinja2 + HTML/CSS/JavaScript (vanilla)
