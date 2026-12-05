# Rilis versi baru Singularity ke GitHub Releases (dipakai pembaruan otomatis di aplikasi).
#
#   1. Naikkan __version__ di sortir_ai\__init__.py, misalnya 1.0.0 -> 1.0.1
#   2. Commit dan push perubahanmu
#   3. Jalankan:  powershell -ExecutionPolicy Bypass -File rilis.ps1 -Catatan "Apa yang baru"
#
# Butuh GitHub CLI (gh) yang sudah login: winget install GitHub.cli, lalu: gh auth login
param([string]$Catatan = "")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$baris = Select-String -Path "sortir_ai\__init__.py" -Pattern '__version__\s*=\s*"([^"]+)"'
if (-not $baris) { throw "__version__ tidak ditemukan di sortir_ai\__init__.py" }
$versi = $baris.Matches[0].Groups[1].Value
$tag = "v$versi"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) belum terpasang. Pasang: winget install GitHub.cli, lalu jalankan: gh auth login"
}
if (git status --porcelain) { throw "Masih ada perubahan yang belum di-commit. Commit dan push dulu." }
git fetch --tags --quiet
if (git tag --list $tag) { throw "Tag $tag sudah ada. Naikkan __version__ di sortir_ai\__init__.py dulu." }

Write-Host "Menjalankan tes..."
& .venv\Scripts\python.exe -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw "Tes gagal; rilis dibatalkan." }

Write-Host "Membuat Singularity.exe $versi..."
& .venv\Scripts\python.exe -m PyInstaller --noconfirm Singularity.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller gagal." }

if (-not $Catatan) { $Catatan = "Singularity $versi" }
Write-Host "Mengunggah $tag ke GitHub..."
gh release create $tag "dist\Singularity.exe" --title "Singularity $versi" --notes $Catatan --target (git rev-parse HEAD)
if ($LASTEXITCODE -ne 0) { throw "gh release create gagal." }
Write-Host "Selesai: $tag dirilis. Aplikasi yang terpasang akan menawarkan pembaruan saat dibuka."
