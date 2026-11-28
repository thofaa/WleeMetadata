# WleeMetadata

Aplikasi web Flask untuk **memeriksa (scan) dan menghapus metadata** dari dokumen dan gambar: **PDF, DOCX, XLSX, PPTX, PNG, JPG/JPEG**. Metadata ditampilkan dalam mode **Pretty** (terstruktur) dan **Raw** (XML/JSON asli), lalu bisa dibersihkan dengan laporan hasil.

## Fitur

- Scan metadata multi-format: PDF, DOCX, XLSX, PPTX, PNG, JPG/JPEG.
- Viewer **Pretty** dan **Raw** per bagian/part.
- Tombol **Salin Pretty** dan **Salin Raw**.
- DOCX mendalam:
  - Core/Extended/Custom Properties, Thumbnail
  - Revision Information: RSID, Track Changes, insertions/deletions/moves, author, timestamp
  - Comments, comment references, people
  - Hidden text, Custom XML, embedded objects, footnotes, endnotes
  - OOXML relationships dan content types
- Sanitasi dengan laporan dan validasi struktur.
- Hardening ZIP: batas jumlah/ukuran part, proteksi ZIP Slip, dan validasi relationship.

## Format yang Didukung

| Format | Scan Metadata | Hapus Metadata |
|---|---|---|
| **PDF** | Info dictionary + XMP | Info + XMP |
| **DOCX** | Lengkap (properties, revisi, komentar, hidden, relationships, dll.) | Properties, custom, thumbnail, revisi, komentar, hidden (opsional), relationship/content type |
| **XLSX** | Core/Extended/Custom Properties, Thumbnail | Properties, custom, thumbnail, relationship/content type |
| **PPTX** | Core/Extended/Custom Properties, Thumbnail | Properties, custom, thumbnail, relationship/content type |
| **PNG** | EXIF, ICC, text chunks | Chunk `eXIf`, `tEXt`, `zTXt`, `iTXt`, `iCCP`, `tIME`, `pHYs`, `dSIG` |
| **JPG/JPEG** | EXIF, GPS, ICC, XMP | EXIF/ICC/XMP/segmen metadata |

## Prasyarat

- **Python 3.11+** (diuji pada **Python 3.14.4**)
- Git
- pip
- Terminal/Command Prompt

Catatan: `pymupdf==2.2` menarik dependensi besar seperti `onnxruntime`, `numpy`, `pymupdf4llm`, dan `pymupdf-layout`. Instalasi bisa memakan waktu dan disk cukup besar.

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

## 4. Jalankan Aplikasi

```bash
python app.py
```

Buka:

```text
http://localhost:5000
```

## 5. Cara Pakai

1. Pilih file (PDF/DOCX/XLSX/PPTX/PNG/JPG/JPEG).
2. Klik **Scan Metadata**.
3. Lihat hasil di tab **Pretty** atau **Raw**.
4. Untuk menghapus metadata, klik **Hapus Metadata**.
5. Pilih opsi yang muncul.
6. Klik **Konfirmasi Hapus**.
7. Periksa **Sanitization Report**, lalu klik **Unduh File Bersih**.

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

## Tech Stack

- **Flask** 3.1.3 — web framework
- **SQLAlchemy** 2.1.9 + SQLite
- **PyMuPDF** 2.2 — PDF
- **python-docx** 1.2.0 — DOCX
- **Pillow** 13.0.0 — gambar/EXIF
- **lxml** 6.2.0 — OOXML XML
- Jinja2 + HTML/CSS/JavaScript (vanilla)
