import argparse
import json
import logging
import os
import random
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError, YTMusicUserError

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
LOG_PATH = BASE_DIR / "mix_generator.log"
OAUTH_PATH = BASE_DIR / "oauth.json"
BROWSER_PATH = BASE_DIR / "browser.json"
LOGIN_BAT_PATH = BASE_DIR / "Tek_Seferlik_Giris.bat"
AUTH_ALERT_COOLDOWN_HOURS = 6

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("ytmusic_mix")

# Sadece Türkçeye özgü harfler (Almanca ö/ü hariç tutuldu çünkü yabancı listede Almanca şarkılar var)
STRICT_TR_CHARS_RE = re.compile(r"[ğĞıİşŞçÇ]")
CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")
TR_WORDS_RE = re.compile(
    r"\b(aşk|ask|sevgi|sevgilim|kalp|kalbim|geceler|yalnız|senin|benim|gitme|gelme|"
    r"dünya|hayat|gözler|sözler|yalan|hasret|dert|kader|sokak|karanlık|rüyalar|"
    r"kafam|olur|olmaz|değil|neden|niye|böyle|şöyle|artık|birileri|vermedin|pardon)\b",
    re.IGNORECASE,
)


class AuthExpiredError(RuntimeError):
    """YouTube Music oturumu düştüğünde ya da yetki dosyası geçersiz olduğunda fırlatılır."""


def is_auth_http_error(exc: Exception) -> bool:
    text = str(exc)
    return isinstance(exc, YTMusicServerError) and ("HTTP 401" in text or "HTTP 403" in text)


def show_auth_expired_alert(detail: str) -> None:
    """pythonw ile sessiz çalışırken de görünen Windows uyarısı (ek kütüphane gerektirmez)."""
    if sys.platform != "win32":
        return
    message = (
        "YouTube Music oturumun düşmüş, keşif listeleri güncellenemedi.\n\n"
        f"Sebep: {detail}\n\n"
        "Yeniden bağlanmak için 'Tek_Seferlik_Giris.bat' dosyasını çalıştırman gerekiyor.\n"
        "Giriş ekranı şimdi açılsın mı?"
    )
    try:
        import ctypes

        MB_YESNO = 0x00000004
        MB_ICONWARNING = 0x00000030
        MB_SETFOREGROUND = 0x00010000
        MB_TOPMOST = 0x00040000
        IDYES = 6
        answer = ctypes.windll.user32.MessageBoxW(
            None,
            message,
            "YouTube Music Mix - Oturum süresi doldu",
            MB_YESNO | MB_ICONWARNING | MB_SETFOREGROUND | MB_TOPMOST,
        )
        if answer == IDYES and LOGIN_BAT_PATH.exists():
            os.startfile(str(LOGIN_BAT_PATH))  # type: ignore[attr-defined]
    except Exception as e:
        logger.warning(f"Oturum uyarısı gösterilemedi: {e}")


