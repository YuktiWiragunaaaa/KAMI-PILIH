"""Layar Tinjau: pilah manual langsung ke folder, dengan keyboard.

Panel kiri: tiga slot folder (1 Excellent, 2 Good, 3 Bad), zoom, dan info foto. Kanan: foto
besar + pita kelompok foto serupa. Tekan 1 / 2 / 3: foto langsung disalin/dipindah ke folder
slot itu, lalu lanjut. Saran AI tetap terlihat, dan setiap keputusan dicatat sebagai data
belajar (lebih jujur daripada rating yang dibiarkan).

Jendela sendiri berlatar abu gelap netral (meja lampu): warna foto tidak dipengaruhi tema,
dan tidak bertabrakan dengan ukuran/animasi jendela utama yang ringkas.
"""

import hashlib
import os
import threading
from collections import OrderedDict

import numpy as np
from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import belajar, pisah, visual
from . import metadata as metadata_xmp
from .analisis import BATAS_CLIP, EKSTENSI_RAW, _buka_gambar
from .cache import CacheHasil
from .tampilan import SENJA, SERIF

URUTAN = ("Excellent", "Good", "Bad")
LATAR = "#1B1A19"          # abu gelap netral (meja lampu): warna foto tidak terpengaruh
KARTU = "#262523"          # panel melayang
TOMBOL = "#33312E"
PANEL = "#2C2B28"          # alas gambar kecil
GARIS = "#3D3B37"
TEKS = "#ECEAE5"
REDUP = "#A19C93"          # kontras >= 4,5:1 di KARTU
WARNA_STATUS = {"Excellent": SENJA, "Good": "#8DAA86", "Bad": "#8A857C"}
WARNA_KARTU = WARNA_STATUS

GAYA = f"""
QWidget#Tinjau {{ background: {LATAR}; }}
QWidget#Tinjau * {{ font-family: Tahoma, "Segoe UI", sans-serif; }}
QWidget#Tinjau QLabel {{ color: {TEKS}; font-size: 13px; }}
QFrame#Panel {{ background: {KARTU}; border: 1px solid {GARIS}; border-radius: 14px; }}
QFrame#Panel QLabel {{ color: {TEKS}; font-size: 13px; border: 0; }}
QFrame#Panel QLabel#TJudul {{ font-family: {SERIF}; font-size: 20px; font-weight: 600; }}
QFrame#Panel QLabel#TBagian {{ font-family: {SERIF}; color: {REDUP}; font-size: 16px; font-weight: 600; }}
QFrame#Panel QLabel#TRedup {{ color: {REDUP}; font-size: 12px; }}
QFrame#Panel QLabel#TKey {{ background: {TOMBOL}; border-radius: 5px; color: {TEKS};
    font-size: 12px; font-weight: 600; qproperty-alignment: AlignCenter; }}
QFrame#Panel QLabel#TKeyAktif {{ background: {TEKS}; border-radius: 5px; color: {LATAR};
    font-size: 12px; font-weight: 600; qproperty-alignment: AlignCenter; }}
QPushButton#TLokasi {{ background: {TOMBOL}; color: {TEKS}; border: 1px solid {GARIS}; border-radius: 8px;
    padding: 0 12px; text-align: left; font-size: 13px; }}
QPushButton#TLokasi:hover {{ border: 1px solid {REDUP}; }}
QPushButton#TSeg {{ background: {TOMBOL}; color: {REDUP}; border: 1px solid {GARIS}; padding: 6px 0; font-size: 12px; }}
QPushButton#TSeg:checked {{ background: {SENJA}; color: {LATAR}; border: 1px solid {SENJA}; font-weight: 600; }}
QPushButton#TSelesai {{ background: {SENJA}; color: {LATAR}; border: 0; border-radius: 8px;
    padding: 9px 0; font-size: 13px; font-weight: 600; }}
QPushButton#TSelesai:hover {{ background: #D9954A; }}
QProgressBar#TProgres {{ background: {TOMBOL}; border: 0; border-radius: 2px; }}
QProgressBar#TProgres::chunk {{ background: {SENJA}; border-radius: 2px; }}
QScrollArea#Foto {{ background: {LATAR}; border: 0; }}
QScrollArea#Foto > QWidget > QWidget {{ background: {LATAR}; }}
"""


