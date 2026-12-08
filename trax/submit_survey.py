"""
Skytrax Airport Survey Automation System
Mendukung mode interaktif:
  1. Mode 10x Vote  : 1 email urut dari email.json -> 10 variasi angka acak (1-100)
  2. Mode 100x Vote : 10 email urut dari email.json -> 100 variasi vote diacak urutannya
Dilengkapi pelacakan progress baris pada email.json (progress.json),
pengacakan payload form (survey_options.json), validasi konfirmasi (gas/batal),
logging terstruktur, dan penanganan error per item.
"""

from datetime import datetime
import argparse
import concurrent.futures
import json
import logging
import math
import os
import random
import re
import signal
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import requests
from requests.adapters import HTTPAdapter

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from proxy_guard import apply_proxy_to_session, verify_indonesian_ip

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

try:
    import colorama
    from colorama import Fore, Style
    colorama.init(autoreset=True)
except Exception:
    os.system("")

    class _FallbackFore:
        CYAN = "\x1b[36m"
        LIGHTCYAN_EX = "\x1b[96m"
        MAGENTA = "\x1b[35m"
        LIGHTMAGENTA_EX = "\x1b[95m"
        GREEN = "\x1b[32m"
        LIGHTGREEN_EX = "\x1b[92m"
        YELLOW = "\x1b[33m"
        LIGHTYELLOW_EX = "\x1b[93m"
        RED = "\x1b[31m"
        LIGHTRED_EX = "\x1b[91m"
        WHITE = "\x1b[37m"
        LIGHTBLACK_EX = "\x1b[90m"
        RESET = "\x1b[39m"

    class _FallbackStyle:
        BRIGHT = "\x1b[1m"
        DIM = "\x1b[2m"
        RESET_ALL = "\x1b[0m"

    Fore = _FallbackFore()  # type: ignore
    Style = _FallbackStyle()  # type: ignore

try:
    import winsound
except Exception:  # pragma: no cover
    winsound = None  # type: ignore

