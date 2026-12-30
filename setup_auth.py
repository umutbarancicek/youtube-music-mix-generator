import json
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext

from ytmusicapi import YTMusic
from ytmusicapi.auth.browser import setup_browser
from ytmusicapi.helpers import initialize_headers

BASE_DIR = Path(__file__).resolve().parent
BROWSER_PATH = BASE_DIR / "browser.json"


def parse_input_to_headers(raw_text: str) -> str:
    """
    Hem 'Copy as cURL (bash/cmd)', hem 'Copy as fetch', hem de
    doğrudan 'Request Headers' kopyalarını destekler.
    """
    text = raw_text.strip()

    # Eğer cURL formatındaysa (-H veya -b içeriyorsa)
    if text.startswith("curl ") or " -H " in text or " --header " in text:
        clean = text.replace("^", "").replace("\\\n", " ").replace("\\\r\n", " ")
        headers_dict: dict[str, str] = {}

        # -H "key: value" veya -H 'key: value' yakala
        for match in re.finditer(r'(?:-H|--header)\s+["\']([^"\']+?)["\']', clean):
            line = match.group(1)
            if ":" in line and not line.startswith(":"):
                k, v = line.split(":", 1)
                headers_dict[k.strip().lower()] = v.strip()

        # Chrome yeni sürümlerde cookie'yi -b '...' olarak verir
        cookie_match = re.search(r'(?:-b|--cookie)\s+["\']([^"\']+?)["\']', clean)
        if cookie_match:
            headers_dict["cookie"] = cookie_match.group(1).strip()

        if "cookie" in headers_dict:
            if "x-goog-authuser" not in headers_dict:
                headers_dict["x-goog-authuser"] = "0"
            lines = [f"{k}: {v}" for k, v in headers_dict.items()]
            return "\n".join(lines)

    return text


def save_and_verify(raw_text: str) -> tuple[bool, str]:
    if not raw_text.strip():
        return False, "Lütfen önce kopyaladığınız veriyi yapıştırın."

    try:
        normalized = parse_input_to_headers(raw_text)
        setup_browser(filepath=str(BROWSER_PATH), headers_raw=normalized)
    except Exception as e:
        return False, f"Başlık verisi ayrıştırılamadı:\n{e}"

    try:
        yt = YTMusic(str(BROWSER_PATH))
        playlists = yt.get_library_playlists(limit=25)
        pl_names = [f"• {p.get('title')} ({p.get('count', '?')} şarkı)" for p in playlists]
        summary = "\n".join(pl_names[:15])
        return True, f"Bağlantı başarılı! browser.json kaydedildi.\n\nBulunan Listeleriniz:\n{summary}"
    except Exception as e:
        return False, f"browser.json oluşturuldu ancak hesap doğrulaması başarısız oldu:\n{e}"


def run_gui() -> None:
    root = tk.Tk()
    root.title("YouTube Music - Tek Seferlik Hesap Bağlantısı")
    root.geometry("680x520")
    root.configure(padx=16, pady=16)

    instructions = (
        "TEK SEFERLİK KURULUM ADIMLARI (30 Saniye):\n\n"
        "1. Tarayıcınızda music.youtube.com adresini açın (giriş yapmış olduğunuzdan emin olun).\n"
        "2. F12 tuşuna basıp üstten 'Network' (Ağ) sekmesine geçin ve arama kutusuna 'browse' yazın.\n"
        "3. Sayfada 'Kitaplık' (Library) sekmesine tıklayın; listede çıkan 'browse?...' satırına SAĞ tıklayın.\n"
        "4. 'Copy' -> 'Copy as cURL (bash)' (veya Copy Request Headers) seçeneğine tıklayın.\n"
        "5. Aşağıdaki 'Panodan Yapıştır ve Bağlan' butonuna tıklayın. (Bu işlem sadece 1 kez yapılır!)"
    )

    lbl = tk.Label(root, text=instructions, justify="left", anchor="w", font=("Segoe UI", 10))
    lbl.pack(fill="x", pady=(0, 10))

    txt = scrolledtext.ScrolledText(root, height=12, font=("Consolas", 9))
    txt.pack(fill="both", expand=True, pady=(0, 10))

    def on_paste_and_save() -> None:
        content = txt.get("1.0", tk.END).strip()
        if not content:
            try:
                content = root.clipboard_get()
                txt.insert("1.0", content)
            except Exception:
                pass
        ok, msg = save_and_verify(content)
        if ok:
            messagebox.showinfo("Başarılı", msg)
            root.destroy()
        else:
            messagebox.showerror("Hata", msg)

    btn = tk.Button(
        root,
        text="Panodan Yapıştır ve Bağlan",
        command=on_paste_and_save,
        bg="#1d8cf8",
        fg="white",
        font=("Segoe UI", 11, "bold"),
        pady=8,
    )
    btn.pack(fill="x")

    root.mainloop()


if __name__ == "__main__":
    run_gui()
