"""Pisahkan hasil sortir ke folder per status, tanpa lewat Lightroom / Capture One.

Status diambil dari prediksi terakhir yang ditulis aplikasi (cache folder). Satu foto bisa
terdiri dari beberapa file dengan nama dasar sama (JPEG + RAW + sidecar .xmp): semuanya
ikut ke folder yang sama. File yang sudah ada di tujuan tidak pernah ditimpa.
"""

import os
import shutil

from .cache import CacheHasil

URUTAN = ("Excellent", "Good", "Bad")
NAMA_FOLDER_HASIL = "Singularity"


def nama_folder_status(status):
    return f"{URUTAN.index(status) + 1} {status}"  # angka di depan: urut rapi di Explorer


def status_folder(folder):
    """-> {nama_file_foto: status} dari sortir terakhir; kosong bila folder belum disortir."""
    return {p["file"]: p["status"] for p in CacheHasil(folder, tanda="").prediksi.values()}


def rencana(folder, status_dipilih, tujuan=None):
    """-> list (path_sumber, folder_tujuan) untuk semua file milik foto berstatus terpilih."""
    tujuan = tujuan or os.path.join(folder, NAMA_FOLDER_HASIL)
    per_stem = {}
    for nama in os.listdir(folder):
        if os.path.isfile(os.path.join(folder, nama)):
            per_stem.setdefault(os.path.splitext(nama)[0].lower(), []).append(nama)
    hasil = []
    for nama_foto, status in sorted(status_folder(folder).items()):
        if status not in status_dipilih:
            continue
        for nama in sorted(per_stem.get(os.path.splitext(nama_foto)[0].lower(), [])):
            hasil.append((os.path.join(folder, nama), os.path.join(tujuan, nama_folder_status(status))))
    return hasil


def _tujuan_bebas(folder_tujuan, nama):
    """Nama di tujuan yang belum terpakai: foto.jpg, foto (2).jpg, ..."""
    stem, ext = os.path.splitext(nama)
    path = os.path.join(folder_tujuan, nama)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder_tujuan, f"{stem} ({n}){ext}")
        n += 1
    return path


def jalankan(folder, status_dipilih, pindah=False, tujuan=None, progres=None):
    """Salin (atau pindahkan) file sesuai rencana. -> {status: jumlah_file, "dilewati": n}."""
    langkah = rencana(folder, status_dipilih, tujuan)
    jumlah = {s: 0 for s in URUTAN}
    jumlah["dilewati"] = 0
    for i, (sumber, folder_tujuan) in enumerate(langkah):
        os.makedirs(folder_tujuan, exist_ok=True)
        nama = os.path.basename(sumber)
        sudah = os.path.join(folder_tujuan, nama)
        if os.path.exists(sudah) and os.path.getsize(sudah) == os.path.getsize(sumber) and not pindah:
            jumlah["dilewati"] += 1  # sudah pernah disalin: jalan ulang tidak menggandakan
        else:
            target = _tujuan_bebas(folder_tujuan, nama)
            (shutil.move if pindah else shutil.copy2)(sumber, target)
            jumlah[os.path.basename(folder_tujuan).split(" ", 1)[1]] += 1
        if progres:
            progres(int(100 * (i + 1) / len(langkah)))
    return jumlah