# Warna ANSI untuk tampilan terminal ala hacker (basic)
GREEN = "\033[92m"
CYAN = "\033[96m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BLUE = "\033[94m"
WHITE = "\033[97m"
DIM = "\033[90m"
BOLD = "\033[1m"
RESET = "\033[0m"

# v2 Neon Breach palette
C_CYAN = Fore.LIGHTCYAN_EX + Style.BRIGHT
C_MAG = Fore.LIGHTMAGENTA_EX + Style.BRIGHT
C_GREEN = Fore.LIGHTGREEN_EX + Style.BRIGHT
C_YEL = Fore.LIGHTYELLOW_EX + Style.BRIGHT
C_RED = Fore.LIGHTRED_EX + Style.BRIGHT
C_DIM = Fore.LIGHTBLACK_EX
C_WHITE = Fore.WHITE + Style.BRIGHT
C_RST = Style.RESET_ALL

# v3 SIGINT Command palette
C_TEXT = Fore.WHITE
C_GRAY = Fore.LIGHTBLACK_EX
C_AMBER = Style.BRIGHT + Fore.YELLOW
C_RESET = Style.RESET_ALL

UI_WIDTH = 80
INNER_WIDTH = UI_WIDTH - 2
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
BRAILLE_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
GLITCH_CHARS = "!@#$%^&*░▒▓█<>/\\[]{}01ABCDEF"


def beep(freq: int = 880, duration_ms: int = 45) -> None:
    """Play an optional Windows console beep safely."""
    if winsound is None:
        return
    try:
        winsound.Beep(freq, duration_ms)
    except Exception:
        pass


def clear_screen() -> None:
    """Clear terminal viewport safely when running in a TTY."""
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def now_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


def strip_ansi(text: str) -> str:
    """Menghapus kode warna ANSI untuk menghitung panjang teks yang terlihat."""
    return _ANSI_RE.sub("", text)


def pad_right(text: str, width: int) -> str:
    """Menambahkan spasi di kanan berdasarkan panjang teks terlihat."""
    vis_len = len(strip_ansi(text))
    if vis_len >= width:
        return text
    return text + (" " * (width - vis_len))


def center_text(text: str, width: int) -> str:
    """Memusatkan teks berdasarkan panjang teks terlihat."""
    vis_len = len(strip_ansi(text))
    if vis_len >= width:
        return text
    left_pad = (width - vis_len) // 2
    right_pad = width - vis_len - left_pad
    return (" " * left_pad) + text + (" " * right_pad)


def box_top(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╔{'═' * (width - 2)}╗{RESET}"


def box_sep(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╠{'═' * (width - 2)}╣{RESET}"


def box_thin_sep(width: int = UI_WIDTH, color: str = DIM) -> str:
    return f"{color}╟{'─' * (width - 2)}╢{RESET}"


def box_bottom(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╚{'═' * (width - 2)}╝{RESET}"


def box_line(text: str = "", width: int = UI_WIDTH, color: str = GREEN, align: str = "left") -> str:
    """Membungkus satu baris teks di dalam border ║ ... ║ selebar UI_WIDTH."""
    inner_width = width - 4
    vis_len = len(strip_ansi(text))
    if vis_len > inner_width:
        # Potong aman jika teks polos melebihi batas inner_width
        plain = strip_ansi(text)
        content = plain[: inner_width - 3] + "..."
    else:
        content = center_text(text, inner_width) if align == "center" else pad_right(text, inner_width)
    return f"{color}║{RESET} {content} {color}║{RESET}"


def render_progress_bar(current: int, total: int, bar_width: int = 32, fill_color: str = GREEN) -> str:
    """Membuat progress bar Unicode [████░░░░] beserta persentase."""
    pct = (current / total * 100.0) if total > 0 else 0.0
    filled = int(round(bar_width * current / total)) if total > 0 else 0
    filled = max(0, min(bar_width, filled))
    bar = f"{fill_color}{'█' * filled}{DIM}{'░' * (bar_width - filled)}{RESET}"
    return f"[{bar}] {BOLD}{pct:5.1f}%{RESET}"


def pad_line(text: str, width: int = INNER_WIDTH, align: str = "left") -> str:
    """Pad or clip a styled string to exact visible column width."""
    vlen = len(strip_ansi(text))
    if vlen > width:
        return strip_ansi(text)[:width]
    pad = width - vlen
    if align == "center":
        left = pad // 2
        return (" " * left) + text + (" " * (pad - left))
    if align == "right":
        return (" " * pad) + text
    return text + (" " * pad)


def v2_box_top(border_color: str = C_CYAN, tag: str = "") -> str:
    if tag:
        label = f"═[{tag}]"
        rem = max(0, INNER_WIDTH - len(label))
        return f"{border_color}╔{label}{'═' * rem}╗{C_RST}"
    return f"{border_color}╔{'═' * INNER_WIDTH}╗{C_RST}"


def v2_box_sep(border_color: str = C_CYAN, tag: str = "") -> str:
    if tag:
        label = f"═[{tag}]"
        rem = max(0, INNER_WIDTH - len(label))
        return f"{border_color}╠{label}{'═' * rem}╣{C_RST}"
    return f"{border_color}╠{'═' * INNER_WIDTH}╣{C_RST}"


def v2_box_bottom(border_color: str = C_CYAN) -> str:
    return f"{border_color}╚{'═' * INNER_WIDTH}╝{C_RST}"


def v2_box_row(content: str, border_color: str = C_CYAN, align: str = "left", pad_x: int = 1) -> str:
    inner_w = INNER_WIDTH - (pad_x * 2)
    padded = pad_line(content, inner_w, align=align)
    spaces = " " * pad_x
    return f"{border_color}║{C_RST}{spaces}{padded}{spaces}{border_color}║{C_RST}"


def hud_tag_row(left_tag: str, right_tag: str, color: str = C_CYAN) -> str:
    left = f"┌─[{left_tag}]─┐"
    right = f"┌─[{right_tag}]─┐"
    gap = max(1, UI_WIDTH - len(left) - len(right))
    return f"{color}{left}{'─' * gap}{right}{C_RST}"


def v2_progress_bar(ratio: float, width: int = 32, fill_color: str = C_GREEN) -> str:
    clamped = max(0.0, min(1.0, ratio))
    filled = int(round(clamped * width))
    return f"{fill_color}{'█' * filled}{C_DIM}{'░' * (width - filled)}{C_RST}"


def v3_box_top(border_color: str = C_GRAY) -> str:
    return f"{border_color}╔{'═' * INNER_WIDTH}╗{C_RESET}"


def v3_box_sep(border_color: str = C_GRAY) -> str:
    return f"{border_color}╠{'═' * INNER_WIDTH}╣{C_RESET}"


def v3_box_bottom(border_color: str = C_GRAY) -> str:
    return f"{border_color}╚{'═' * INNER_WIDTH}╝{C_RESET}"


def v3_box_row(content: str = "", border_color: str = C_GRAY, align: str = "left") -> str:
    inner = pad_line(content, UI_WIDTH - 4, align=align)
    return f"{border_color}║{C_RESET} {inner} {border_color}║{C_RESET}"

from email_generator import (
    load_emails_from_file,
    randomize_from_base_email,
    validate_email_format,
    filter_and_deduplicate_emails,
)

# ==========================================================
# KONFIGURASI UTAMA
# ==========================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_SOURCE_FILE = os.path.join(BASE_DIR, "email.json")
PROGRESS_FILE = os.path.join(BASE_DIR, "progress.json")
SURVEY_OPTIONS_FILE = os.path.join(BASE_DIR, "survey_options.json")
DEFAULT_LOG_FILE = os.path.join(BASE_DIR, "survey_run.log")
VARIANTS_PER_EMAIL = 10        # Jumlah variasi angka acak per email dasar (10x)
RANDOM_NUM_MIN = 1
RANDOM_NUM_MAX = 100
MAX_WORKERS = 10               # Jumlah koneksi paralel (10 jalur)
DELAY_BETWEEN_REQUESTS = 0.0   # Jeda antar request dalam detik (opsional, misal 0.5)
MAX_CUSTOM_VOTES = 10000
MIN_DURATION_HOURS = 1.0
MAX_DURATION_HOURS = 5.0
DEFAULT_MAX_CONSECUTIVE_FAIL = 20
SHUFFLE_CHUNK_BASE_EMAILS = 10  # Acak per blok 10 base email (100 vote) agar checkpoint presisi

DEFAULT_BASE_URL = "https://www.worldairportsurvey.com"
DEFAULT_CSRF_PATH = "/Surveys/Airport/admin.php?method=csrfToken"
DEFAULT_SUBMIT_PATH = "/Surveys/Airport/admin.php"

SERVER_VALIDATION_FIELDS = (
    "f5,f31,f32,f6,f15,f16,f18,f20,f21,f22,f23,f24,f25,f27,"
    "f34,f35,f36,f37,f38,f39,f40,f41,f42,f43,f45,f47,f48,f49,"
    "f50,f51,f52,f53,f33,f28,f2"
)

# Konfigurasi Logging
logger = logging.getLogger("SkytraxSurvey")

_THREAD_LOCAL = threading.local()
_SESSIONS_LOCK = threading.Lock()
_ACTIVE_SESSIONS: List[requests.Session] = []


def get_thread_http_session(pool_maxsize: int = 32) -> requests.Session:
    """Mengembalikan Session thread-local dengan HTTPS connection pooling (Keep-Alive)."""
    session = getattr(_THREAD_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        apply_proxy_to_session(session)
        adapter = HTTPAdapter(pool_connections=pool_maxsize, pool_maxsize=pool_maxsize)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _THREAD_LOCAL.session = session
        with _SESSIONS_LOCK:
            _ACTIVE_SESSIONS.append(session)
    return session


def close_all_http_sessions() -> None:
    """Menutup seluruh session thread-local setelah batch selesai."""
    with _SESSIONS_LOCK:
        for sess in _ACTIVE_SESSIONS:
            try:
                sess.close()
            except Exception:
                pass
        _ACTIVE_SESSIONS.clear()
    if hasattr(_THREAD_LOCAL, "session"):
        delattr(_THREAD_LOCAL, "session")


def setup_logger(log_to_file: bool = True, log_filename: str = DEFAULT_LOG_FILE, verbose: bool = True):
    """Mengatur konfigurasi logger untuk konsol dan file."""
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    if verbose:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    if log_to_file:
        file_handler = logging.FileHandler(log_filename, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)


# ==========================================================
# MANAJEMEN PROGRESS (progress.json + Remote Sync API)
# ==========================================================
SYNC_CONFIG_FILE = os.path.join(BASE_DIR, ".sync.json")


def _load_sync_config() -> Optional[Dict[str, str]]:
    url = os.environ.get("TRAX_SYNC_URL", "").strip()
    token = os.environ.get("TRAX_SYNC_TOKEN", "").strip()
    if url:
        return {"url": url, "token": token}
    if os.path.exists(SYNC_CONFIG_FILE):
        try:
            with open(SYNC_CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict) and cfg.get("url"):
                return {"url": str(cfg["url"]).strip(), "token": str(cfg.get("token", "")).strip()}
        except Exception:
            pass
    return None


def _sync_remote_get(cfg: Dict[str, str]) -> Optional[Dict[str, Any]]:
    try:
        headers = {"Accept": "application/json"}
        if cfg.get("token"):
            headers["X-Sync-Token"] = cfg["token"]
        resp = requests.get(cfg["url"], headers=headers, timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and "next_index" in data:
                return data
    except Exception:
        pass
    return None


def _sync_remote_post(cfg: Dict[str, str], state: Dict[str, Any]) -> None:
    try:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if cfg.get("token"):
            headers["X-Sync-Token"] = cfg["token"]
        requests.post(cfg["url"], json=state, headers=headers, timeout=5)
    except Exception:
        pass


def load_progress(filepath: str = PROGRESS_FILE) -> Dict[str, Any]:
    """Membaca status progress terakhir dari Remote Sync API (jika ada) atau progress.json."""
    default_state = {
        "next_index": 0,
        "last_email": None,
        "last_line_number": None,
        "total_emails_used": 0,
        "total_votes_sent": 0,
        "updated_at": None
    }
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                default_state.update(data)
        except Exception:
            pass

    cfg = _load_sync_config()
    if cfg:
        remote = _sync_remote_get(cfg)
        if remote:
            for k in ("next_index", "last_email", "last_line_number", "total_emails_used", "total_votes_sent", "updated_at"):
                if k in remote:
                    default_state[k] = remote[k]
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(default_state, f, indent=2)
            except Exception:
                pass
    return default_state


def save_progress(state: Dict[str, Any], filepath: str = PROGRESS_FILE):
    """Menyimpan status progress terbaru secara atomik ke progress.json dan Remote Sync API (jika ada)."""
    state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tmp_path = f"{filepath}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp_path, filepath)
    cfg = _load_sync_config()
    if cfg:
        _sync_remote_post(cfg, state)


# ==========================================================
# MANAJEMEN PAYLOAD & REQUEST
# ==========================================================
_CACHED_SURVEY_OPTIONS: Optional[Dict[str, List[str]]] = None


def load_survey_options(filepath: str = SURVEY_OPTIONS_FILE) -> Dict[str, List[str]]:
    """Membaca opsi pilihan acak (f31, f32, f6) dari survey_options.json dengan in-memory cache."""
    global _CACHED_SURVEY_OPTIONS
    if _CACHED_SURVEY_OPTIONS is not None:
        return _CACHED_SURVEY_OPTIONS

    default_options = {
        "f31": ["Great hospitality, clean terminals, and smooth immigration process"],
        "f32": ["Depart", "Arrival", "Transfer", "Visiting"],
        "f6": ["1_2_month", "3_6_month", "12_month"]
    }
    if not os.path.exists(filepath):
        _CACHED_SURVEY_OPTIONS = default_options
        return _CACHED_SURVEY_OPTIONS

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        _CACHED_SURVEY_OPTIONS = {
            "f31": data.get("f31") or default_options["f31"],
            "f32": data.get("f32") or default_options["f32"],
            "f6": data.get("f6") or default_options["f6"],
        }
        return _CACHED_SURVEY_OPTIONS
    except Exception:
        _CACHED_SURVEY_OPTIONS = default_options
        return _CACHED_SURVEY_OPTIONS


def get_randomized_survey_answers(filepath: str = SURVEY_OPTIONS_FILE) -> Dict[str, str]:
    """Mengambil 1 kombinasi acak untuk field f31, f32, dan f6."""
    options = load_survey_options(filepath)
    return {
        "f31": random.choice(options["f31"]),
        "f32": random.choice(options["f32"]),
        "f6": random.choice(options["f6"]),
    }


def get_default_headers(base_url: str = DEFAULT_BASE_URL) -> Dict[str, str]:
    """Membentuk header HTTP standar untuk request survei."""
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Origin": base_url,
        "Referer": f"{base_url}/Surveys/Airport/form.html",
        "X-Requested-With": "XMLHttpRequest",
    }


def fetch_csrf_token(
    session: requests.Session,
    csrf_url: str,
    headers: Dict[str, str],
    timeout: Any = (5, 10)
) -> Tuple[str, str]:
    """Mengambil CSRF token dan cookie session (PHPSESSID) dari server."""
    res_csrf = session.get(csrf_url, headers=headers, timeout=timeout)
    if res_csrf.status_code != 200:
        raise RuntimeError(f"Gagal mengambil token. HTTP Status: {res_csrf.status_code}")

    try:
        csrf_data = res_csrf.json()
        csrf_token = csrf_data.get("csrf_token")
        if not csrf_token:
            raise ValueError("Kunci 'csrf_token' tidak ditemukan pada respons JSON.")
    except Exception as e:
        raise RuntimeError(f"Gagal membaca JSON token: {e}. Raw: {res_csrf.text[:100]}")

    phpsessid = session.cookies.get("PHPSESSID", "")
    return csrf_token, phpsessid


def build_form_payload(
    csrf_token: str,
    email: str,
    custom_fields: Optional[Dict[str, str]] = None,
    randomize_options: bool = True
) -> Dict[str, str]:
    """Menyusun payload form data survei dengan email dinamis dan variasi acak."""
    randomized = get_randomized_survey_answers() if randomize_options else {
        "f31": "Great hospitality, clean terminals, and smooth immigration process",
        "f32": "Depart",
        "f6": "1_2_month",
    }

    payload = {
        "method": "validateForm",
        "serverValidationFields": SERVER_VALIDATION_FIELDS,
        "csrf_token": csrf_token,
        "f5": "Soekarno-Hatta International Airport",
        "f31": randomized["f31"],
        "f32": randomized["f32"],
        "f6": randomized["f6"],
        "f15": "5",
        "f16": "5",
        "f18": "5",
        "f20": "5",
        "f21": "5",
        "f22": "5",
        "f23": "5",
        "f24": "5",
        "f25": "5",
        "f27": "5",
        "f34": "5",
        "f35": "5",
        "f36": "5",
        "f37": "5",
        "f38": "5",
        "f39": "5",
        "f40": "5",
        "f41": "5",
        "f42": "5",
        "f43": "5",
        "f44": "5",
        "f45": "5",
        "f46": "5",
        "f47": "5",
        "f48": "5",
        "f49": "5",
        "f50": "5",
        "f51": "5",
        "f52": "5",
        "f53": "5",
        "f54": "5",
        "f33": "Indonesia",
        "f28": "I confirm that I agree to the Terms and Conditions",
        "f2": email
    }

    if custom_fields:
        payload.update(custom_fields)

    return payload


def submit_single_survey_request(
    email: str,
    base_url: str = DEFAULT_BASE_URL,
    session: Optional[requests.Session] = None,
    headers: Optional[Dict[str, str]] = None,
    custom_fields: Optional[Dict[str, str]] = None,
    timeout: Any = (5, 10)
) -> Dict[str, Any]:
    """Eksekusi 1 pengiriman survei (ambil CSRF token -> kirim payload -> validasi JSON)."""
    if not validate_email_format(email):
        return {
            "success": False,
            "status": "INVALID_FORMAT",
            "email": email,
            "error": "Format email tidak valid."
        }

    sess = session if session is not None else apply_proxy_to_session(requests.Session())
    req_headers = headers if headers is not None else get_default_headers(base_url)

    csrf_url = f"{base_url.rstrip('/')}{DEFAULT_CSRF_PATH}"
    submit_url = f"{base_url.rstrip('/')}{DEFAULT_SUBMIT_PATH}"

    try:
        csrf_token, phpsessid = fetch_csrf_token(sess, csrf_url, req_headers, timeout=timeout)
        form_data = build_form_payload(csrf_token, email, custom_fields)

        res_submit = sess.post(submit_url, headers=req_headers, data=form_data, timeout=timeout)

        if res_submit.status_code != 200:
            return {
                "success": False,
                "status": "HTTP_ERROR",
                "email": email,
                "status_code": res_submit.status_code,
                "error": f"Server merespons HTTP {res_submit.status_code}"
            }

        try:
            result_json = res_submit.json()
        except Exception:
            return {
                "success": False,
                "status": "INVALID_JSON_RESPONSE",
                "email": email,
                "error": f"Respons bukan JSON valid: {res_submit.text[:100]}"
            }

        if result_json.get("validated") is True:
            field_values = result_json.get("fieldValues", {})
            return {
                "success": True,
                "status": "SUCCESS",
                "email": email,
                "auto_id": field_values.get("AutoID", "-"),
                "date": field_values.get("Date", "-"),
                "time": field_values.get("Time", "-"),
                "f31": form_data.get("f31", "-"),
                "f32": form_data.get("f32", "-"),
                "f6": form_data.get("f6", "-"),
                "csrf_token": csrf_token,
                "phpsessid": phpsessid,
                "raw_response": result_json
            }
        else:
            return {
                "success": False,
                "status": "VALIDATION_FAILED",
                "email": email,
                "error": "Validasi form ditolak oleh server.",
                "raw_response": result_json
            }

    except Exception as exc:
        return {
            "success": False,
            "status": "EXCEPTION",
            "email": email,
            "error": str(exc)
        }


def build_paced_schedule(
    total_items: int,
    duration_seconds: float,
    jitter_ratio: float = 0.25,
) -> List[float]:
    """Membuat jadwal offset detik untuk tiap submit sepanjang duration_seconds dengan jitter acak."""
    if total_items <= 1 or duration_seconds <= 0:
        return [0.0] * max(0, total_items)

    step = duration_seconds / float(total_items)
    max_offset = max(0.0, duration_seconds - min(step, 2.0))
    offsets: List[float] = [0.0]
    for i in range(1, total_items):
        nominal = i * step
        jitter = random.uniform(-step * jitter_ratio, step * jitter_ratio)
        offsets.append(max(0.0, min(max_offset, nominal + jitter)))
    offsets.sort()
    return offsets


def format_duration_hours(hours: float) -> str:
    """Format durasi jam menjadi string ringkas (mis. '4 jam' atau '1.5 jam')."""
    if float(hours).is_integer():
        return f"{int(hours)} jam"
    return f"{hours:g} jam"


def batch_process_surveys(
    emails: List[str],
    base_url: str = DEFAULT_BASE_URL,
    delay_between_requests: float = DELAY_BETWEEN_REQUESTS,
    fresh_session_per_item: bool = True,
    log_to_file: bool = True,
    log_filename: str = DEFAULT_LOG_FILE,
    verbose_log: bool = False,
    max_workers: int = MAX_WORKERS,
    mode_label: str = "SURVEY_BATCH",
    tg_mode: bool = False,
    duration_seconds: float = 0.0,
    stop_event: Optional[threading.Event] = None,
    email_base_map: Optional[Dict[str, int]] = None,
    on_checkpoint: Optional[Callable[[int, int, int], None]] = None,
    max_consecutive_fail: int = DEFAULT_MAX_CONSECUTIVE_FAIL,
) -> Dict[str, Any]:
    """Memproses daftar email secara batch (burst paralel atau paced sesuai durasi)."""
    setup_logger(log_to_file=log_to_file, log_filename=log_filename, verbose=verbose_log)

    if stop_event is None:
        stop_event = threading.Event()

    start_time = time.time()
    total_input = len(emails)

    logger.info("==================================================")
    logger.info("          STARTING BATCH SURVEY PROCESS           ")
    logger.info("==================================================")
    logger.info(f"Target Base URL         : {base_url}")
    logger.info(f"Total target vote       : {total_input}")
    logger.info(f"Max Workers (Paralel)   : {max_workers}")
    if duration_seconds > 0:
        logger.info(f"Target Durasi           : {duration_seconds:.0f} detik ({duration_seconds / 3600:.2f} jam)")
    if max_consecutive_fail > 0:
        logger.info(f"Circuit Breaker Limit   : {max_consecutive_fail}x gagal berturut-turut")

    valid_unique, duplicates, invalid_format = filter_and_deduplicate_emails(emails)

    for inv in invalid_format:
        logger.warning(f"Format email diabaikan (invalid): {inv}")
    for dup in duplicates:
        logger.warning(f"Email duplikat diabaikan: {dup}")

    results: List[Dict[str, Any]] = []
    success_count: int = 0
    failed_count: int = 0
    consecutive_failures: int = 0
    circuit_breaker_triggered: bool = False
    circuit_breaker_reason: str = ""
    failed_items: List[Dict[str, str]] = []
    shared_session = apply_proxy_to_session(requests.Session()) if not fresh_session_per_item else None
    batch_headers = get_default_headers(base_url)
    pool_size = max(32, max_workers + 4)
    print_lock = threading.Lock()
    checkpoint_lock = threading.Lock()
    completed_counter: int = 0
    max_touched_base_idx: int = -1
    last_cp_completed: int = 0
    last_cp_time: float = start_time

    if tg_mode:
        dur_tag = f", durasi {format_duration_hours(duration_seconds / 3600.0)}" if duration_seconds > 0 else ""
        print(f"Mulai {mode_label} ({len(valid_unique)} votes{dur_tag}, {max_workers} threads)")
        sys.stderr.write(f"__TG_PROG__:0/{len(valid_unique)}|0|0\n")
        sys.stderr.flush()
    else:
        print()
        print(v3_box_top(C_GRAY))
        print(
            v3_box_row(
                f"{C_RED}[LIVE STREAM]{C_RESET} {C_WHITE}{mode_label.upper()}{C_RESET}  {C_GRAY}//  {len(valid_unique)} VOTES ({max_workers} THREADS){C_RESET}",
                C_GRAY,
                align="center",
            )
        )
        print(v3_box_bottom(C_GRAY))

    def worker_submit(idx_original: int, email: str) -> Optional[Dict[str, Any]]:
        nonlocal success_count, failed_count, completed_counter, max_touched_base_idx
        nonlocal last_cp_completed, last_cp_time, consecutive_failures
        nonlocal circuit_breaker_triggered, circuit_breaker_reason

        if stop_event is not None and stop_event.is_set():
            return None

        if fresh_session_per_item:
            current_session = get_thread_http_session(pool_maxsize=pool_size)
            current_session.cookies.clear()
        else:
            current_session = shared_session
        result = submit_single_survey_request(
            email=email,
            base_url=base_url,
            session=current_session,
            headers=batch_headers
        )
        result["index"] = idx_original

        checkpoint_payload: Optional[Tuple[int, int, int]] = None
        with print_lock:
            completed_counter += 1
            current_num = completed_counter
            results.append(result)
            total_valid = len(valid_unique)
            ts = now_hms()
            email_col = email if len(email) <= 24 else email[:21] + "..."
            if email_base_map is not None:
                base_idx = email_base_map.get(email.lower(), -1)
                if base_idx > max_touched_base_idx:
                    max_touched_base_idx = base_idx

            cp_step = 5 if total_valid <= 10 else (10 if total_valid <= 100 else (50 if total_valid <= 1000 else 100))

            if result.get("success"):
                success_count += 1
                consecutive_failures = 0
                auto_id = str(result.get("auto_id", "-"))
                csrf_tok = str(result.get("csrf_token", "-"))
                f31_val = result.get("f31", "-")
                f32_val = result.get("f32", "-")
                f6_val = result.get("f6", "-")

                logger.info(
                    f"  -> [BERHASIL] | AutoID: {auto_id} | CSRF: {csrf_tok} | "
                    f"f32: {f32_val} | f6: {f6_val} | f31: \"{f31_val}\""
                )
                if tg_mode:
                    sys.stderr.write(f"__TG_PROG__:{current_num}/{total_valid}|{success_count}|{failed_count}\n")
                    sys.stderr.flush()
                    if current_num == 1 or current_num % cp_step == 0 or current_num == total_valid:
                        short_id = auto_id[-4:] if auto_id and auto_id != "-" else "-"
                        short_csrf = csrf_tok[:6] if csrf_tok and csrf_tok != "-" else "-"
                        print(f"[{current_num}/{total_valid}] OK\n{email}\nid: {short_id}\ncsrf: {short_csrf}\n------------------------------------")
                else:
                    print(
                        f"  {C_GRAY}[{C_WHITE}{current_num:03d}/{total_valid:03d}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_TEXT}{ts}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_WHITE}{email_col:<24}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_AMBER}ID:{auto_id:<6}{C_GRAY}]{C_RESET} "
                        f"{C_AMBER}[CONFIRMED]{C_RESET}"
                    )
            else:
                failed_count += 1
                consecutive_failures += 1
                err_msg = result.get("error", "Unknown error")
                status_code = str(result.get("status", "ERR"))
                failed_items.append({"email": email, "error": err_msg})
                logger.error(f"  -> [GAGAL] [{status_code}] | {err_msg}")
                if tg_mode:
                    sys.stderr.write(f"__TG_PROG__:{current_num}/{total_valid}|{success_count}|{failed_count}\n")
                    sys.stderr.flush()
                    if current_num == 1 or current_num % cp_step == 0 or current_num == total_valid:
                        fail_id = str(result.get("auto_id", "-"))
                        fail_csrf = str(result.get("csrf_token", "-"))
                        short_id = fail_id[-4:] if fail_id and fail_id != "-" else "-"
                        short_csrf = fail_csrf[:6] if fail_csrf and fail_csrf != "-" else "-"
                        print(f"[{current_num}/{total_valid}] GAGAL ({status_code})\n{email}\nid: {short_id}\ncsrf: {short_csrf}\nerror: {err_msg[:50]}\n------------------------------------")
                else:
                    print(
                        f"  {C_GRAY}[{C_WHITE}{current_num:03d}/{total_valid:03d}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_TEXT}{ts}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_WHITE}{email_col:<24}{C_GRAY}]{C_RESET} "
                        f"{C_GRAY}[{C_RED}ERR:{status_code:<5}{C_GRAY}]{C_RESET} "
                        f"{C_RED}[FAILED]{C_RESET}"
                    )

                if (
                    max_consecutive_fail > 0
                    and consecutive_failures >= max_consecutive_fail
                    and not circuit_breaker_triggered
                ):
                    circuit_breaker_triggered = True
                    clean_err = str(err_msg).replace("\n", " ").strip()[:80]
                    circuit_breaker_reason = f"{consecutive_failures}x gagal berturut-turut ([{status_code}] {clean_err})"
                    stop_event.set()
                    logger.error(f"[CIRCUIT BREAKER] {circuit_breaker_reason}. Menghentikan batch otomatis!")
                    if tg_mode:
                        sys.stderr.write(f"__TG_ALERT__:CIRCUIT_BREAKER|{circuit_breaker_reason}\n")
                        sys.stderr.flush()
                    else:
                        print(f"\n {BOLD}{RED}[CIRCUIT BREAKER] {circuit_breaker_reason} — Batch dihentikan otomatis!{RESET}\n")

            now_ts = time.time()
            if on_checkpoint is not None and (
                (current_num - last_cp_completed >= 25) or (now_ts - last_cp_time >= 60.0)
            ):
                last_cp_completed = current_num
                last_cp_time = now_ts
                checkpoint_payload = (current_num, success_count, max_touched_base_idx)

        if checkpoint_payload is not None and on_checkpoint is not None:
            with checkpoint_lock:
                try:
                    on_checkpoint(*checkpoint_payload)
                except Exception as cp_err:
                    logger.warning(f"Checkpoint progress gagal: {cp_err}")

        return result

    # Eksekusi terjadwal (paced) jika duration_seconds > 0, atau burst paralel seperti sebelumnya
    try:
        if duration_seconds > 0 and len(valid_unique) > 1:
            schedule = build_paced_schedule(len(valid_unique), duration_seconds)
            futures: List[concurrent.futures.Future] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
                for idx, (email, target_offset) in enumerate(zip(valid_unique, schedule), start=1):
                    if stop_event is not None and stop_event.is_set():
                        break
                    wait_sec = (start_time + target_offset) - time.time()
                    if wait_sec > 0:
                        if stop_event is not None:
                            if stop_event.wait(timeout=wait_sec):
                                break
                        else:
                            time.sleep(wait_sec)
                    if stop_event is not None and stop_event.is_set():
                        break
                    futures.append(executor.submit(worker_submit, idx, email))
                    if len(futures) >= max(8, max_workers * 4):
                        futures = [f for f in futures if not f.done()]
                if futures:
                    concurrent.futures.wait(futures)
        elif max_workers > 1 and len(valid_unique) > 1:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [
                    executor.submit(worker_submit, idx, email)
                    for idx, email in enumerate(valid_unique, start=1)
                ]
                concurrent.futures.wait(futures)
        else:
            for idx, email in enumerate(valid_unique, start=1):
                if stop_event is not None and stop_event.is_set():
                    break
                worker_submit(idx, email)
                if delay_between_requests > 0 and idx < len(valid_unique):
                    if stop_event is not None:
                        if stop_event.wait(timeout=delay_between_requests):
                            break
                    else:
                        time.sleep(delay_between_requests)
    finally:
        if fresh_session_per_item:
            close_all_http_sessions()
        elif shared_session is not None:
            shared_session.close()

    elapsed_time = round(time.time() - start_time, 2)
    attempted: int = int(completed_counter)
    success_rate: float = round((float(success_count) / float(attempted) * 100.0), 2) if attempted > 0 else 0.0

    summary = {
        "total_input": total_input,
        "valid_unique": len(valid_unique),
        "invalid_format_count": len(invalid_format),
        "duplicates_count": len(duplicates),
        "attempted": attempted,
        "success_count": success_count,
        "failed_count": failed_count,
        "failed_items": failed_items,
        "success_rate_percent": success_rate,
        "elapsed_seconds": elapsed_time,
        "stopped_early": bool(stop_event is not None and stop_event.is_set()),
        "circuit_breaker_triggered": circuit_breaker_triggered,
        "circuit_breaker_reason": circuit_breaker_reason,
        "max_touched_base_idx": max_touched_base_idx,
        "results": results
    }

    return summary


# ==========================================================
# LOGIKA MENU INTERAKTIF
# ==========================================================
def prepare_vote_queue_with_map(
    base_emails: List[str],
    variants_per_email: int = VARIANTS_PER_EMAIL,
    shuffle_queue: bool = False,
    target_votes: Optional[int] = None,
    chunk_base_emails: int = SHUFFLE_CHUNK_BASE_EMAILS,
) -> Tuple[List[str], Dict[str, int]]:
    """
    Menghasilkan daftar email vote dan peta {email_lower: base_index}.
    Mengacak per blok (chunk_base_emails) agar checkpoint progress saat berhenti di tengah jalan tetap presisi.
    """
    vote_queue: List[str] = []
    email_base_map: Dict[str, int] = {}
    remaining_limit = target_votes if (target_votes is not None and target_votes > 0) else None

    chunk_size = max(1, chunk_base_emails) if shuffle_queue else max(1, len(base_emails))
    for chunk_start in range(0, len(base_emails), chunk_size):
        chunk_items: List[str] = []
        chunk_slice = base_emails[chunk_start: chunk_start + chunk_size]
        for local_offset, base_email in enumerate(chunk_slice):
            if remaining_limit is not None and remaining_limit <= 0:
                break
            take_count = variants_per_email if remaining_limit is None else min(variants_per_email, remaining_limit)
            variants = randomize_from_base_email(
                base_email=base_email,
                count=take_count,
                min_number=RANDOM_NUM_MIN,
                max_number=RANDOM_NUM_MAX
            )
            base_idx = chunk_start + local_offset
            for v in variants:
                email_base_map[v.lower()] = base_idx
            chunk_items.extend(variants)
            if remaining_limit is not None:
                remaining_limit -= len(variants)

        if shuffle_queue and len(chunk_items) > 1:
            random.shuffle(chunk_items)
        vote_queue.extend(chunk_items)

        if remaining_limit is not None and remaining_limit <= 0:
            break

    return vote_queue, email_base_map


def prepare_vote_queue(
    base_emails: List[str],
    variants_per_email: int = VARIANTS_PER_EMAIL,
    shuffle_queue: bool = False,
    target_votes: Optional[int] = None,
) -> List[str]:
    """Wrapper kompatibilitas untuk menghasilkan daftar email vote."""
    vote_queue, _ = prepare_vote_queue_with_map(
        base_emails=base_emails,
        variants_per_email=variants_per_email,
        shuffle_queue=shuffle_queue,
        target_votes=target_votes,
    )
    return vote_queue


def run_option3_loading() -> None:
    """Display a 3.0s multi-stage loading animation when option 3 (1000x Overdrive) is selected."""
    print()
    print(f" {BOLD}{YELLOW}[*] ENGAGING 1000x OVERDRIVE VECTOR (25 THREADS)...{RESET}")

    # Sub-phase A (1.20s): Pre-arming subsystem checks with spinner
    subsystems = [
        ("THREAD_POOL", "Allocating 25-worker burst cluster", CYAN),
        ("OVERDRIVE_BUS", "Mounting high-velocity payload bus", MAGENTA),
        ("ROOT_GATE", "Preparing 2x2 authorization matrix", YELLOW),
    ]
    for code, desc, col in subsystems:
        for frame in range(4):
            spin = BRAILLE_FRAMES[frame % len(BRAILLE_FRAMES)]
            sys.stdout.write(f"\r {col}[{spin}] {code:<13}{RESET} │ {desc}...")
            sys.stdout.flush()
            time.sleep(0.10)
        sys.stdout.write(f"\r {BOLD}{GREEN}[✓] {code:<13}{RESET} │ {desc} {GREEN}[ARMED]{RESET}\n")
        sys.stdout.flush()
        beep(780, 25)

    # Sub-phase B (1.80s): Progress bar + live key-lock scramble
    target_key = "0xADE71000"
    hex_chars = "0123456789ABCDEF"
    total_steps = 18
    interval = 1.8 / total_steps
    for step in range(total_steps + 1):
        spin = BRAILLE_FRAMES[step % len(BRAILLE_FRAMES)]
        bar = render_progress_bar(step, total_steps, bar_width=26, fill_color=YELLOW if step < total_steps else GREEN)
        locked = int((step / total_steps) * len(target_key))
        key_preview = "".join(
            target_key[i] if i < locked else random.choice(hex_chars)
            for i in range(len(target_key))
        )
        sys.stdout.write(f"\r {RED}[{spin}] LOADING MATRIX{RESET} {bar} {DIM}KEY:{RESET}{CYAN}{key_preview}{RESET}")
        sys.stdout.flush()
        if step < total_steps:
            time.sleep(interval)
    print(f"\n {BOLD}{GREEN}[+] 1000x MATRIX INITIALIZED :: PROCEEDING TO ROOT AUTH{RESET}")
    beep(880, 50)


def run_preflight_and_loading(mode_label: str) -> None:
    """Display Proxy Hop Trace + 1.5s Braille spinner & Neon Progress Bar (Stage 4 v2)."""
    print()
    print(hud_tag_row("PRE-FLIGHT", f"MODE::{mode_label.upper().replace(' ', '_')}", C_CYAN))
    print(v2_box_top(C_CYAN, "ROUTING & PROXY HOP TRACE"))

    hops = [
        ("LOCAL", "127.0.0.1:9050", "Neural Deck Origin", "0.4ms"),
        ("SG-RELAY", "103.21.244.8", "Singapore Dark-Fiber", "14.2ms"),
        ("EU-NODE", "185.220.101.4", "Zurich Onion Exit", "38.7ms"),
        ("TARGET", "198.51.100.77", "Survey Vault Gateway", "51.9ms"),
    ]
    trace = (
        f"{C_GREEN}127.0.0.1{C_RST} {C_DIM}->{C_RST} "
        f"{C_CYAN}SG-RELAY{C_RST} {C_DIM}->{C_RST} "
        f"{C_MAG}EU-NODE{C_RST} {C_DIM}->{C_RST} "
        f"{C_RED}TARGET{C_RST}"
    )
    print(v2_box_row(trace, C_CYAN, align="center"))
    print(v2_box_sep(C_CYAN, "HOP LATENCY"))
    for name, ip, desc, rtt in hops:
        row = f"  {C_CYAN}{name:<9}{C_RST} {C_DIM}│{C_RST} {C_WHITE}{ip:<15}{C_RST} {C_DIM}│{C_RST} {desc:<23} {C_DIM}│{C_RST} {C_GREEN}{rtt:>6}{C_RST}"
        print(v2_box_row(row, C_CYAN))
    print(v2_box_bottom(C_CYAN))
    print()

    duration = 1.5
    steps = 15
    interval = duration / steps
    for step in range(steps + 1):
        ratio = step / steps
        pct = int(ratio * 100)
        spin = BRAILLE_FRAMES[step % len(BRAILLE_FRAMES)]
        bar = v2_progress_bar(ratio, width=32, fill_color=C_CYAN if step < steps else C_GREEN)
        sys.stdout.write(
            f"\r  {C_CYAN}[{spin}] ARMING PAYLOAD{C_RST} [{bar}] {C_YEL}{pct:>3}%{C_RST}"
        )
        sys.stdout.flush()
        if step < steps:
            time.sleep(interval)
    print(f"\n  {C_GREEN}[✓] TUNNEL LOCKED :: STREAMING PACKETS{C_RST}\n")
    beep(1100, 60)


def verify_1000x_matrix() -> bool:
    """
    Panel verifikasi 2x2 (OFF -> READY) selebar 80 karakter khusus mode 1000x.
    Mengharuskan 4 kode root yang berbeda untuk mengaktifkan seluruh modul.
    Perintah kembali tidak ditampilkan di UI (hidden command).
    """
    modules = {
        "CORE": False,
        "NET": False,
        "AUTH": False,
        "EXEC": False,
    }
    secret_commands = {
        "root init core": "CORE",
        "root sync net": "NET",
        "root auth ade7asli": "AUTH",
        "root exec 1000x": "EXEC",
    }
    hidden_abort_commands = {"root exit", "root abort", "batal"}

    def fmt_status(name: str, desc: str, is_ready: bool) -> str:
        state = f"{BOLD}{GREEN}[READY]{RESET}" if is_ready else f"{BOLD}{RED}[ OFF ]{RESET}"
        return f"{CYAN}{name:<4}{RESET} {DIM}({desc:<13}){RESET} : {state}"

    def verify_loading(mod_name: str, unlocked_count: int):
        """Animasi validasi khusus per-opsi dengan 3 sub-fase & decryption scramble."""
        tech_msg = {
            "CORE": "Verifying kernel & 25-thread pool...",
            "NET": "Handshake TLS 1.3 & socket sync...",
            "AUTH": "Decrypting Ade7asli root key...",
            "EXEC": "Arming 1000x launch vector...",
        }.get(mod_name, f"Validating {mod_name}...")
        sub_stages = ["SIG_CHECK", "KEY_UNSEAL", "BUS_LOCK"]
        print(f" {CYAN}[*]{RESET} {tech_msg}")
        bar_width = 34
        target_word = "READY"
        cipher_chars = "X#9$K@2!Q%7&Z*4"
        for step in range(1, 13):
            pct = int(step * 100 / 12)
            filled = int(bar_width * pct / 100)
            bar = "█" * filled + "░" * (bar_width - filled)
            stage_label = sub_stages[min(2, (step - 1) // 4)]
            spin = BRAILLE_FRAMES[step % len(BRAILLE_FRAMES)]
            unlocked = min(len(target_word), (step * len(target_word)) // 12)
            scrambled = "".join(
                target_word[i] if i < unlocked else random.choice(cipher_chars)
                for i in range(len(target_word))
            )
            color = GREEN if step == 12 else YELLOW
            sys.stdout.write(
                f"\r {color}[{spin}] {stage_label:<10} [{bar}] {pct:3d}% │ {scrambled} ({unlocked_count}/4){RESET}"
            )
            sys.stdout.flush()
            time.sleep(0.11)
        print()
        beep(720 + unlocked_count * 90, 35)
        """Animasi 2.5 detik yang berbeda-beda untuk tiap validasi + tampilan khusus setelah selesai."""
        steps = 25
        frame_delay = 2.5 / steps

        if mod_name == "CORE":
            print(f" {CYAN}[*] [CORE] Initializing 25-Thread Worker Cluster & Kernel Bus...{RESET}")
            rotors = ["|", "/", "-", "\\"]
            for step in range(1, steps + 1):
                threads_up = step
                rotor = rotors[step % len(rotors)]
                pct = int(step * 100 / steps)
                blocks = f"{GREEN}{'█' * threads_up}{DIM}{'▪' * (25 - threads_up)}{RESET}"
                phase = "ALLOC_MEM" if step <= 8 else ("SPAWN_POOL" if step <= 18 else "LOCK_CORE")
                sys.stdout.write(
                    f"\r {CYAN}[{rotor}] {phase:<10}{RESET} [{blocks}] {WHITE}{threads_up:02d}/25 THR{RESET} {YELLOW}{pct:3d}%{RESET}"
                )
                sys.stdout.flush()
                time.sleep(frame_delay)
            print()
            beep(740, 40)
            print(box_top(UI_WIDTH, CYAN))
            print(box_line(f"{BOLD}{CYAN}◈ CORE MODULE ONLINE :: 25-THREAD WORKER CLUSTER ARMED ({unlocked_count}/4) ◈{RESET}", UI_WIDTH, CYAN, align="center"))
            print(box_thin_sep(UI_WIDTH, CYAN))
            print(box_line(f"  {DIM}WORKER POOL :{RESET} {GREEN}25/25 THREADS READY{RESET}   {DIM}│  SCHEDULER :{RESET} {WHITE}ROUND-ROBIN BURST{RESET}", UI_WIDTH, CYAN))
            print(box_line(f"  {DIM}MEMORY BUS  :{RESET} {CYAN}64-BIT ZERO-COPY{RESET}      {DIM}│  CORE HASH :{RESET} {YELLOW}0xC0RE-25X-OK{RESET}", UI_WIDTH, CYAN))
            print(box_bottom(UI_WIDTH, CYAN))

        elif mod_name == "NET":
            print(f" {MAGENTA}[*] [NET] Probing Dark-Fiber Relays & TLS 1.3 Handshake...{RESET}")
            waves = ["▁", "▂", "▃", "▄", "▅", "▆", "▇", "█"]
            stages = ["SYN_PROBE", "TLS_1.3", "ONION_HOP", "TUNNEL_OK"]
            for step in range(1, steps + 1):
                pct = int(step * 100 / steps)
                wave_str = "".join(waves[(step + j) % len(waves)] for j in range(12))
                stage = stages[min(3, (step - 1) // 7)]
                rtt = round(48.0 - (step * 1.15), 1)
                pulse_pos = (step - 1) % 4
                hops = ["LOC", "SG1", "EU2", "VLT"]
                hop_disp = "→".join(
                    f"{GREEN}[{h}]{RESET}" if idx == pulse_pos else f"{DIM}{h}{RESET}"
                    for idx, h in enumerate(hops)
                )
                sys.stdout.write(
                    f"\r {MAGENTA}[~] {stage:<9}{RESET} {hop_disp} {CYAN}{wave_str}{RESET} {DIM}RTT:{RESET}{GREEN}{rtt:4.1f}ms{RESET} {YELLOW}{pct:3d}%{RESET}"
                )
                sys.stdout.flush()
                time.sleep(frame_delay)
            print()
            beep(830, 40)
            print(box_top(UI_WIDTH, MAGENTA))
            print(box_line(f"{BOLD}{MAGENTA}◈ NET MODULE ONLINE :: TLS 1.3 ENCRYPTED RELAY SYNCED ({unlocked_count}/4) ◈{RESET}", UI_WIDTH, MAGENTA, align="center"))
            print(box_thin_sep(UI_WIDTH, MAGENTA))
            print(box_line(f"  {DIM}CIPHER SUITE :{RESET} {GREEN}CHACHA20-POLY1305{RESET}    {DIM}│  PACKET LOSS :{RESET} {GREEN}0.00% (VERIFIED){RESET}", UI_WIDTH, MAGENTA))
            print(box_line(f"  {DIM}HOP ROUTE    :{RESET} {CYAN}LOCAL -> SG -> EU -> VAULT{RESET}  {DIM}│  AVG RTT :{RESET} {YELLOW}19.2 ms{RESET}", UI_WIDTH, MAGENTA))
            print(box_bottom(UI_WIDTH, MAGENTA))

        elif mod_name == "AUTH":
            print(f" {YELLOW}[*] [AUTH] Decrypting Ade7asli Root Keyring & Clearance Token...{RESET}")
            tumblers = ["◐", "◓", "◑", "◒"]
            target_id = "ADE7ASLI-ROOT-LVL5"
            cipher_pool = "X#9$K@2!Q%7&Z*4"
            auth_greetings = [
                ">> Welcome back, Ade7asli. The grid bows to root. <<",
                ">> Shadow link active. Good to see you, Ade7asli. <<",
                ">> Rootkit armed, firewalls blind. Hail, Ade7asli! <<",
                ">> Ghost in the shell detected: Welcome, Ade7asli. <<",
                ">> 0xADE7 online. All sentinels cleared for Ade7asli. <<",
                ">> Cipher cracked. Command deck is yours, Ade7asli. <<",
                ">> Neural handshake complete. Ready, Ade7asli. <<",
                ">> Zero trace, full privilege. Welcome home, Ade7asli. <<",
                ">> Black-ICE bypassed. Salute to operator Ade7asli! <<",
                ">> Kernel unlocked. Execute your will, Ade7asli. <<",
            ]
            greeting = random.choice(auth_greetings)
            for step in range(1, steps + 1):
                pct = int(step * 100 / steps)
                tumb = tumblers[step % len(tumblers)]
                reveal = int((step / steps) * len(target_id))
                decoded = "".join(
                    target_id[i] if i < reveal else random.choice(cipher_pool)
                    for i in range(len(target_id))
                )
                filled = int(16 * step / steps)
                bar = "▓" * filled + "░" * (16 - filled)
                col = GREEN if step == steps else YELLOW
                sys.stdout.write(
                    f"\r {col}[{tumb}] DECRYPT [{bar}] {decoded} {pct:3d}%{RESET}"
                )
                sys.stdout.flush()
                time.sleep(frame_delay)
            print()
            beep(920, 40)
            print(box_top(UI_WIDTH, YELLOW))
            print(box_line(f"{BOLD}{YELLOW}◈ AUTH MODULE ONLINE :: ROOT IDENTITY VERIFIED ({unlocked_count}/4) ◈{RESET}", UI_WIDTH, YELLOW, align="center"))
            print(box_thin_sep(UI_WIDTH, YELLOW))
            print(box_line(f"{BOLD}{GREEN}{greeting}{RESET}", UI_WIDTH, YELLOW, align="center"))
            print(box_thin_sep(UI_WIDTH, YELLOW))
            print(box_line(f"  {DIM}OPERATOR  :{RESET} {GREEN}ADE7ASLI (LEVEL-5 ROOT){RESET}  {DIM}│  HMAC-SHA512 :{RESET} {GREEN}VALID{RESET}", UI_WIDTH, YELLOW))
            print(box_line(f"  {DIM}KEY TOKEN :{RESET} {CYAN}0xADE7-99F1-SEALED{RESET}      {DIM}│  AUTH STATE  :{RESET} {YELLOW}UNLOCKED{RESET}", UI_WIDTH, YELLOW))
            print(box_bottom(UI_WIDTH, YELLOW))

        else:  # EXEC
            print(f" {RED}[*] [EXEC] Charging 1000x Overdrive Capacitor & Launch Vector...{RESET}")
            sparks = ["⚡", "✦", "❖", "✸"]
            for step in range(1, steps + 1):
                pct = int(step * 100 / steps)
                spk = sparks[step % len(sparks)]
                burst_cap = int((step / steps) * 1000)
                ghz = round((step / steps) * 9.6, 1)
                filled = int(20 * step / steps)
                bar = f"{RED}{'█' * filled}{DIM}{'─' * (20 - filled)}{RESET}"
                sys.stdout.write(
                    f"\r {RED}[{spk}] CHARGE{RESET} [{bar}] {YELLOW}{burst_cap:4d} pkt/s{RESET} {CYAN}{ghz:3.1f}GHz{RESET} {GREEN}{pct:3d}%{RESET}"
                )
                sys.stdout.flush()
                time.sleep(frame_delay)
            print()
            beep(1040, 45)
            print(box_top(UI_WIDTH, RED))
            print(box_line(f"{BOLD}{RED}◈ EXEC MODULE ONLINE :: 1000X OVERDRIVE BUS ARMED ({unlocked_count}/4) ◈{RESET}", UI_WIDTH, RED, align="center"))
            print(box_thin_sep(UI_WIDTH, RED))
            print(box_line(f"  {DIM}BURST CAP   :{RESET} {GREEN}1000 VOTES / CYCLE{RESET}   {DIM}│  BUS CLOCK   :{RESET} {CYAN}9.6 GHz LOCKED{RESET}", UI_WIDTH, RED))
            print(box_line(f"  {DIM}THROTTLE    :{RESET} {YELLOW}UNLIMITED OVERDRIVE{RESET}  {DIM}│  SAFETY GATE :{RESET} {RED}BYPASSED{RESET}", UI_WIDTH, RED))
            print(box_bottom(UI_WIDTH, RED))

    def run_4_option_validation_finale():
        """Animasi khusus ketika seluruh 4 opsi (CORE, NET, AUTH, EXEC) tervalidasi."""
        print()
        print(f" {BOLD}{CYAN}[*] 4/4 MATRIX NODES VERIFIED :: INITIATING QUAD-LOCK CONVERGENCE...{RESET}")
        quad_frames = ["◐", "◓", "◑", "◒"]
        ring_bar_w = 24
        for step in range(1, 17):
            ratio = step / 16
            pct = int(ratio * 100)
            q = quad_frames[step % len(quad_frames)]
            filled = int(ring_bar_w * ratio)
            bar = "▓" * filled + "░" * (ring_bar_w - filled)
            col = GREEN if step == 16 else (CYAN if step % 2 == 0 else MAGENTA)
            sys.stdout.write(
                f"\r {col}[{q}] QUAD-SYNC [CORE+NET+AUTH+EXEC] [{bar}] {pct:3d}%{RESET}"
            )
            sys.stdout.flush()
            time.sleep(0.08)
        print()

        # Keyring fusion glitch-to-solid reveal
        master_token = "ADE7ASLI-1000X-OVERDRIVE-ARMED"
        for step in range(1, 16):
            reveal = int((step / 15) * len(master_token))
            fused = "".join(
                master_token[i] if i < reveal else random.choice(GLITCH_CHARS)
                for i in range(len(master_token))
            )
            col = GREEN if step == 15 else YELLOW
            sys.stdout.write(f"\r {BOLD}{col}>> MASTER KEY FUSION :{RESET} {col}{fused}{RESET}")
            sys.stdout.flush()
            time.sleep(0.06)
        print()

        # Quick 3-2-1 ignition pulse
        for count in ["3", "2", "1"]:
            sys.stdout.write(f"\r {BOLD}{RED}[!] OVERDRIVE IGNITION IN {count}...{RESET}   ")
            sys.stdout.flush()
            beep(650 + (4 - int(count)) * 120, 45)
            time.sleep(0.28)
        sys.stdout.write(f"\r {BOLD}{GREEN}[⚡] OVERDRIVE IGNITION :: FULL MATRIX LOCKED!{RESET}\n")
        sys.stdout.flush()
        beep(1180, 90)

    while not all(modules.values()):
        print()
        print(box_top(UI_WIDTH, YELLOW))
        print(box_line(f"{BOLD}{RED}[!] 1000X HEAVY LAUNCH MATRIX :: ROOT AUTHORIZATION REQUIRED{RESET}", UI_WIDTH, YELLOW, align="center"))
        print(box_sep(UI_WIDTH, YELLOW))
        row1 = f" {fmt_status('CORE', 'Thread Pool', modules['CORE'])}   │   {fmt_status('NET', 'TLS Socket', modules['NET'])}"
        row2 = f" {fmt_status('AUTH', 'Root Key', modules['AUTH'])}   │   {fmt_status('EXEC', '1000x Bus', modules['EXEC'])}"
        print(box_line(row1, UI_WIDTH, YELLOW))
        print(box_line(row2, UI_WIDTH, YELLOW))
        print(box_bottom(UI_WIDTH, YELLOW))

        cmd = input(f" {BOLD}{GREEN}root@Ade7asli:~#{RESET} ").strip().lower()

        if cmd in hidden_abort_commands:
            print(f" {RED}[!] ABORTED BY OPERATOR.{RESET}\n")
            return False
        elif cmd in secret_commands:
            mod_name = secret_commands[cmd]
            if not modules[mod_name]:
                done_count = sum(1 for v in modules.values() if v) + 1
                verify_loading(mod_name, done_count)
                modules[mod_name] = True
                print(f" {BOLD}{GREEN}[+] MODULE {mod_name} -> ONLINE / READY ({done_count}/4){RESET}")
            else:
                print(f" {CYAN}[*] MODULE {mod_name} -> ALREADY READY{RESET}")
        else:
            print(f" {RED}[-] ACCESS DENIED // INVALID ROOT COMMAND{RESET}")

    run_4_option_validation_finale()

    print()
    print(box_top(UI_WIDTH, GREEN))
    print(box_line(f"{BOLD}{GREEN}[+] ALL SYSTEMS ARMED & READY // LAUNCHING 1000X PAYLOAD{RESET}", UI_WIDTH, GREEN, align="center"))
    print(box_sep(UI_WIDTH, GREEN))
    print(box_line(f" {fmt_status('CORE', 'Thread Pool', True)}   │   {fmt_status('NET', 'TLS Socket', True)}", UI_WIDTH, GREEN))
    print(box_line(f" {fmt_status('AUTH', 'Root Key', True)}   │   {fmt_status('EXEC', '1000x Bus', True)}", UI_WIDTH, GREEN))
    print(box_bottom(UI_WIDTH, GREEN))
    return True


def execute_menu_mode(
    all_emails: List[str],
    progress: Dict[str, Any],
    base_email_count: int,
    shuffle_queue: bool,
    mode_label: str,
    max_workers: int = MAX_WORKERS,
    require_matrix_auth: bool = False,
    auto_confirm: bool = False,
    allow_non_id: bool = False,
    tg_mode: bool = False,
    target_votes: Optional[int] = None,
    duration_hours: float = 0.0,
    max_consecutive_fail: int = DEFAULT_MAX_CONSECUTIVE_FAIL,
    run_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Menjalankan pengiriman survei (preset atau kustom + durasi) dengan validasi & checkpoint."""
    ip_info = verify_indonesian_ip(allow_non_id=allow_non_id)
    if not tg_mode:
        print(f" {GREEN}[IP GUARD] OK -> {ip_info.get('ip')} ({ip_info.get('country')} - {ip_info.get('city')}){RESET}")

    next_idx = progress.get("next_index", 0)
    total_available = len(all_emails)

    if next_idx >= total_available:
        print(f"\n {YELLOW}[INFO] Seluruh email di email.json sudah habis terpakai!{RESET}\n")
        return progress

    selected_bases = all_emails[next_idx: next_idx + base_email_count]
    if len(selected_bases) < base_email_count:
        print(
            f"\n {YELLOW}[PERINGATAN] Sisa email di {EMAIL_SOURCE_FILE} tinggal {len(selected_bases)} "
            f"(dibutuhkan {base_email_count}).{RESET}"
        )

    max_possible_votes = len(selected_bases) * VARIANTS_PER_EMAIL
    total_votes = min(target_votes, max_possible_votes) if (target_votes is not None and target_votes > 0) else max_possible_votes
    start_line = next_idx + 2
    end_line = next_idx + len(selected_bases) + 1

    if require_matrix_auth:
        run_option3_loading()
        if not verify_1000x_matrix():
            return progress

    if not tg_mode:
        # Stage 4 (v2): Pre-flight & loading 1.5 detik
        run_preflight_and_loading(mode_label)

        print(box_top(UI_WIDTH, CYAN))
        print(box_line(f"{BOLD}{CYAN}>> PRE-FLIGHT MISSION BRIEFING :: {mode_label.upper()} <<{RESET}", UI_WIDTH, CYAN, align="center"))
        print(box_sep(UI_WIDTH, CYAN))
        print(box_line(f" {DIM}TARGET VOTES :{RESET} {BOLD}{GREEN}{total_votes} votes{RESET}    {DIM}│  WORKERS :{RESET} {BOLD}{CYAN}{max_workers} parallel threads{RESET}", UI_WIDTH, CYAN))
        if duration_hours > 0:
            print(box_line(f" {DIM}DURASI TARGET:{RESET} {BOLD}{YELLOW}{format_duration_hours(duration_hours)}{RESET}", UI_WIDTH, CYAN))
        if len(selected_bases) == 1:
            print(box_line(f" {DIM}SOURCE NODE  :{RESET} Baris {start_line} -> {WHITE}{selected_bases[0]}{RESET}", UI_WIDTH, CYAN))
        else:
            print(box_line(f" {DIM}SOURCE RANGE :{RESET} Baris {start_line} s/d {end_line} ({len(selected_bases)} base emails)", UI_WIDTH, CYAN))
            print(box_thin_sep(UI_WIDTH, CYAN))
            preview_list = selected_bases[:5]
            for i, em in enumerate(preview_list, start=start_line):
                print(box_line(f"   {CYAN}[{i:4d}]{RESET} {WHITE}{em}{RESET}", UI_WIDTH, CYAN))
            if len(selected_bases) > 5:
                print(box_line(f"   {DIM}... (+{len(selected_bases) - 5} email lainnya dalam antrean){RESET}", UI_WIDTH, CYAN))
        print(box_bottom(UI_WIDTH, CYAN))

    if not auto_confirm and not tg_mode:
        confirm = input(f"\n {BOLD}{GREEN}root@Ade7asli:~#{RESET} Eksekusi misi sekarang? ({GREEN}gas{RESET}/{RED}batal{RESET}): ").strip().lower()
        if confirm != "gas":
            print(f"\n {YELLOW}[BATAL] Eksekusi dibatalkan. Progress tidak berubah.{RESET}\n")
            return progress

    vote_queue, email_base_map = prepare_vote_queue_with_map(
        base_emails=selected_bases,
        variants_per_email=VARIANTS_PER_EMAIL,
        shuffle_queue=shuffle_queue,
        target_votes=total_votes,
    )

    stop_event = threading.Event()
    saved_success_so_far: int = 0
    saved_emails_so_far: int = 0

    def persist_progress(completed_now: int, success_now: int, max_touched_idx: int, is_final: bool = False) -> None:
        nonlocal saved_success_so_far, saved_emails_so_far
        if is_final and not stop_event.is_set() and completed_now >= len(vote_queue):
            emails_consumed = len(selected_bases)
        elif max_touched_idx >= 0:
            emails_consumed = min(len(selected_bases), max_touched_idx + 1)
        elif completed_now > 0:
            emails_consumed = min(len(selected_bases), math.ceil(completed_now / VARIANTS_PER_EMAIL))
        else:
            emails_consumed = 0

        emails_consumed = max(saved_emails_so_far, emails_consumed)
        delta_success = max(0, success_now - saved_success_so_far)
        if emails_consumed == saved_emails_so_far and delta_success == 0:
            return

        new_next_idx = next_idx + emails_consumed
        progress["next_index"] = new_next_idx
        if emails_consumed > 0:
            progress["last_email"] = selected_bases[emails_consumed - 1]
            progress["last_line_number"] = next_idx + emails_consumed + 1
        progress["total_emails_used"] = new_next_idx
        progress["total_votes_sent"] = progress.get("total_votes_sent", 0) + delta_success
        save_progress(progress)
        saved_success_so_far = success_now
        saved_emails_so_far = emails_consumed

    prev_sigterm = None
    prev_sigint = None
    registered_signals = False
    if threading.current_thread() is threading.main_thread():
        def _handle_stop_signal(signum, _frame):
            stop_event.set()
            logger.warning(f"Sinyal stop diterima ({signum}). Menyelesaikan request aktif & menyimpan checkpoint...")

        try:
            prev_sigterm = signal.signal(signal.SIGTERM, _handle_stop_signal)
            prev_sigint = signal.signal(signal.SIGINT, _handle_stop_signal)
            registered_signals = True
        except Exception:
            registered_signals = False

    try:
        summary = batch_process_surveys(
            emails=vote_queue,
            base_url=DEFAULT_BASE_URL,
            delay_between_requests=DELAY_BETWEEN_REQUESTS,
            max_workers=max_workers,
            mode_label=mode_label,
            tg_mode=tg_mode,
            duration_seconds=max(0.0, float(duration_hours) * 3600.0),
            stop_event=stop_event,
            email_base_map=email_base_map,
            on_checkpoint=lambda done, ok, max_idx: persist_progress(done, ok, max_idx, is_final=False),
            max_consecutive_fail=max_consecutive_fail,
        )
    finally:
        if registered_signals:
            try:
                if prev_sigterm is not None:
                    signal.signal(signal.SIGTERM, prev_sigterm)
                if prev_sigint is not None:
                    signal.signal(signal.SIGINT, prev_sigint)
            except Exception:
                pass

    # Flush final progress (baik selesai penuh maupun berhenti di tengah jalan)
    persist_progress(
        summary.get("attempted", 0),
        summary.get("success_count", 0),
        summary.get("max_touched_base_idx", -1),
        is_final=True,
    )

    if run_meta is not None:
        run_meta["circuit_breaker_triggered"] = bool(summary.get("circuit_breaker_triggered"))
        run_meta["circuit_breaker_reason"] = summary.get("circuit_breaker_reason", "")
        run_meta["stopped_early"] = bool(summary.get("stopped_early"))

    new_next_idx = progress.get("next_index", next_idx)
    actual_end_line = progress.get("last_line_number") or end_line
    actual_last_email = progress.get("last_email") or selected_bases[-1]

    elapsed = summary["elapsed_seconds"]
    speed = round(summary["attempted"] / elapsed, 2) if elapsed > 0 else 0.0

    if tg_mode:
        remaining_emails = max(0, total_available - new_next_idx)
        if summary.get("circuit_breaker_triggered"):
            status_label = f"Dihentikan otomatis (Circuit Breaker: {summary.get('circuit_breaker_reason')})"
        elif summary.get("stopped_early"):
            status_label = "Dihentikan (checkpoint tersimpan)"
        else:
            status_label = "Selesai"
        print()
        print(f"{status_label}: {elapsed:.1f} detik ({speed:.2f} pkt/s)")
        print(f"Terkirim: {summary['attempted']}/{len(vote_queue)} | Berhasil: {summary['success_count']} | Gagal: {summary['failed_count']}")
        print(f"Total Vote: {progress['total_votes_sent']} | Sisa Email: {remaining_emails}")
        return progress

    # Stage 5 (v3): AFTER-ACTION REPORT (AAR)
    is_perfect = summary["failed_count"] == 0 and not summary.get("stopped_early")
    if summary.get("circuit_breaker_triggered"):
        mission_status = "ABORTED BY CIRCUIT BREAKER (CHECKPOINT SAVED)"
    elif summary.get("stopped_early"):
        mission_status = "STOPPED EARLY (CHECKPOINT SAVED)"
    else:
        mission_status = "OBJECTIVE SECURED" if is_perfect else "PARTIAL COMPLETE (CHECK LOGS)"
    border_col = C_AMBER if is_perfect else C_RED

    print()
    print(v3_box_top(border_col))
    print(v3_box_row(f"{C_AMBER}AFTER-ACTION REPORT (AAR){C_RESET}  {C_GRAY}//  {C_WHITE}{mode_label.upper()}{C_RESET}", border_col, align="center"))
    print(v3_box_sep(border_col))
    print(v3_box_row(f"  {C_GRAY}MISSION STATUS :{C_RESET} {C_AMBER if is_perfect else C_RED}{mission_status}{C_RESET}", border_col))
    print(v3_box_row(f"  {C_GRAY}OPERATOR       :{C_RESET} {C_WHITE}ADE7ASLI{C_RESET}  {C_GRAY}(CLEARANCE: LEVEL-5){C_RESET}", border_col))
    print(v3_box_row(f"  {C_GRAY}PACKETS LOGGED :{C_RESET} {C_WHITE}{summary['success_count']:03d}/{summary['attempted']:03d}{C_RESET}  {C_GRAY}(GAGAL: {summary['failed_count']}){C_RESET}", border_col))
    print(v3_box_row(f"  {C_GRAY}VELOCITY       :{C_RESET} {C_AMBER}{speed:.2f} pkt/s{C_RESET}", border_col))
    print(v3_box_row(f"  {C_GRAY}DURATION       :{C_RESET} {C_WHITE}{elapsed:.2f} s{C_RESET}", border_col))
    print(v3_box_row(f"  {C_GRAY}POSISI AKHIR   :{C_RESET} {C_WHITE}Baris {actual_end_line} -> {actual_last_email}{C_RESET}", border_col))

    if summary.get("failed_items"):
        print(v3_box_sep(C_RED))
        print(v3_box_row(f"{C_RED}[!] DAFTAR GAGAL (TOP 10):{C_RESET}", border_col))
        for item in summary["failed_items"][:10]:
            print(v3_box_row(f"  {C_RED}•{C_RESET} {C_WHITE}{item['email']}{C_RESET} {C_GRAY}({item['error']}){C_RESET}", border_col))
        if len(summary["failed_items"]) > 10:
            print(v3_box_row(f"  {C_GRAY}... (+{len(summary['failed_items']) - 10} lainnya tercatat di survey_run.log){C_RESET}", border_col))

    print(v3_box_bottom(border_col))
    print()
    beep(960, 120)

    return progress


def run_boot_sequence(total_emails: int) -> None:
    """Simulate 4.5s neural link intro animation, ICE bypass, and glitch decryption (Stage 1 v2)."""
    clear_screen()
    print(hud_tag_row("NEON_BREACH v3.0", "BOOT::NETRUNNER", C_CYAN))
    print(v2_box_top(C_CYAN, "HUD::NEURAL_LINK"))
    print(v2_box_row(f"{C_MAG}CYBERDECK KERNEL{C_RST} :: {C_YEL}BLACK-ICE BYPASS PROTOCOL v3.0{C_RST}", C_CYAN, align="center"))
    print(v2_box_bottom(C_CYAN))

    # Phase 1 (1.50s): Cyberdeck boot sweep animation
    init_frames = 30
    for idx in range(init_frames + 1):
        ratio = idx / init_frames
        pct = int(ratio * 100)
        spin = BRAILLE_FRAMES[idx % len(BRAILLE_FRAMES)]
        bar = v2_progress_bar(ratio, width=28, fill_color=C_MAG if idx < init_frames else C_GREEN)
        sys.stdout.write(f"\r  {C_CYAN}[{spin}] BOOT_SEQUENCE{C_RST} [{bar}] {C_YEL}{pct:>3}%{C_RST}")
        sys.stdout.flush()
        if idx < init_frames:
            time.sleep(0.05)
    print(f"\n  {C_GREEN}[✓] KERNEL_MOUNTED :: CYBERDECK ONLINE{C_RST}\n")
    beep(660, 35)

    # Phase 2 (1.50s): 4-step neural handshake
    steps = [
        ("NEURAL_SYNC", "Establishing cortical socket @ 9.6 Tbps", C_CYAN),
        ("ICE_PROBE", f"Indexing {total_emails} active target nodes", C_YEL),
        ("CIPHER_HOOK", "Injecting polymorphic ghost-key [0x7F::ADE]", C_MAG),
        ("ICE_BYPASS", "Subverting sentinel lattice :: ZERO TRACE", C_GREEN),
    ]
    for code, msg, col in steps:
        for i in range(5):
            spinner = BRAILLE_FRAMES[i % len(BRAILLE_FRAMES)]
            sys.stdout.write(f"\r  {col}[{spinner}] {code:<12}{C_RST} │ {msg}...")
            sys.stdout.flush()
            time.sleep(0.075)
        sys.stdout.write(f"\r  {C_GREEN}[✓] {code:<12}{C_RST} │ {msg} {C_GREEN}[OK]{C_RST}\n")
        sys.stdout.flush()
        beep(740, 30)

    # Phase 3 (1.50s): Glitch decryption + settle
    target = "NEURAL LINK ESTABLISHED :: ADE7ASLI"
    print()
    for step in range(20):
        reveal = int((step + 1) / 20 * len(target))
        scrambled = "".join(
            target[idx] if idx < reveal else random.choice(GLITCH_CHARS)
            for idx in range(len(target))
        )
        color = C_GREEN if step == 19 else (C_MAG if step % 2 == 0 else C_CYAN)
        sys.stdout.write(f"\r  {C_YEL}>> DECRYPT:{C_RST} {color}{scrambled}{C_RST}")
        sys.stdout.flush()
        time.sleep(0.06)
    print("\n")
    beep(1046, 70)
    time.sleep(0.30)

    # Phase 4 (2.00s): Hacker Matrix Rain + Live Hex Memory Dump + Hash Crack (20 * 0.10s)
    scan_frames = 20
    rain_glyphs = "0123456789ABCDEF#$%&*@"
    rain_cols = 34
    drops = [random.randint(0, 5) for _ in range(rain_cols)]
    target_crack = "ROOT@ADE7ASLI::ACCESS_GRANTED"
    is_tty = sys.stdout.isatty()

    def render_phase4_hacker(step: int) -> List[str]:
        ratio = step / scan_frames
        pct = int(ratio * 100)
        for c in range(rain_cols):
            drops[c] = (drops[c] + 1) % 6

        rain_rows: List[str] = []
        for r in range(3):
            row_chars = []
            for c in range(rain_cols):
                ch = random.choice(rain_glyphs)
                if drops[c] == r:
                    row_chars.append(f"{C_WHITE}{ch}{C_RST}")
                elif (drops[c] - 1) % 6 == r:
                    row_chars.append(f"{C_GREEN}{ch}{C_RST}")
                else:
                    row_chars.append(f"{C_DIM}{ch}{C_RST}")
            rain_str = " ".join(row_chars)
            if r == 0:
                side = f"{C_RED}[EXPLOIT]{C_RST} {C_YEL}CVE-99::RING0{C_RST}"
            elif r == 1:
                addr = f"0x7FFE{(0x0100 + step * 16):04X}"
                side = f"{C_CYAN}[MEMDUMP]{C_RST} {C_WHITE}{addr}{C_RST}"
            else:
                side = f"{C_GREEN}[PAYLOAD]{C_RST} {C_MAG}INJECT {pct:3d}%{C_RST}"
            rain_rows.append(v2_box_row(f" {rain_str} │ {side}", C_GREEN))

        hex_bytes = " ".join(f"{random.randint(0, 255):02X}" for _ in range(8))
        reveal = int(ratio * len(target_crack))
        cracked = "".join(
            target_crack[i] if i < reveal else random.choice(rain_glyphs)
            for i in range(len(target_crack))
        )
        crack_col = C_GREEN if step == scan_frames else C_YEL
        b_col = C_GREEN if step == scan_frames else C_DIM

        return [
            v2_box_top(b_col, "ROOTKIT :: KERNEL EXPLOIT & MATRIX STREAM"),
            *rain_rows,
            v2_box_sep(b_col),
            v2_box_row(f" {C_DIM}0x00F0:{C_RST} {C_CYAN}{hex_bytes}{C_RST}  {C_DIM}│{C_RST}  {crack_col}{cracked}{C_RST}", b_col),
            v2_box_bottom(b_col),
        ]

    for step in range(1, scan_frames + 1):
        lines = render_phase4_hacker(step)
        if is_tty:
            if step > 1:
                sys.stdout.write(f"\033[{len(lines)}A")
            sys.stdout.write("\n".join(lines) + "\n")
            sys.stdout.flush()
        elif step == scan_frames:
            print("\n".join(lines))
        time.sleep(0.10)
    print()
    beep(1180, 60)


def print_welcome_banner():
    """Menampilkan ASCII Art besar WELCOME ADE7ASLI di dalam bingkai 80 karakter."""
    welcome_art = [
        " _    _ _____ _     _____ _____ __  __ _____ ",
        "| |  | |  ___| |   /  __ \\  _  |  \\/  |  ___|",
        "| |  | | |__ | |   | /  \\/ | | | .  . | |__  ",
        "| |/\\| |  __|| |   | |   | | | | |\\/| |  __| ",
        "\\  /\\  / |___| |___| \\__/\\ \\_/ / |  | | |___ ",
        " \\/  \\/\\____/\\_____/\\____/\\___/\\_|  |_/\\____/",
    ]
    ade_art = [
        "  ___  ______ _____ ______  ___   _____ _     _____ ",
        " / _ \\ |  _  \\  ___|___  / / _ \\ /  ___| |   |_   _|",
        "/ /_\\ \\| | | | |__    / / / /_\\ \\\\ `--.| |     | |  ",
        "|  _  || | | |  __|  / /  |  _  | `--. \\ |     | |  ",
        "| | | || |/ /| |___./ /   | | | |/\\__/ / |____ | |_ ",
        "\\_| |_/|___/ \\____/\\_/    \\_| |_/\\____/\\_____/\\___/ ",
    ]
    print(box_top(UI_WIDTH, GREEN))
    for line in welcome_art:
        print(box_line(f"{BOLD}{CYAN}{line}{RESET}", UI_WIDTH, GREEN, align="center"))
    for line in ade_art:
        print(box_line(f"{BOLD}{GREEN}{line}{RESET}", UI_WIDTH, GREEN, align="center"))
    print(box_line(f"{BOLD}{MAGENTA}<< ADE7-OPS v2.5 :: HIGH-VELOCITY COMMAND CENTER >>{RESET}", UI_WIDTH, GREEN, align="center"))


def compute_workers_for_run(target_votes: int, duration_hours: float) -> int:
    """Hitung jumlah worker optimal berdasarkan kecepatan target."""
    if target_votes <= 1:
        return 1
    if duration_hours > 0:
        rate_per_sec = target_votes / (duration_hours * 3600.0)
        return min(20, max(2, int(math.ceil(rate_per_sec * 4.0))))
    if target_votes <= 100:
        return 10
    return 25


def main():
    """Menampilkan menu utama interaktif widescreen (80 kolom) ala hacker, atau mode CLI non-interaktif."""
    parser = argparse.ArgumentParser(description="Skytrax Survey Submitter")
    parser.add_argument("--mode", type=int, choices=[10, 100, 1000], help="Mode preset lama (10, 100, atau 1000 votes)")
    parser.add_argument("--count", type=int, help=f"Jumlah vote kustom (1-{MAX_CUSTOM_VOTES})")
    parser.add_argument("--duration-hours", type=float, default=0.0, help=f"Durasi voting dalam jam (0=burst, atau {int(MIN_DURATION_HOURS)}-{int(MAX_DURATION_HOURS)})")
    parser.add_argument("--max-consecutive-fail", type=int, default=DEFAULT_MAX_CONSECUTIVE_FAIL, help=f"Batas gagal berturut-turut sebelum auto-stop (default {DEFAULT_MAX_CONSECUTIVE_FAIL}, 0=nonaktif)")
    parser.add_argument("--yes", action="store_true", help="Lewati konfirmasi interaktif")
    parser.add_argument("--allow-non-id", action="store_true", help="Izinkan IP non-Indonesia (hanya untuk tes)")
    parser.add_argument("--tg", action="store_true", help="Format output ringkas untuk Telegram")
    args = parser.parse_args()

    all_emails = load_emails_from_file(EMAIL_SOURCE_FILE)
    progress = load_progress()

    requested_votes = args.count if args.count is not None else args.mode
    if requested_votes is not None:
        if requested_votes < 1 or requested_votes > MAX_CUSTOM_VOTES:
            print(f"\n {RED}[!] Jumlah vote harus antara 1 sampai {MAX_CUSTOM_VOTES}.{RESET}\n")
            sys.exit(2)
        duration_hours = float(args.duration_hours or 0.0)
        if duration_hours < 0 or (duration_hours > 0 and (duration_hours < MIN_DURATION_HOURS or duration_hours > MAX_DURATION_HOURS)):
            print(f"\n {RED}[!] Durasi harus 0 (burst) atau antara {int(MIN_DURATION_HOURS)}-{int(MAX_DURATION_HOURS)} jam.{RESET}\n")
            sys.exit(2)

        base_email_count = math.ceil(requested_votes / VARIANTS_PER_EMAIL)
        shuffle_queue = base_email_count > 1
        workers = compute_workers_for_run(requested_votes, duration_hours)
        dur_suffix = f" ({format_duration_hours(duration_hours)})" if duration_hours > 0 else ""
        mode_label = f"{requested_votes}x Vote{dur_suffix}"
        run_meta: Dict[str, Any] = {}
        try:
            execute_menu_mode(
                all_emails=all_emails,
                progress=progress,
                base_email_count=base_email_count,
                shuffle_queue=shuffle_queue,
                mode_label=mode_label,
                max_workers=workers,
                require_matrix_auth=False,
                auto_confirm=args.yes,
                allow_non_id=args.allow_non_id,
                tg_mode=args.tg,
                target_votes=requested_votes,
                duration_hours=duration_hours,
                max_consecutive_fail=max(0, int(args.max_consecutive_fail)),
                run_meta=run_meta,
            )
        except Exception as exc:
            print(f"\n {RED}[!] {exc}{RESET}\n")
            sys.exit(2)
        if run_meta.get("circuit_breaker_triggered"):
            sys.exit(3)
        return

    run_boot_sequence(len(all_emails))

    while True:
        next_idx = progress.get("next_index", 0)
        total_emails = len(all_emails)
        total_votes = progress.get("total_votes_sent", 0)
        remaining = max(0, total_emails - next_idx)

        print()
        print_welcome_banner()
        print(box_sep(UI_WIDTH, GREEN))
        prog_bar = render_progress_bar(next_idx, total_emails, bar_width=30, fill_color=CYAN)
        print(box_line(f" {DIM}QUEUE PROGRESS :{RESET} {prog_bar}  ({CYAN}{next_idx}/{total_emails}{RESET})", UI_WIDTH, GREEN))
        print(box_line(f" {DIM}TOTAL SENT     :{RESET} {BOLD}{GREEN}{total_votes} votes{RESET}   {DIM}│  REMAINING :{RESET} {BOLD}{YELLOW}{remaining} emails{RESET}", UI_WIDTH, GREEN))
        if next_idx < total_emails:
            print(box_line(f" {DIM}NEXT TARGET    :{RESET} {WHITE}Baris {next_idx + 2}{RESET} -> {CYAN}{all_emails[next_idx]}{RESET}", UI_WIDTH, GREEN))
        else:
            print(box_line(f" {DIM}NEXT TARGET    :{RESET} {BOLD}{YELLOW}ALL EMAILS EXHAUSTED (HABIS){RESET}", UI_WIDTH, GREEN))

        print(box_sep(UI_WIDTH, GREEN))
        print(box_line(f" {BOLD}{WHITE}SELECT EXECUTION VECTOR:{RESET}", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{GREEN}▸{RESET} {WHITE}[1] 10x   BURST VECTOR{RESET}  {DIM}│{RESET} {CYAN}10 threads{RESET}  {DIM}│{RESET}  1 base email  (10 votes)", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{GREEN}▸{RESET} {WHITE}[2] 100x  STORM VECTOR{RESET}  {DIM}│{RESET} {CYAN}10 threads{RESET}  {DIM}│{RESET} 10 base emails (100 votes)", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{RED}▸{RESET} {YELLOW}[3] 1000x OVERDRIVE{RESET}     {DIM}│{RESET} {RED}25 threads{RESET}  {DIM}│{RESET} 100 base emails {RED}[MATRIX AUTH]{RESET}", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{CYAN}▸{RESET} {WHITE}[4] CUSTOM VECTOR{RESET}       {DIM}│{RESET} {YELLOW}1-10.000{RESET}    {DIM}│{RESET} Durasi 0 (burst) / 1-5 jam", UI_WIDTH, GREEN))
        print(box_line(f"  {DIM}▸ [0] EXIT TERMINAL{RESET}", UI_WIDTH, GREEN))
        print(box_bottom(UI_WIDTH, GREEN))

        choice = input(f" {BOLD}{GREEN}root@Ade7asli:~#{RESET} ").strip()

        if choice == "1":
            progress = execute_menu_mode(
                all_emails=all_emails,
                progress=progress,
                base_email_count=1,
                shuffle_queue=False,
                mode_label="10x Vote",
                max_workers=10,
                require_matrix_auth=False
            )
        elif choice == "2":
            progress = execute_menu_mode(
                all_emails=all_emails,
                progress=progress,
                base_email_count=10,
                shuffle_queue=True,
                mode_label="100x Vote",
                max_workers=10,
                require_matrix_auth=False
            )
        elif choice == "3":
            progress = execute_menu_mode(
                all_emails=all_emails,
                progress=progress,
                base_email_count=100,
                shuffle_queue=True,
                mode_label="1000x Vote [HEAVY]",
                max_workers=25,
                require_matrix_auth=True
            )
        elif choice == "4":
            raw_count = input(f" {CYAN}[CUSTOM]{RESET} Masukkan jumlah vote (1-{MAX_CUSTOM_VOTES}, atau 'batal'): ").strip().lower()
            if raw_count in ("", "batal", "0"):
                continue
            try:
                custom_votes = int(raw_count.replace(".", "").replace(",", ""))
            except ValueError:
                print(f"\n {RED}[!] Jumlah vote tidak valid.{RESET}\n")
                continue
            if custom_votes < 1 or custom_votes > MAX_CUSTOM_VOTES:
                print(f"\n {RED}[!] Jumlah vote harus 1 sampai {MAX_CUSTOM_VOTES}.{RESET}\n")
                continue

            raw_dur = input(f" {CYAN}[CUSTOM]{RESET} Masukkan durasi jam (0=burst, atau {int(MIN_DURATION_HOURS)}-{int(MAX_DURATION_HOURS)} jam, atau 'batal'): ").strip().lower()
            if raw_dur in ("", "batal"):
                continue
            try:
                custom_hours = float(raw_dur.replace(",", "."))
            except ValueError:
                print(f"\n {RED}[!] Durasi jam tidak valid.{RESET}\n")
                continue
            if custom_hours < 0 or (custom_hours > 0 and (custom_hours < MIN_DURATION_HOURS or custom_hours > MAX_DURATION_HOURS)):
                print(f"\n {RED}[!] Durasi harus 0 (burst) atau {int(MIN_DURATION_HOURS)}-{int(MAX_DURATION_HOURS)} jam.{RESET}\n")
                continue

            custom_bases = math.ceil(custom_votes / VARIANTS_PER_EMAIL)
            custom_workers = compute_workers_for_run(custom_votes, custom_hours)
            dur_tag = f" ({format_duration_hours(custom_hours)})" if custom_hours > 0 else " (Burst)"
            progress = execute_menu_mode(
                all_emails=all_emails,
                progress=progress,
                base_email_count=custom_bases,
                shuffle_queue=custom_bases > 1,
                mode_label=f"{custom_votes}x Custom{dur_tag}",
                max_workers=custom_workers,
                require_matrix_auth=False,
                target_votes=custom_votes,
                duration_hours=custom_hours,
            )
        elif choice == "0":
            print(f"\n {CYAN}[*] Session terminated. Goodbye Ade7asli.{RESET}\n")
            break
        else:
            print(f"\n {RED}[!] Pilihan tidak valid. Ketik 1, 2, 3, 4, atau 0.{RESET}\n")


if __name__ == "__main__":
    main()