# ---------------------------------------------------------------------------
# Memuat gambar
# ---------------------------------------------------------------------------
def muat_gambar(path, sisi):
    """PIL -> QImage, sisi terpanjang <= sisi (0 = ukuran asli). JPEG di-decode langsung kecil."""
    if os.path.splitext(path)[1].lower() in EKSTENSI_RAW:
        gambar, _ = _buka_gambar(path)
    else:
        gambar = Image.open(path)
        if sisi:
            gambar.draft("RGB", (sisi, sisi))
        gambar = ImageOps.exif_transpose(gambar).convert("RGB")
    if sisi:
        gambar.thumbnail((sisi, sisi), Image.Resampling.LANCZOS if sisi <= 300 else Image.Resampling.BILINEAR)
    data = gambar.tobytes()
    return QImage(data, gambar.width, gambar.height, gambar.width * 3, QImage.Format.Format_RGB888).copy()


def info_exif(path):
    """Baris info singkat dari EXIF: kamera, lensa/fokal, eksposur, waktu."""
    try:
        with Image.open(path) as g:
            exif = g.getexif()
            rinci = exif.get_ifd(0x8769)
    except Exception:
        return []
    baris = []
    if exif.get(0x0110):
        baris.append(str(exif.get(0x0110)).strip())
    bagian = []
    if rinci.get(0x920A):
        bagian.append(f"{float(rinci[0x920A]):.0f} mm")
    if rinci.get(0x829D):
        bagian.append(f"f/{float(rinci[0x829D]):.1f}".replace(".0", ""))
    if rinci.get(0x829A):
        t = float(rinci[0x829A])
        bagian.append(f"1/{round(1 / t)} s" if 0 < t < 1 else f"{t:g} s")
    if rinci.get(0x8827):
        bagian.append(f"ISO {rinci[0x8827]}")
    if bagian:
        baris.append("  ·  ".join(bagian))
    waktu = rinci.get(0x9003) or exif.get(0x0132)
    if waktu:
        baris.append(str(waktu))
    return baris


class Pemuat(QObject):
    """Memuat gambar di thread latar, menyimpan beberapa terakhir di memori."""
    siap = Signal(str, int, QImage)

    def __init__(self, batas=40):
        super().__init__()
        self._simpanan = OrderedDict()
        self._sedang = set()
        self._batas = batas
        self._kunci = threading.Lock()

    def ambil(self, path, sisi):
        kunci = (path, sisi)
        if kunci in self._simpanan:
            self._simpanan.move_to_end(kunci)
            return self._simpanan[kunci]
        with self._kunci:
            if kunci in self._sedang:
                return None
            self._sedang.add(kunci)
        threading.Thread(target=self._kerja, args=(path, sisi), daemon=True).start()
        return None

    def _kerja(self, path, sisi):
        try:
            gambar = muat_gambar(path, sisi)
        except Exception:
            gambar = QImage()
        self.siap.emit(path, sisi, gambar)

    def simpan(self, path, sisi, gambar):
        with self._kunci:
            self._sedang.discard((path, sisi))
        self._simpanan[(path, sisi)] = gambar
        while len(self._simpanan) > self._batas:
            self._simpanan.popitem(last=False)

    def lupakan(self, path):
        for k in [k for k in self._simpanan if k[0] == path]:
            del self._simpanan[k]


# ---------------------------------------------------------------------------
# Widget kecil
# ---------------------------------------------------------------------------
class Mini(QWidget):
    """Satu foto di pita kelompok: gambar kecil + garis status di bawahnya."""
    diklik = Signal(int)
    TINGGI = 96

    def __init__(self, indeks):
        super().__init__()
        self.indeks = indeks
        self.gambar = None
        self.status = "Bad"
        self.aktif = False
        self.setFixedSize(int(self.TINGGI * 0.72) + 8, self.TINGGI + 12)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):
        self.diklik.emit(self.indeks)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        kotak = self.rect().adjusted(4, 4, -4, -8)
        p.fillRect(kotak, QColor(PANEL))
        if self.gambar is not None and not self.gambar.isNull():
            pix = QPixmap.fromImage(self.gambar).scaled(kotak.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation)
            x = kotak.x() + (kotak.width() - pix.width()) // 2
            y = kotak.y() + (kotak.height() - pix.height()) // 2
            if self.status == "Bad" and not self.aktif:
                p.setOpacity(0.45)
            p.drawPixmap(x, y, pix)
            p.setOpacity(1.0)
        if self.aktif:
            p.setPen(QPen(QColor(TEKS), 2))
            p.drawRect(kotak.adjusted(-2, -2, 1, 1))
        garis = self.rect().adjusted(6, self.height() - 5, -6, -2)
        p.fillRect(garis, QColor(WARNA_STATUS[self.status]))
        p.end()


