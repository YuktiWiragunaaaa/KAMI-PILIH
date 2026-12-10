"""Pisahkan hasil sortir ke folder per status, tanpa lewat Lightroom / Capture One.

Status diambil dari prediksi terakhir yang ditulis aplikasi (cache folder). Satu foto bisa
terdiri dari beberapa file dengan nama dasar sama (JPEG + RAW + sidecar .xmp): semuanya
ikut ke folder yang sama. File yang sudah ada di tujuan tidak pernah ditimpa.
"""

import os
import shutil

from .cache import CacheHasil

URUTAN = ("Excellent", "Good", "Bad")
NAMA_FOLDER_HASIL = ""  # langsung di dalam folder sesi: <sesi>\Excellent, <sesi>\Good
SIDECAR = (".xmp", ".xml")  # catatan untuk editor; tidak berguna untuk seleksi murni


def nama_folder_status(status):
    return status


def status_folder(folder):
    """-> {nama_file_foto: status} dari sortir terakhir; kosong bila folder belum disortir."""
    cache = CacheHasil(folder, tanda="")
    return {p["file"]: cache.tinjau.get(k, p["status"]) for k, p in cache.prediksi.items()}


def file_milik(folder, nama_foto, sertakan_sidecar=False):
    """Semua file satu foto (JPEG + RAW [+ .xmp]) = nama dasar sama, di folder itu."""
    stem = os.path.splitext(nama_foto)[0].lower()
    try:
        isi = os.listdir(folder)
    except OSError:
        return []
    return sorted(n for n in isi if os.path.splitext(n)[0].lower() == stem
                  and (sertakan_sidecar or not n.lower().endswith(SIDECAR))
                  and os.path.isfile(os.path.join(folder, n)))


def taruh(dari, nama_foto, ke, pindah=False, sertakan_sidecar=False):
    """Salin/pindahkan satu foto (semua filenya) dari folder `dari` ke folder `ke`. File yang
    sama persis di tujuan dilewati; nama bentrok diberi akhiran. -> jumlah file diproses."""
    os.makedirs(ke, exist_ok=True)
    n = 0
    for nama in file_milik(dari, nama_foto, sertakan_sidecar or pindah):
        sumber = os.path.join(dari, nama)
        sudah = os.path.join(ke, nama)
        if os.path.exists(sudah) and os.path.getsize(sudah) == os.path.getsize(sumber):
            if pindah:
                os.remove(sumber)
            continue
        (shutil.move if pindah else shutil.copy2)(sumber, _tujuan_bebas(ke, nama))
        n += 1
    return n


def hapus_salinan(folder, nama_foto):
    """Buang salinan satu foto yang pernah dibuat aplikasi (status diganti di layar Tinjau)."""
    for nama in file_milik(folder, nama_foto, sertakan_sidecar=True):
        os.remove(os.path.join(folder, nama))
    try:
        os.rmdir(folder)  # hanya bila kosong
    except OSError:
        pass


def rencana(folder, status_dipilih, tujuan=None, sertakan_sidecar=False, tujuan_status=None):
    """-> list (path_sumber, folder_tujuan) untuk semua file milik foto berstatus terpilih.
    tujuan_status: {status: folder} menggantikan folder bawaan per status."""
    tujuan = tujuan or os.path.join(folder, NAMA_FOLDER_HASIL)
    tujuan_status = tujuan_status or {}
    per_stem = {}
    for nama in os.listdir(folder):
        if not sertakan_sidecar and nama.lower().endswith(SIDECAR):
            continue
        if os.path.isfile(os.path.join(folder, nama)):
            per_stem.setdefault(os.path.splitext(nama)[0].lower(), []).append(nama)
    hasil = []
    for nama_foto, status in sorted(status_folder(folder).items()):
        if status not in status_dipilih:
            continue
        for nama in sorted(per_stem.get(os.path.splitext(nama_foto)[0].lower(), [])):
            ke = tujuan_status.get(status) or os.path.join(tujuan, nama_folder_status(status))
            hasil.append((os.path.join(folder, nama), ke))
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


def jalankan(folder, status_dipilih, pindah=False, tujuan=None, progres=None, sertakan_sidecar=False,
             tujuan_status=None):
    """Salin (atau pindahkan) file sesuai rencana. -> {status: jumlah_file, "dilewati": n}."""
    langkah = rencana(folder, status_dipilih, tujuan, sertakan_sidecar, tujuan_status)
    nama_status = {v: k for k, v in (tujuan_status or {}).items()}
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
            st = nama_status.get(folder_tujuan) or os.path.basename(folder_tujuan)
            jumlah[st] += 1
        if progres:
            progres(int(100 * (i + 1) / len(langkah)))
    return jumlah
