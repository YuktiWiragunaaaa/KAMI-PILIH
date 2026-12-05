"""Pembaruan otomatis dari GitHub Releases.

Alur: aplikasi mengecek rilis terbaru saat dibuka (di thread latar), menawarkan tombol
Perbarui, mengunduh Singularity.exe baru ke %APPDATA%\\SortirAI\\pembaruan, memeriksa ukuran
dan SHA-256-nya, lalu sebuah skrip kecil menunggu aplikasi tertutup, mengganti .exe lama, dan
membukanya lagi. Hanya berlaku untuk versi .exe (PyInstaller); versi .bat diperbarui lewat git.
"""

import hashlib
import json
import os
import subprocess
import sys
import urllib.request

from . import __version__

REPO = "YuktiWiragunaaaa/KAMI-PILIH"
NAMA_ASET = "Singularity.exe"
URL_API = f"https://api.github.com/repos/{REPO}/releases/latest"
FOLDER = os.path.join(os.getenv("APPDATA", os.path.expanduser("~")), "SortirAI", "pembaruan")
_HEADER = {"User-Agent": f"Singularity/{__version__}", "Accept": "application/vnd.github+json"}


def bisa_memperbarui():
    """Hanya .exe hasil PyInstaller yang bisa mengganti dirinya sendiri."""
    return bool(getattr(sys, "frozen", False)) and os.name == "nt"


def _angka(versi):
    """'v1.2.10' -> (1, 2, 10); bagian yang bukan angka dianggap 0."""
    bagian = []
    for b in str(versi).strip().lstrip("vV").split("."):
        digit = "".join(c for c in b if c.isdigit())
        bagian.append(int(digit) if digit else 0)
    return tuple(bagian + [0] * (3 - len(bagian)))


def lebih_baru(versi, dari=__version__):
    return _angka(versi) > _angka(dari)


def baca_rilis(data):
    """Data JSON rilis GitHub -> info pembaruan, atau None bila tidak ada .exe yang cocok."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    for aset in data.get("assets", []):
        if aset.get("name") == NAMA_ASET and aset.get("browser_download_url"):
            digest = aset.get("digest") or ""
            return {
                "versi": str(data.get("tag_name", "")).lstrip("vV"),
                "url": aset["browser_download_url"],
                "ukuran": int(aset.get("size") or 0),
                "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
                "catatan": (data.get("body") or "").strip(),
            }
    return None


def cek_terbaru(timeout=8):
    """-> info pembaruan bila ada versi lebih baru dari yang berjalan, selain itu None."""
    req = urllib.request.Request(URL_API, headers=_HEADER)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        info = baca_rilis(json.load(resp))
    return info if info and lebih_baru(info["versi"]) else None


def unduh(info, progres=None):
    """Unduh .exe baru, periksa ukuran & SHA-256. -> path file. Error -> ValueError/OSError."""
    os.makedirs(FOLDER, exist_ok=True)
    tujuan = os.path.join(FOLDER, f"Singularity-{info['versi']}.exe")
    sementara = tujuan + ".part"
    sha = hashlib.sha256()
    terunduh = 0
    req = urllib.request.Request(info["url"], headers={"User-Agent": _HEADER["User-Agent"]})
    with urllib.request.urlopen(req, timeout=30) as resp, open(sementara, "wb") as f:
        total = info["ukuran"] or int(resp.headers.get("Content-Length") or 0)
        while True:
            blok = resp.read(1024 * 256)
            if not blok:
                break
            f.write(blok)
            sha.update(blok)
            terunduh += len(blok)
            if progres and total:
                progres(int(100 * terunduh / total))
    if info["ukuran"] and terunduh != info["ukuran"]:
        os.remove(sementara)
        raise ValueError(f"Unduhan tidak lengkap ({terunduh} dari {info['ukuran']} byte).")
    if info["sha256"] and sha.hexdigest() != info["sha256"]:
        os.remove(sementara)
        raise ValueError("File unduhan tidak cocok dengan rilis (SHA-256 berbeda). Pembaruan dibatalkan.")
    os.replace(sementara, tujuan)
    return tujuan


def skrip_ganti(exe_baru, exe_lama, pid_tunggu):
    """Isi .bat yang menunggu aplikasi tertutup, mengganti .exe, lalu membukanya lagi."""
    tunggu = "\n".join(
        rf'"%SystemRoot%\System32\tasklist.exe" /FI "PID eq {pid}" 2>nul'
        rf' | "%SystemRoot%\System32\find.exe" "{pid}" >nul && (ping -n 2 127.0.0.1 >nul & goto tunggu)'
        for pid in pid_tunggu)
    return f"""@echo off
:tunggu
{tunggu}
set /a coba=0
:salin
copy /y "{exe_baru}" "{exe_lama}" >nul && goto buka
set /a coba+=1
if %coba% geq 15 goto gagal
ping -n 2 127.0.0.1 >nul
goto salin
:buka
del "{exe_baru}" >nul 2>nul
start "" "{exe_lama}"
(goto) 2>nul & del "%~f0"
:gagal
rem Skrip berjalan tanpa jendela: buka versi lama lagi agar pengguna tidak kehilangan aplikasi;
rem .exe baru tetap tersimpan dan ditawarkan lagi saat pengecekan berikutnya.
start "" "{exe_lama}"
"""


def pasang(exe_baru):
    """Jalankan skrip pengganti secara terpisah. Pemanggil harus segera menutup aplikasi."""
    if not bisa_memperbarui():
        raise RuntimeError("Pembaruan otomatis hanya untuk Singularity.exe.")
    # .exe satu file = proses pembuka (induk) + proses Python (anak); keduanya mengunci file.
    skrip = os.path.join(FOLDER, "ganti.bat")
    with open(skrip, "w", encoding="mbcs") as f:
        f.write(skrip_ganti(exe_baru, sys.executable, (os.getpid(), os.getppid())))
    # Path lengkap ke alat Windows (bukan find milik Git di PATH); jeda pakai ping karena
    # `timeout` butuh konsol, sedangkan skrip ini berjalan tanpa jendela.
    subprocess.Popen(["cmd", "/c", skrip], creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
