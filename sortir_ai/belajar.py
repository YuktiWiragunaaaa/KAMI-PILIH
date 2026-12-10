"""Kumpulkan koreksimu sebagai data latihan selera pribadi.

Setelah sortir, kamu mengubah rating di Lightroom/Capture One. Rating akhir itu
dibaca kembali dari XMP dan dibandingkan dengan prediksi aplikasi. Setiap foto
menjadi satu baris data (fitur + keputusan akhirmu) di
%APPDATA%\\SortirAI\\data_latihan.json — tersimpan permanen di komputer ini,
dan kelak dipakai untuk melatih model selera lokal.
"""

import json
import os
import time

from . import metadata
from .cache import CacheHasil

FOLDER_DATA = os.path.join(os.getenv("APPDATA", os.path.expanduser("~")), "SortirAI")
FILE_DATA = os.path.join(FOLDER_DATA, "data_latihan.json")
FILE_ARSIP = os.path.join(FOLDER_DATA, "data_latihan_arsip.json")  # satu slot: selera sebelumnya
FILE_PREFERENSI = os.path.join(FOLDER_DATA, "preferensi_belajar.json")
MAKS_DATA = 5000  # foto terbaru yang disimpan; yang paling lama dibuang (~12 MB)


def baca_status_file(path_foto, konfig=None):
    """Status dari JPEG (XMP tertanam) dan sidecar .xmp. -> list status yang ada."""
    hasil = []
    if os.path.splitext(path_foto)[1].lower() in (".jpg", ".jpeg"):
        try:
            with open(path_foto, "rb") as f:
                hasil.append(metadata.status_dari_xml(metadata.baca_xmp_jpeg(f.read(1024 * 1024)), konfig))
        except (OSError, ValueError):
            pass
    try:
        with open(f"{os.path.splitext(path_foto)[0]}.xmp", "r", encoding="utf-8", errors="replace") as f:
            hasil.append(metadata.status_dari_xml(f.read(), konfig))
    except OSError:
        pass
    return [s for s in hasil if s]


