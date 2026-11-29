"""
Proxy & IP Guard untuk SkyVote dan Skytrax.
Memastikan seluruh request keluar melalui proxy Indonesia (country == 'ID')
dan mencegah kebocoran IP asli VPS (mis. IP Kanada).
"""

import json
import os
import sys
from typing import Any, Dict, Optional
import requests


def load_local_env() -> None:
    """Muat .env dari root botskytrax atau sky7asli-bot jika variabel belum ada di os.environ."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, ".env"),
        os.path.join(base_dir, "sky7asli-bot", ".env"),
    ]
    for env_path in candidates:
        if not os.path.exists(env_path):
            continue
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = val
        except OSError:
            pass


load_local_env()


def get_proxy_url() -> str:
    """Ambil URL proxy dari environment (SKY_PROXY)."""
    return (os.environ.get("SKY_PROXY") or "").strip()


def is_id_required() -> bool:
    """Secara default wajib IP Indonesia (REQUIRE_ID_PROXY=1)."""
    val = (os.environ.get("REQUIRE_ID_PROXY") or "1").strip().lower()
    return val not in ("0", "false", "no", "off")


def apply_proxy_to_session(session: requests.Session, proxy_url: Optional[str] = None) -> requests.Session:
    """Pasang proxy ke requests.Session dan matikan trust_env agar tidak bocor."""
    proxy = (proxy_url if proxy_url is not None else get_proxy_url()).strip()
    session.trust_env = False
    if proxy:
        session.proxies.update({
            "http": proxy,
            "https": proxy,
        })
    else:
        session.proxies.clear()
    return session


def check_outbound_ip(proxy_url: Optional[str] = None, timeout: int = 12) -> Dict[str, Any]:
    """Cek IP publik keluar melalui session (dengan proxy jika dikonfigurasi)."""
    proxy = (proxy_url if proxy_url is not None else get_proxy_url()).strip()
    sess = requests.Session()
    apply_proxy_to_session(sess, proxy)
    try:
        res = sess.get("https://ipinfo.io/json", timeout=timeout)
        res.raise_for_status()
        data = res.json()
        return {
            "ip": data.get("ip", ""),
            "country": data.get("country", ""),
            "region": data.get("region", ""),
            "city": data.get("city", ""),
            "org": data.get("org", ""),
            "proxy_configured": bool(proxy),
        }
    finally:
        sess.close()


def verify_indonesian_ip(allow_non_id: bool = False, proxy_url: Optional[str] = None) -> Dict[str, Any]:
    """
    Verifikasi IP keluar sebelum menjalankan SkyVote/Skytrax.
    Melempar RuntimeError jika proxy belum diisi atau negara bukan ID (saat wajib ID).
    """
    require_id = is_id_required() and not allow_non_id
    proxy = (proxy_url if proxy_url is not None else get_proxy_url()).strip()

    if require_id and not proxy:
        raise RuntimeError(
            "IP GUARD DIBLOKIR: SKY_PROXY belum diisi. "
            "Jalankan dengan proxy Indonesia di .env atau gunakan --allow-non-id untuk tes lokal."
        )

    info = check_outbound_ip(proxy_url=proxy)
    country = (info.get("country") or "").upper()
    if require_id and country != "ID":
        raise RuntimeError(
            f"IP GUARD DIBLOKIR: IP keluar terdeteksi {info.get('ip')} ({country} - {info.get('city')}), "
            "bukan Indonesia (ID). Proses dibatalkan agar tidak bocor!"
        )
    return info


if __name__ == "__main__":
    allow = "--allow-non-id" in sys.argv
    try:
        info = check_outbound_ip()
        require_id = is_id_required() and not allow
        ok = (info.get("country", "").upper() == "ID") if require_id else True
        print(json.dumps({"ok": ok, "require_id": require_id, **info}, ensure_ascii=False))
        sys.exit(0 if ok else 2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
