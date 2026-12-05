"""Titik masuk aplikasi Singularity (dipakai PyInstaller; impor absolut agar semua modul ikut terpaket)."""
from sortir_ai.tampilan import main

if __name__ == "__main__":
    main()
