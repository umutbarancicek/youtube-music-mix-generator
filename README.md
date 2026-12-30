# YouTube Music Mix Generator

YouTube Music kütüphanendeki listelerden otomatik keşif listeleri oluşturan Python aracı.
Türkçe ve yabancı parçaları ayırır, Windows'ta arka planda zamanlanmış çalışır.

## Kurulum
1. `python -m venv venv` ve `venv\Scripts\pip install -r requirements.txt`
2. `Tek_Seferlik_Giris.bat` ile YouTube Music hesabını bağla (`browser.json` yerelde kalır, depoya eklenmez).
3. `config.json` içinde kaynak ve hedef listeleri düzenle.
4. `Listeyi_Simdi_Yenile.bat` ile hemen çalıştır veya `Arka_Plan_Gorevi_Kur.ps1` ile zamanla.