class BarisSlot(QWidget):
    """[1]  Excellent                     12   — tombol, folder, dan jumlah fotonya."""

    def __init__(self, nomor, status):
        super().__init__()
        self.status = status
        tata = QHBoxLayout(self)
        tata.setContentsMargins(0, 0, 0, 0)
        tata.setSpacing(10)
        self.nomor = QLabel(str(nomor))
        self.nomor.setObjectName("TKey")
        self.nomor.setFixedSize(24, 24)
        tata.addWidget(self.nomor)
        nama = QLabel(status)
        nama.setStyleSheet(f"color: {WARNA_KARTU[status]}; font-weight: 600;")
        tata.addWidget(nama, 1)
        self.jumlah = QLabel("")
        self.jumlah.setObjectName("TRedup")
        tata.addWidget(self.jumlah)

    def tampilkan(self, jumlah, aktif):
        self.jumlah.setText(str(jumlah))
        self.nomor.setObjectName("TKeyAktif" if aktif else "TKey")
        self.nomor.style().unpolish(self.nomor)
        self.nomor.style().polish(self.nomor)


# ---------------------------------------------------------------------------
# Jendela
# ---------------------------------------------------------------------------
class JendelaTinjau(QWidget):
    selesai = Signal(int, int)  # (jumlah ditinjau, jumlah diubah)

    def __init__(self, folder, konfig=None, pengaturan=None, induk=None):
        super().__init__(induk, Qt.WindowType.Window)
        self.setObjectName("Tinjau")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(GAYA)
        self.setWindowTitle(f"Tinjau · {os.path.basename(folder)}")
        self.folder = folder
        self.konfig = konfig
        self.pengaturan = pengaturan
        self.cache = CacheHasil(folder, tanda="")
        self._kelompok = self._susun()
        self._g = self._f = 0
        self._zoom_penuh = False
        self._gambar_tampil = None
        self.pemuat = Pemuat()
        self.pemuat.siap.connect(self._gambar_siap)
        self._simpan_tunda = QTimer(self)
        self._simpan_tunda.setSingleShot(True)
        self._simpan_tunda.setInterval(1200)
        self._simpan_tunda.timeout.connect(self.simpan)
        self._bangun()
        self._pintasan()
        self._perbarui_slot()
        self._lompat_ke_belum_ditinjau()
        self._tampilkan()

    # ---- pengaturan slot --------------------------------------------------
    def _baca(self, kunci, bawaan):
        return self.pengaturan.value(f"tinjau/{kunci}", bawaan) if self.pengaturan else bawaan

    def _tulis(self, kunci, nilai):
        if self.pengaturan:
            self.pengaturan.setValue(f"tinjau/{kunci}", nilai)

    def lokasi_induk(self):
        """Satu lokasi untuk semua; di dalamnya dibuat folder Excellent, Good, Bad."""
        return str(self._baca(self._kunci_induk(), "")) or self.folder

    def _kunci_induk(self):
        # Path berisi garis miring = pemisah grup QSettings; pakai sidik pendek per folder sesi.
        return "induk_" + hashlib.sha1(os.path.normcase(self.folder).encode("utf-8")).hexdigest()[:12]

    def folder_slot(self, status):
        return os.path.join(self.lokasi_induk(), status)

    @property
    def pindah(self):
        return self.mode_pindah.isChecked()

    @property
    def sidecar(self):
        return False  # salinan cukup foto; bila dipindah, .xmp selalu ikut

    # ---- data -------------------------------------------------------------
    def _susun(self):
        """Kelompok foto serupa dari sortir terakhir. Cache lama tanpa info kelompok:
        foto berurutan yang sidik jari visualnya hampir sama digabung."""
        ada = [k for k, p in self.cache.prediksi.items() if os.path.exists(self._path(k))]
        ada.sort(key=lambda k: self.cache.prediksi[k]["file"].lower())
        if all(self.cache.prediksi[k].get("grup") is not None for k in ada):
            per_grup = {}
            for k in ada:
                per_grup.setdefault(self.cache.prediksi[k]["grup"], []).append(k)
            kelompok = list(per_grup.values())
            kelompok.sort(key=lambda a: self.cache.prediksi[a[0]]["file"].lower())
            return kelompok
        kelompok, sebelumnya = [], None
        for k in ada:
            v = self.cache.visual.get(k)
            v = visual.ke_vektor(v) if v else None
            if v is not None and sebelumnya is not None and kelompok and float(np.dot(v, sebelumnya)) >= BATAS_CLIP:
                kelompok[-1].append(k)
            else:
                kelompok.append([k])
            sebelumnya = v
        return kelompok

    def _kunci(self, g=None, f=None):
        g = self._g if g is None else g
        return self._kelompok[g][self._f if f is None else f]

    def _path(self, kunci):
        """Lokasi foto sekarang (bisa sudah dipindah ke folder slot)."""
        nama = self.cache.prediksi[kunci]["file"]
        asli = os.path.join(self.folder, nama)
        lokasi = self.cache.lokasi.get(kunci)
        if lokasi and not os.path.exists(asli) and os.path.exists(os.path.join(lokasi, nama)):
            return os.path.join(lokasi, nama)
        return asli

    def status(self, kunci):
        return self.cache.tinjau.get(kunci, self.cache.prediksi[kunci]["status"])

    def _lompat_ke_belum_ditinjau(self):
        for g, anggota in enumerate(self._kelompok):
            for f, k in enumerate(anggota):
                if k not in self.cache.tinjau:
                    self._g, self._f = g, f
                    return

    # ---- UI ---------------------------------------------------------------
    def _bangun(self):
        tata = QHBoxLayout(self)
        tata.setContentsMargins(16, 16, 16, 16)
        tata.setSpacing(0)

        panel = QFrame(self)  # melayang: bukan bagian tata letak, diposisikan di resizeEvent
        panel.setObjectName("Panel")
        panel.setFixedWidth(272)
        kiri = QVBoxLayout(panel)
        kiri.setContentsMargins(16, 16, 16, 16)
        kiri.setSpacing(8)
        judul = QLabel(os.path.basename(self.folder))
        judul.setObjectName("TJudul")
        judul.setWordWrap(True)
        kiri.addWidget(judul)
        self.progres = QProgressBar()
        self.progres.setObjectName("TProgres")
        self.progres.setTextVisible(False)
        self.progres.setFixedHeight(4)
        kiri.addWidget(self.progres)
        self.label_posisi = self._label("", "TRedup")
        kiri.addWidget(self.label_posisi)

        kiri.addSpacing(10)
        kiri.addWidget(self._label("Folder", "TBagian"))
        self.tombol_lokasi = QPushButton()
        self.tombol_lokasi.setObjectName("TLokasi")
        self.tombol_lokasi.setFixedHeight(34)
        self.tombol_lokasi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tombol_lokasi.clicked.connect(self._pilih_lokasi)
        kiri.addWidget(self.tombol_lokasi)
        self.slot = {}
        for n, st in enumerate(URUTAN, 1):
            b = BarisSlot(n, st)
            self.slot[st] = b
            kiri.addWidget(b)

        kiri.addSpacing(10)
        kiri.addWidget(self._label("File", "TBagian"))
        self.mode_salin, self.mode_pindah = self._segmen(kiri, "Salin", "Pindah")
        (self.mode_pindah if str(self._baca("pindah", "false")).lower() == "true" else self.mode_salin).setChecked(True)
        self.mode_pindah.toggled.connect(lambda v: self._tulis("pindah", v))

        kiri.addSpacing(10)
        kiri.addWidget(self._label("Zoom", "TBagian"))
        self.zoom_pas, self.zoom_penuh = self._segmen(kiri, "Pas", "100%")
        self.zoom_pas.setChecked(True)
        self.zoom_penuh.toggled.connect(self._atur_zoom)

        kiri.addSpacing(10)
        kiri.addWidget(self._label("Info", "TBagian"))
        self.label_file = self._label("", None)
        self.label_saran = self._label("", None)
        self.label_exif = self._label("", "TRedup", wrap=True)
        for w in (self.label_file, self.label_saran, self.label_exif):
            kiri.addWidget(w)
        self.label_pesan = self._label("", "TRedup", wrap=True)
        kiri.addWidget(self.label_pesan)

        kiri.addSpacing(10)
        kiri.addWidget(self._label("Spasi: ikut saran AI.   Z: zoom.\nKiri, kanan: foto.   Atas, bawah: kelompok.", "TRedup", wrap=True))
        kiri.addSpacing(4)
        tombol_selesai = QPushButton("Selesai")
        tombol_selesai.setObjectName("TSelesai")
        tombol_selesai.setCursor(Qt.CursorShape.PointingHandCursor)
        tombol_selesai.clicked.connect(self.close)
        kiri.addWidget(tombol_selesai)
        self.panel = panel
        bayang = QGraphicsDropShadowEffect(panel)
        bayang.setBlurRadius(36)
        bayang.setOffset(0, 8)
        bayang.setColor(QColor(0, 0, 0, 120))
        panel.setGraphicsEffect(bayang)
        # Keyboard milik pemilahan: kontrol di panel tidak mengambil fokus (Spasi bukan centang).
        for w in panel.findChildren(QWidget):
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        kanan = QVBoxLayout()
        kanan.setSpacing(10)
        self.gulir = QScrollArea()
        self.gulir.setObjectName("Foto")
        self.gulir.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gulir.setWidgetResizable(False)
        self.foto = QLabel()
        self.foto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gulir.setWidget(self.foto)
        self.gulir.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        kanan.addWidget(self.gulir, 1)
        self.label_keputusan = self._label("", None)
        self.label_keputusan.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kanan.addWidget(self.label_keputusan)
        self.pita = QHBoxLayout()
        self.pita.setSpacing(2)
        self.pita.addStretch(1)
        self.pita.addStretch(1)
        kanan.addLayout(self.pita)
        self._mini = []
        tata.addSpacing(272 + 24)  # ruang di bawah panel agar foto tidak tertutup
        tata.addLayout(kanan, 1)
        panel.raise_()

    def _segmen(self, tata, a, b):
        """Dua tombol bersambung, satu aktif (pengganti radio/centang)."""
        baris = QHBoxLayout()
        baris.setSpacing(0)
        grup = QButtonGroup(self)
        tombol = []
        for i, teks in enumerate((a, b)):
            t = QPushButton(teks)
            t.setObjectName("TSeg")
            t.setCheckable(True)
            t.setCursor(Qt.CursorShape.PointingHandCursor)
            t.setStyleSheet("border-top-left-radius: 6px; border-bottom-left-radius: 6px;" if i == 0 else
                            "border-top-right-radius: 6px; border-bottom-right-radius: 6px;")
            grup.addButton(t)
            baris.addWidget(t, 1)
            tombol.append(t)
        tata.addLayout(baris)
        return tombol

    @staticmethod
    def _label(teks, nama, wrap=False):
        lbl = QLabel(teks)
        if nama:
            lbl.setObjectName(nama)
        lbl.setWordWrap(wrap)
        return lbl

    def _pintasan(self):
        peta = {
            "1": lambda: self.putuskan("Excellent"), "2": lambda: self.putuskan("Good"),
            "3": lambda: self.putuskan("Bad"), "Space": lambda: self.putuskan(None),
            "Right": lambda: self.geser(1), "Left": lambda: self.geser(-1),
            "Down": lambda: self.ganti_kelompok(1), "Up": lambda: self.ganti_kelompok(-1),
            "Z": lambda: (self.zoom_pas if self._zoom_penuh else self.zoom_penuh).setChecked(True),
            "Escape": self.close,
        }
        for kunci, fungsi in peta.items():
            p = QShortcut(QKeySequence(kunci), self, activated=fungsi)
            p.setContext(Qt.ShortcutContext.WindowShortcut)

    def _perbarui_slot(self, aktif=None):
        induk = self.lokasi_induk()
        nama = "Folder sesi ini" if os.path.normcase(induk) == os.path.normcase(self.folder) else os.path.basename(induk)
        self.tombol_lokasi.setText(nama)
        self.tombol_lokasi.setToolTip(f"{induk}\nBerisi folder Excellent, Good, dan Bad. Klik untuk ganti lokasi.")
        hitung = {st: 0 for st in URUTAN}
        for k in self.cache.tinjau:
            if k in self.cache.lokasi:
                hitung[self.cache.tinjau[k]] += 1
        for st, b in self.slot.items():
            b.tampilkan(hitung[st], st == aktif)

    def _pilih_lokasi(self):
        path = QFileDialog.getExistingDirectory(self, "Lokasi folder Excellent, Good, Bad", self.lokasi_induk())
        if path:
            self._tulis(self._kunci_induk(), os.path.normpath(path))
            self._perbarui_slot(self.status(self._kunci()) if self._kelompok else None)

    # ---- tampilan foto ------------------------------------------------------
    def _isi_pita(self):
        for m in self._mini:
            self.pita.removeWidget(m)
            m.deleteLater()
        self._mini = []
        for f, kunci in enumerate(self._kelompok[self._g]):
            m = Mini(f)
            m.diklik.connect(self._klik_mini)
            m.gambar = self.pemuat.ambil(self._path(kunci), 240)
            self.pita.insertWidget(self.pita.count() - 1, m)
            self._mini.append(m)
        self._pita_g = self._g

    def _klik_mini(self, f):
        self._f = f
        self._tampilkan()

    def _sisi(self):
        if self._zoom_penuh:
            return 0
        v = self.gulir.viewport().size()
        return max(1200, int(max(v.width(), v.height()) * self.devicePixelRatioF()))

    def _tampilkan(self):
        if not self._kelompok:
            self.label_posisi.setText("Belum ada hasil sortir di folder ini.")
            return
        if getattr(self, "_pita_g", None) != self._g:
            self._isi_pita()
        kunci = self._kunci()
        path = self._path(kunci)
        gambar = self.pemuat.ambil(path, self._sisi())
        self._gambar_tampil = gambar
        self._pasang_gambar()
        for m in self._mini:
            k = self._kelompok[self._g][m.indeks]
            m.aktif = m.indeks == self._f
            m.status = self.status(k)
            m.update()
        st = self.status(kunci)
        pred = self.cache.prediksi[kunci]["status"]
        if kunci not in self.cache.tinjau:
            teks = f"Saran AI: {st}"
        elif st == pred:
            teks = f"{st}  ·  sesuai AI"
        else:
            teks = f"{st}  ·  diubah dari {pred}"
        self.label_keputusan.setText(teks)
        self.label_keputusan.setStyleSheet(f"color: {WARNA_KARTU[st]}; font-weight: 600;")
        self._perbarui_slot(st if kunci in self.cache.tinjau else None)

        anggota = self._kelompok[self._g]
        self.progres.setMaximum(max(1, self._total()))
        self.progres.setValue(len(self.cache.tinjau))
        self.label_posisi.setText(f"{len(self.cache.tinjau)} / {self._total()} dipilah\n"
                                  f"kelompok {self._g + 1}/{len(self._kelompok)}, foto {self._f + 1}/{len(anggota)}")
        self.label_file.setText(os.path.basename(path))
        skor = self.cache.prediksi[kunci].get("skor")
        self.label_saran.setText(f"AI: {pred}" + (f"  ·  skor {skor}" if skor is not None else ""))
        self.label_saran.setStyleSheet(f"color: {WARNA_KARTU[pred]};")
        lokasi = self.cache.lokasi.get(kunci)
        exif = info_exif(path)
        if lokasi:
            exif.append(f"Sudah di folder {os.path.basename(lokasi)}")
        self.label_exif.setText("\n".join(exif))
        self._muat_dulu()

    def _total(self):
        return sum(len(a) for a in self._kelompok)

    def _pasang_gambar(self):
        g = self._gambar_tampil
        if g is None or g.isNull():
            self.foto.setPixmap(QPixmap())
            self.foto.resize(self.gulir.viewport().size())
            return
        if self._zoom_penuh:
            pix = QPixmap.fromImage(g)
        else:
            pix = QPixmap.fromImage(g).scaled(self.gulir.viewport().size(), Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation)
        self.foto.setPixmap(pix)
        self.foto.resize(pix.size() if self._zoom_penuh else self.gulir.viewport().size())
        if self._zoom_penuh:  # mulai dari tengah foto
            self.gulir.horizontalScrollBar().setValue(self.gulir.horizontalScrollBar().maximum() // 2)
            self.gulir.verticalScrollBar().setValue(self.gulir.verticalScrollBar().maximum() // 2)

    def _atur_zoom(self, penuh):
        self._zoom_penuh = penuh
        self._tampilkan()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.panel.adjustSize()
        self.panel.move(24, 24)
        if not self._zoom_penuh:
            self._pasang_gambar()

    def _muat_dulu(self):
        """Siapkan foto berikutnya agar berpindah terasa instan."""
        if self._zoom_penuh:
            return
        sisi = self._sisi()
        for g, f in self._berikut(2):
            self.pemuat.ambil(self._path(self._kunci(g, f)), sisi)

    def _berikut(self, n):
        g, f, hasil = self._g, self._f, []
        for _ in range(n):
            f += 1
            if f >= len(self._kelompok[g]):
                g, f = g + 1, 0
                if g >= len(self._kelompok):
                    break
            hasil.append((g, f))
        return hasil

    def _gambar_siap(self, path, sisi, gambar):
        self.pemuat.simpan(path, sisi, gambar)
        if not self._kelompok:
            return
        if sisi == 240:
            for m in self._mini:
                if self._path(self._kelompok[self._g][m.indeks]) == path:
                    m.gambar = gambar
                    m.update()
        elif path == self._path(self._kunci()) and sisi == self._sisi():
            self._gambar_tampil = gambar
            self._pasang_gambar()

    # ---- aksi -------------------------------------------------------------
    def putuskan(self, st):
        """Tetapkan status (None = setujui yang tampil), taruh file di folder slot, lalu lanjut."""
        if not self._kelompok:
            return
        kunci = self._kunci()
        st = st or self.status(kunci)
        try:
            self._taruh_file(kunci, st)
            self.label_pesan.setText("")
        except OSError as error:
            self.label_pesan.setText(f"Gagal memindah file: {error}")
            return
        self.cache.tinjau[kunci] = st
        self._simpan_tunda.start()
        self.geser(1, berhenti_di_akhir=True)

    def _taruh_file(self, kunci, st):
        """Samakan isi folder dengan keputusan: foto ada di folder slot status `st` saja."""
        nama = self.cache.prediksi[kunci]["file"]
        asal = os.path.dirname(self._path(kunci))   # tempat file sebenarnya sekarang
        lama = self.cache.lokasi.get(kunci)
        tujuan = self.folder_slot(st)
        try:  # label di editor ikut sama; gagal menulis XMP tidak menghentikan pemilahan
            metadata_xmp.tulis_status(os.path.join(asal, nama), st, konfig=self.konfig)
        except Exception:
            pass
        if self.pindah or (lama and asal == lama):
            # File asli sedang (atau akan) berada di folder slot: pindahkan sepenuhnya.
            ke = tujuan or self.folder
            if os.path.normcase(ke) != os.path.normcase(asal):
                pisah.taruh(asal, nama, ke, pindah=True)
                self.pemuat.lupakan(os.path.join(asal, nama))
            self.cache.lokasi.pop(kunci, None)
            if tujuan:
                self.cache.lokasi[kunci] = tujuan
            return
        if lama and (not tujuan or os.path.normcase(lama) != os.path.normcase(tujuan)):
            pisah.hapus_salinan(lama, nama)  # salinan lama milik status sebelumnya
            self.cache.lokasi.pop(kunci, None)
        if tujuan and kunci not in self.cache.lokasi:
            pisah.taruh(asal, nama, tujuan, pindah=False, sertakan_sidecar=self.sidecar)
            self.cache.lokasi[kunci] = tujuan

    def geser(self, arah, berhenti_di_akhir=False):
        if not self._kelompok:
            return
        f = self._f + arah
        if 0 <= f < len(self._kelompok[self._g]):
            self._f = f
        elif arah > 0 and self._g + 1 < len(self._kelompok):
            self._g, self._f = self._g + 1, 0
        elif arah < 0 and self._g > 0:
            self._g -= 1
            self._f = len(self._kelompok[self._g]) - 1
        elif berhenti_di_akhir:
            self._tampilkan()
            self.label_pesan.setText("Ini foto terakhir. Klik Selesai bila sudah cukup.")
            return
        self._tampilkan()

    def ganti_kelompok(self, arah):
        g = self._g + arah
        if 0 <= g < len(self._kelompok):
            self._g, self._f = g, 0
            self._tampilkan()

    def simpan(self):
        """Tulis keputusan dan lokasi file ke cache folder."""
        self._simpan_tunda.stop()
        segar = CacheHasil(self.folder, tanda="")  # jangan menimpa hasil sortir yang mungkin lebih baru
        segar.tinjau = self.cache.tinjau
        segar.lokasi = self.cache.lokasi
        if segar.prediksi:
            segar.tulis()

    def closeEvent(self, e):
        self.simpan()
        tercatat, diubah = belajar.catat_tinjauan(self.folder, self.cache) if self.cache.tinjau else (0, 0)
        self.selesai.emit(tercatat, diubah)
        super().closeEvent(e)

    def sizeHint(self):
        return QSize(1280, 860)