def notify_auth_expired(detail: str, force: bool) -> None:
    """Uyarıyı gösterir; arka plan çalışmalarında aynı uyarıyı en fazla 6 saatte bir tekrarlar."""
    state = load_json(STATE_PATH, {})
    now = datetime.now()
    last_alert = state.get("auth_alert_last_iso")
    if not force and last_alert:
        try:
            if now - datetime.fromisoformat(last_alert) < timedelta(hours=AUTH_ALERT_COOLDOWN_HOURS):
                logger.info("Oturum uyarısı yakın zamanda gösterildi, tekrar gösterilmiyor.")
                return
        except ValueError:
            pass
    state["auth_alert_last_iso"] = now.isoformat()
    try:
        save_json(STATE_PATH, state)
    except Exception as e:
        logger.warning(f"Uyarı zamanı state.json'a yazılamadı: {e}")
    show_auth_expired_alert(detail)


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.lower().strip()
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    text = re.sub(r"[^a-z0-9çğıöşüа-яё\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def track_signature(track: dict[str, Any]) -> str:
    title = normalize_text(track.get("title", ""))
    artists = track.get("artists") or []
    first_artist = normalize_text(artists[0].get("name", "")) if artists else ""
    return f"{first_artist}::{title}"


def get_primary_artist(track: dict[str, Any]) -> str:
    artists = track.get("artists") or []
    if artists and artists[0].get("name"):
        return normalize_text(artists[0]["name"])
    return ""


def get_full_track_text(track: dict[str, Any]) -> str:
    title = track.get("title", "")
    artists = " ".join(a.get("name", "") for a in (track.get("artists") or []))
    album = (track.get("album") or {}).get("name", "") if isinstance(track.get("album"), dict) else ""
    return f"{title} {artists} {album}"


def is_likely_turkish(track: dict[str, Any], tr_artists: set[str]) -> bool:
    artist = get_primary_artist(track)
    if artist and artist in tr_artists:
        return True
    full_text = get_full_track_text(track)
    if STRICT_TR_CHARS_RE.search(full_text):
        return True
    if TR_WORDS_RE.search(full_text):
        return True
    return False


def is_likely_foreign_for_tr_list(track: dict[str, Any], foreign_artists: set[str], tr_artists: set[str]) -> bool:
    artist = get_primary_artist(track)
    if artist and artist in tr_artists:
        return False
    if artist and artist in foreign_artists:
        return True
    full_text = get_full_track_text(track)
    if CYRILLIC_RE.search(full_text):
        return True
    return False


def load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning(f"{path.name} okunamadı, varsayılan kullanılıyor: {e}")
    return default


def save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_ytmusic_client() -> YTMusic:
    try:
        if BROWSER_PATH.exists():
            logger.info("browser.json ile YouTube Music bağlantısı kuruluyor...")
            return YTMusic(str(BROWSER_PATH))
        if OAUTH_PATH.exists():
            logger.info("oauth.json ile YouTube Music bağlantısı kuruluyor...")
            return YTMusic(str(OAUTH_PATH))
    except (YTMusicUserError, json.JSONDecodeError) as e:
        raise AuthExpiredError(f"Yetki dosyası geçersiz: {e}") from e
    raise AuthExpiredError(
        "Yetkilendirme dosyası (browser.json veya oauth.json) bulunamadı."
    )


def get_library_playlists_checked(yt: YTMusic) -> list[dict[str, Any]]:
    """Kütüphane listelerini alır; oturum düşmüşse bunu açıkça AuthExpiredError olarak bildirir."""
    try:
        playlists = yt.get_library_playlists(limit=None)
    except YTMusicServerError as e:
        if is_auth_http_error(e):
            raise AuthExpiredError(f"YouTube Music yetki hatası döndürdü ({str(e).splitlines()[0]})") from e
        raise
    if not playlists:
        # Oturum kapalıyken ytmusicapi hata vermeden boş liste döndürür.
        raise AuthExpiredError("Kütüphanede hiç çalma listesi görünmüyor (oturum kapalı görünüyor).")
    return playlists


def should_run(state: dict[str, Any], interval_days: int, force: bool) -> bool:
    if force:
        return True
    last_updated_str = state.get("last_updated_iso")
    if not last_updated_str:
        return True
    try:
        last_updated = datetime.fromisoformat(last_updated_str)
        elapsed = datetime.now() - last_updated
        if elapsed < timedelta(days=interval_days):
            remaining = timedelta(days=interval_days) - elapsed
            hours_left = round(remaining.total_seconds() / 3600, 1)
            logger.info(
                f"Son güncellemeden bu yana {interval_days} gün geçmedi "
                f"(Kalan süre: ~{hours_left} saat). İşlem atlanıyor."
            )
            return False
    except Exception as e:
        logger.warning(f"Tarih kontrolü hatası, yenileme yapılacak: {e}")
    return True


def collect_library_data(
    yt: YTMusic,
    source_names: list[str],
    target_names: list[str],
) -> tuple[dict[str, list[dict[str, Any]]], set[str], set[str], dict[str, str]]:
    """
    Kütüphanedeki kaynak listeleri ('Pl1', 'TR list') ve hedef listeleri bulur.
    """
    library_playlists = get_library_playlists_checked(yt)
    source_norm_map = {normalize_text(name): name for name in source_names if name.strip()}
    target_norm_map = {normalize_text(name): name for name in target_names if name.strip()}

    source_tracks_by_cfg_name: dict[str, list[dict[str, Any]]] = {}
    known_video_ids: set[str] = set()
    known_signatures: set[str] = set()
    target_playlist_ids: dict[str, str] = {}

    for pl in library_playlists:
        title = pl.get("title", "")
        pl_id = pl.get("playlistId")
        if not pl_id:
            continue

        title_norm = normalize_text(title)

        # Hedef listelerden biri mi?
        for t_norm, t_orig in target_norm_map.items():
            if title_norm == t_norm or title.strip().lower() == t_orig.strip().lower():
                target_playlist_ids[t_orig] = pl_id
                break

        # Kaynak listelerden biri mi?
        matched_cfg_name = None
        for s_norm, s_orig in source_norm_map.items():
            if title_norm == s_norm or title.strip().lower() == s_orig.strip().lower():
                matched_cfg_name = s_orig
                break

        if matched_cfg_name:
            try:
                pl_data = yt.get_playlist(pl_id, limit=None)
                tracks = pl_data.get("tracks") or []
                valid_tracks = [t for t in tracks if t.get("videoId")]
                source_tracks_by_cfg_name[matched_cfg_name] = valid_tracks
                logger.info(f"Kaynak liste yüklendi: '{title}' ({len(valid_tracks)} şarkı)")
                for t in valid_tracks:
                    vid = t.get("videoId")
                    if vid:
                        known_video_ids.add(vid)
                    sig = track_signature(t)
                    if sig != "::":
                        known_signatures.add(sig)
            except Exception as e:
                logger.warning(f"'{title}' listesi okunurken hata: {e}")

    return source_tracks_by_cfg_name, known_video_ids, known_signatures, target_playlist_ids


def fetch_candidate_pool(
    yt: YTMusic,
    tracks: list[dict[str, Any]],
    seed_count: int,
    label: str,
) -> list[dict[str, Any]]:
    if not tracks:
        return []
    shuffled = list(tracks)
    random.shuffle(shuffled)
    seeds: list[dict[str, Any]] = []
    seen_seed_ids: set[str] = set()
    for t in shuffled:
        vid = t.get("videoId")
        if vid and vid not in seen_seed_ids:
            seeds.append(t)
            seen_seed_ids.add(vid)
            if len(seeds) >= seed_count:
                break
    logger.info(f"[{label}] {len(seeds)} tohum şarkıdan öneri havuzu toplanıyor...")
    pool: list[dict[str, Any]] = []
    for seed in seeds:
        seed_vid = seed.get("videoId")
        if not seed_vid:
            continue
        seed_title = seed.get("title", "Bilinmeyen")
        try:
            watch_pl = yt.get_watch_playlist(videoId=seed_vid, radio=True, limit=40)
            rec_tracks = (watch_pl.get("tracks") or [])[1:]
            logger.info(f"  Tohum ({label}): '{seed_title}' -> {len(rec_tracks)} öneri alındı")
            random.shuffle(rec_tracks)
            pool.extend(rec_tracks)
        except Exception as e:
            logger.warning(f"  Tohum '{seed_title}' ({seed_vid}) hatası: {e}")
    random.shuffle(pool)
    return pool


def select_tracks_from_pool(
    pool: list[dict[str, Any]],
    quota: int,
    excluded_video_ids: set[str],
    excluded_signatures: set[str],
    max_per_artist: int,
    mode: str,
    tr_artists: set[str],
    foreign_artists: set[str],
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    artist_counts: dict[str, int] = {}

    for cand in pool:
        if len(selected) >= quota:
            break
        vid = cand.get("videoId")
        if not vid or vid in excluded_video_ids:
            continue

        sig = track_signature(cand)
        if sig == "::" or sig in excluded_signatures:
            continue

        # Dil / Kaynak filtrelemesi
        if mode == "foreign_only":
            if is_likely_turkish(cand, tr_artists):
                continue
        elif mode == "turkish_only":
            if is_likely_foreign_for_tr_list(cand, foreign_artists, tr_artists):
                continue

        artist = get_primary_artist(cand)
        if artist and artist_counts.get(artist, 0) >= max_per_artist:
            continue

        selected.append(cand)
        excluded_video_ids.add(vid)
        excluded_signatures.add(sig)
        if artist:
            artist_counts[artist] = artist_counts.get(artist, 0) + 1

    return selected


def create_or_update_playlist(
    yt: YTMusic,
    playlist_name: str,
    existing_id: str | None,
    tracks: list[dict[str, Any]],
    description: str,
) -> str:
    video_ids = [t["videoId"] for t in tracks if t.get("videoId")]
    if not existing_id:
        logger.info(f"Yeni liste oluşturuluyor: '{playlist_name}' ({len(video_ids)} şarkı)...")
        new_id = yt.create_playlist(
            title=playlist_name,
            description=description,
            privacy_status="PRIVATE",
            video_ids=video_ids,
        )
        logger.info(f"'{playlist_name}' oluşturuldu (ID: {new_id})")
        return new_id
    else:
        logger.info(f"Mevcut liste güncelleniyor: '{playlist_name}'...")
        existing_pl = yt.get_playlist(existing_id, limit=None)
        old_tracks = existing_pl.get("tracks") or []
        removable = [t for t in old_tracks if t.get("videoId") and t.get("setVideoId")]
        if removable:
            yt.remove_playlist_items(existing_id, removable)
            logger.info(f"'{playlist_name}' içinden eski {len(removable)} şarkı temizlendi.")

        yt.add_playlist_items(existing_id, video_ids, duplicates=False)
        try:
            yt.edit_playlist(existing_id, title=playlist_name, description=description)
        except Exception as e:
            logger.warning(f"'{playlist_name}' başlık/açıklaması güncellenemedi: {e}")
        logger.info(f"'{playlist_name}' başarıyla {len(video_ids)} yeni şarkıyla güncellendi!")
        return existing_id


def generate_mix(force: bool = False) -> None:
    config = load_json(CONFIG_PATH, {})
    state = load_json(STATE_PATH, {"last_updated_iso": None, "previous_video_ids": []})

    interval_days = int(config.get("interval_days", 3))
    if not should_run(state, interval_days, force):
        return

    source_names: list[str] = config.get("source_playlists") or ["Pl1", "TR list"]
    target_configs: list[dict[str, Any]] = config.get("target_playlists") or []
    target_names = [tc["name"] for tc in target_configs if tc.get("name")]

    max_per_artist = int(config.get("max_tracks_per_artist", 2))
    seeds_per_playlist = int(config.get("seeds_per_playlist", 10))
    max_history_memory = int(config.get("max_history_memory", 300))

    yt = get_ytmusic_client()

    (
        source_tracks_map,
        known_video_ids,
        known_signatures,
        target_playlist_ids,
    ) = collect_library_data(yt, source_names, target_names)

    if not source_tracks_map:
        raise RuntimeError(f"Kaynak listeler bulunamadı: {source_names}")

    # Pl1 (Yabancı), TR list (Yerli) ve AI Sağ Olsun (Geri Bildirim) şarkılarını ayrıştır
    foreign_source_tracks = list(source_tracks_map.get("Pl1", []))
    tr_source_tracks = list(source_tracks_map.get("TR list", []) or source_tracks_map.get("TR List", []))
    feedback_name = config.get("feedback_playlist", "AI Sağ Olsun")
    feedback_tracks = list(source_tracks_map.get(feedback_name, []))

    tr_artists = {get_primary_artist(t) for t in tr_source_tracks if get_primary_artist(t)}
    foreign_artists = {
        get_primary_artist(t)
        for t in foreign_source_tracks
        if get_primary_artist(t) and not STRICT_TR_CHARS_RE.search(get_full_track_text(t))
    }

    # 'AI Sağ Olsun' listesindeki beğenilen şarkıları diline göre ayır ve öncelikli tohum (2x ağırlık) olarak ekle
    if feedback_tracks:
        fb_tr_count = 0
        fb_foreign_count = 0
        for fb_track in feedback_tracks:
            artist = get_primary_artist(fb_track)
            if is_likely_turkish(fb_track, tr_artists):
                tr_source_tracks.extend([fb_track, fb_track])  # 2x öncelik
                if artist:
                    tr_artists.add(artist)
                fb_tr_count += 1
            else:
                foreign_source_tracks.extend([fb_track, fb_track])  # 2x öncelik
                if artist:
                    foreign_artists.add(artist)
                fb_foreign_count += 1
        logger.info(
            f"'{feedback_name}' listesinden {len(feedback_tracks)} şarkı incelendi "
            f"({fb_foreign_count} Yabancı, {fb_tr_count} Yerli) ve öncelikli tohum olarak eklendi."
        )

    # Pl1 içindeki olası Türkçe tohumları yabancı tohum havuzundan çıkar
    clean_foreign_seeds = [
        t for t in foreign_source_tracks if not is_likely_turkish(t, tr_artists)
    ] or foreign_source_tracks

    # Yabancı ve Yerli öneri havuzlarını topla (3 listeye de yetecek büyüklükte)
    foreign_pool = fetch_candidate_pool(yt, clean_foreign_seeds, seeds_per_playlist, "Yabancı - Pl1")
    tr_pool = fetch_candidate_pool(yt, tr_source_tracks, seeds_per_playlist, "Yerli - TR list")

    previous_ids: list[str] = state.get("previous_video_ids") or []
    excluded_video_ids = set(known_video_ids) | set(previous_ids)
    excluded_signatures = set(known_signatures)

    now = datetime.now()
    next_date = now + timedelta(days=interval_days)
    all_new_video_ids: list[str] = []
    playlists_state_summary: dict[str, Any] = {}

    for tc in target_configs:
        pl_key = tc.get("key", "")
        pl_name = tc.get("name", "")
        pl_size = int(tc.get("size", 30))
        filter_mode = tc.get("filter_mode", "mixed")

        if filter_mode == "source_only":
            # Sadece bu hedefin kendi kaynak listelerinden (ör. 'TROLLL PİYASA') tohum al, dil filtresi yok
            own_seeds: list[dict[str, Any]] = []
            for src_name in tc.get("sources") or []:
                own_seeds.extend(source_tracks_map.get(src_name, []))
            if not own_seeds:
                logger.warning(f"'{pl_name}' için kaynak liste bulunamadı ({tc.get('sources')}), atlanıyor.")
                continue
            own_pool = fetch_candidate_pool(yt, own_seeds, seeds_per_playlist, pl_name)
            chosen = select_tracks_from_pool(
                pool=own_pool,
                quota=pl_size,
                excluded_video_ids=excluded_video_ids,
                excluded_signatures=excluded_signatures,
                max_per_artist=max_per_artist,
                mode="mixed",
                tr_artists=tr_artists,
                foreign_artists=foreign_artists,
            )
            desc_prefix = f"Otomatik Keşif Listesi - {', '.join(tc.get('sources') or [])} benzeri ({len(chosen)} Yeni Şarkı)"
        elif filter_mode == "foreign_only":
            chosen = select_tracks_from_pool(
                pool=foreign_pool,
                quota=pl_size,
                excluded_video_ids=excluded_video_ids,
                excluded_signatures=excluded_signatures,
                max_per_artist=max_per_artist,
                mode="foreign_only",
                tr_artists=tr_artists,
                foreign_artists=foreign_artists,
            )
            desc_prefix = f"Otomatik Yabancı Keşif Listesi ({len(chosen)} Yeni Şarkı)"
        elif filter_mode == "turkish_only":
            chosen = select_tracks_from_pool(
                pool=tr_pool,
                quota=pl_size,
                excluded_video_ids=excluded_video_ids,
                excluded_signatures=excluded_signatures,
                max_per_artist=max_per_artist,
                mode="turkish_only",
                tr_artists=tr_artists,
                foreign_artists=foreign_artists,
            )
            desc_prefix = f"Otomatik Yerli Keşif Listesi ({len(chosen)} Yeni Şarkı)"
        else:
            half_foreign = pl_size // 2
            half_tr = pl_size - half_foreign
            chosen_foreign = select_tracks_from_pool(
                pool=foreign_pool,
                quota=half_foreign,
                excluded_video_ids=excluded_video_ids,
                excluded_signatures=excluded_signatures,
                max_per_artist=max_per_artist,
                mode="foreign_only",
                tr_artists=tr_artists,
                foreign_artists=foreign_artists,
            )
            chosen_tr = select_tracks_from_pool(
                pool=tr_pool,
                quota=half_tr,
                excluded_video_ids=excluded_video_ids,
                excluded_signatures=excluded_signatures,
                max_per_artist=max_per_artist,
                mode="turkish_only",
                tr_artists=tr_artists,
                foreign_artists=foreign_artists,
            )
            chosen = chosen_foreign + chosen_tr
            random.shuffle(chosen)
            desc_prefix = f"Otomatik Karma Keşif Listesi ({len(chosen_foreign)} Yabancı + {len(chosen_tr)} Yerli)"

        description = (
            f"{desc_prefix} | "
            f"Son güncelleme: {now.strftime('%d.%m.%Y %H:%M')} | "
            f"Sonraki: {next_date.strftime('%d.%m.%Y')}"
        )

        existing_id = target_playlist_ids.get(pl_name) or (
            state.get("playlists", {}).get(pl_key, {}).get("playlist_id")
        )
        pl_id = create_or_update_playlist(yt, pl_name, existing_id, chosen, description)

        vids = [t["videoId"] for t in chosen if t.get("videoId")]
        all_new_video_ids.extend(vids)
        playlists_state_summary[pl_key] = {
            "name": pl_name,
            "playlist_id": pl_id,
            "count": len(vids),
            "tracks": [
                {
                    "videoId": t.get("videoId"),
                    "title": t.get("title"),
                    "artist": (t.get("artists") or [{}])[0].get("name", ""),
                }
                for t in chosen
            ],
        }

    updated_history = (all_new_video_ids + previous_ids)[:max_history_memory]
    new_state = {
        "last_updated_iso": now.isoformat(),
        "last_updated_readable": now.strftime("%d.%m.%Y %H:%M"),
        "next_update_readable": next_date.strftime("%d.%m.%Y %H:%M"),
        "playlists": playlists_state_summary,
        "previous_video_ids": updated_history,
    }
    save_json(STATE_PATH, new_state)
    logger.info(f"Tüm {len(playlists_state_summary)} liste başarıyla oluşturuldu/güncellendi: {', '.join(v['name'] for v in playlists_state_summary.values())}")


def list_user_playlists() -> None:
    yt = get_ytmusic_client()
    playlists = get_library_playlists_checked(yt)
    print("\n=== HESABINIZDAKİ ÇALMA LİSTELERİ ===")
    for idx, pl in enumerate(playlists, 1):
        title = pl.get("title", "")
        count = pl.get("count", "?")
        pl_id = pl.get("playlistId", "")
        print(f"{idx}. {title} (Şarkı sayısı: {count} | ID: {pl_id})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="YouTube Music 3 Günlük Akıllı Mix Oluşturucu")
    parser.add_argument("--force", action="store_true", help="3 günlük süreyi beklemeden hemen yenile")
    parser.add_argument("--list-playlists", action="store_true", help="Hesaptaki mevcut listeleri göster")
    args = parser.parse_args()

    try:
        if args.list_playlists:
            list_user_playlists()
        else:
            generate_mix(force=args.force)
    except AuthExpiredError as exc:
        logger.error(f"OTURUM HATASI: {exc} Yeniden bağlanmak için Tek_Seferlik_Giris.bat dosyasını çalıştırın.")
        notify_auth_expired(str(exc), force=args.force)
        sys.exit(2)
    except Exception as exc:
        logger.exception(f"Hata oluştu: {exc}")
        sys.exit(1)
