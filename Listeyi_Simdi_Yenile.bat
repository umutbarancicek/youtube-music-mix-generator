@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo YouTube Music 3 Gunluk Akilli Mix yenileniyor...
echo.
".\venv\Scripts\python.exe" "mix_generator.py" --force
echo.
if %ERRORLEVEL% EQU 0 (
    echo Islem basariyla tamamlandi! Masaustu YouTube Music uygulamanizdan listeyi gorebilirsiniz.
) else (
    echo Bir hata olustu. Lutfen mix_generator.log dosyasini kontrol edin.
)
pause