def _muat():
    try:
        with open(FILE_DATA, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _simpan(data, path=None):
    path = path or FILE_DATA
    if len(data) > MAKS_DATA:
        terbaru = sorted(data.items(), key=lambda kv: kv[1].get("waktu", 0), reverse=True)[:MAKS_DATA]
        data = dict(terbaru)
    os.makedirs(FOLDER_DATA, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def good_tak_diubah():
    """Arti foto yang aplikasi beri Good dan TIDAK kamu ubah: "Good" (kamu setuju) atau
    "Bad" (kamu hanya memilih yang terbaik dan membiarkan sisanya). Dipakai juga saat
    koreksi dicatat otomatis sebelum sortir ulang, jadi disimpan di file, bukan di UI."""
    try:
        with open(FILE_PREFERENSI, "r", encoding="utf-8") as f:
            nilai = json.load(f).get("good_tak_diubah")
    except (OSError, ValueError, AttributeError):
        nilai = None
    return nilai if nilai in ("Good", "Bad") else "Good"


def atur_good_tak_diubah(nilai):
    if nilai not in ("Good", "Bad"):
        raise ValueError(nilai)
    os.makedirs(FOLDER_DATA, exist_ok=True)
    with open(FILE_PREFERENSI, "w", encoding="utf-8") as f:
        json.dump({"good_tak_diubah": nilai}, f)


def kumpulkan_koreksi(folder, cache=None, konfig=None, tanpa_rating=None):
    """Baca rating akhir di folder, simpan sebagai data latihan.
    tanpa_rating: status untuk foto tanpa rating sama sekali (mis. "Bad" = tidak dipilih klien);
    hanya berlaku bila setidaknya satu foto di folder punya rating.
    -> (jumlah_foto_tercatat, jumlah_yang_kamu_ubah)"""
    cache = cache or CacheHasil(folder, tanda="")
    if not cache.prediksi:
        return 0, 0
    if cache.tinjau:
        catat_tinjauan(folder, cache)  # keputusan Tinjau lebih pasti daripada rating file
    status_semua = {kunci: baca_status_file(os.path.join(folder, pred["file"]), konfig)
                    for kunci, pred in cache.prediksi.items()}
    if not any(status_semua.values()):
        return 0, 0
    data = _muat()
    tercatat = diubah = 0
    for kunci, pred in cache.prediksi.items():
        if kunci in cache.tinjau:
            continue
        status_file = status_semua[kunci] or ([tanpa_rating] if tanpa_rating else [])
        if not status_file:
            continue
        # Bila JPEG dan sidecar berbeda, ambil yang tidak sama dengan prediksi (itu yang kamu ubah).
        akhir = next((s for s in status_file if s != pred["status"]), pred["status"])
        if akhir == pred["status"] == "Good":
            akhir = good_tak_diubah()  # dibiarkan Good: setuju, atau sekadar tidak disentuh?
        data[f"{os.path.normcase(os.path.abspath(folder))}|{kunci}"] = {
            "fitur": cache.fitur.get(kunci, {}),
            "ai": cache.data.get(kunci) or cache.hasil_semua.get(kunci),
            "visual": cache.visual.get(kunci),
            "prediksi": pred["status"],
            "akhir": akhir,
            "waktu": int(time.time()),
        }
        tercatat += 1
        diubah += akhir != pred["status"]
    if tercatat:
        _simpan(data)
    return tercatat, diubah


def _baris(folder, cache, kunci, prediksi, akhir, sumber):
    return f"{os.path.normcase(os.path.abspath(folder))}|{kunci}", {
        "fitur": cache.fitur.get(kunci, {}),
        "ai": cache.data.get(kunci) or cache.hasil_semua.get(kunci),
        "visual": cache.visual.get(kunci),
        "prediksi": prediksi,
        "akhir": akhir,
        "sumber": sumber,
        "waktu": int(time.time()),
    }


def catat_tinjauan(folder, cache):
    """Setiap foto yang kamu lihat di layar Tinjau = satu keputusan pasti (diubah atau disetujui).
    -> (jumlah_tercatat, jumlah_yang_kamu_ubah)"""
    data = _muat()
    tercatat = diubah = 0
    for kunci, akhir in cache.tinjau.items():
        pred = cache.prediksi.get(kunci)
        if not pred:
            continue
        k, v = _baris(folder, cache, kunci, pred["status"], akhir, "tinjau")
        data[k] = v
        tercatat += 1
        diubah += akhir != pred["status"]
    if tercatat:
        _simpan(data)
    return tercatat, diubah


def ringkasan():
    """-> (total_foto, persen_prediksi_yang_kamu_setujui)"""
    data = _muat()
    if not data:
        return 0, None
    setuju = sum(1 for d in data.values() if d["akhir"] == d["prediksi"])
    return len(data), round(100 * setuju / len(data))


def mulai_selera_baru():
    """Pindahkan data sekarang ke arsip (menggantikan arsip lama), mulai dari kosong.
    -> jumlah foto yang diarsipkan."""
    data = _muat()
    if data:
        _simpan(data, FILE_ARSIP)
    _simpan({})
    return len(data)


def pulihkan_selera_lama():
    """Tukar data sekarang dengan arsip. -> jumlah foto yang dipulihkan (0 bila arsip kosong)."""
    try:
        with open(FILE_ARSIP, "r", encoding="utf-8") as f:
            arsip = json.load(f)
    except (OSError, ValueError):
        return 0
    sekarang = _muat()
    _simpan(arsip)
    _simpan(sekarang, FILE_ARSIP)
    return len(arsip)


def ada_arsip():
    return os.path.exists(FILE_ARSIP) and os.path.getsize(FILE_ARSIP) > 2
