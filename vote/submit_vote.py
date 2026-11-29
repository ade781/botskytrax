"""
Script Pengujian Upload Bukti ke SkyVote (https://vote.yia.co.id/)
Target pengujian default: 'Booster 1' menggunakan gambar dari folder vote/screenshoot/
"""

from datetime import datetime
import argparse
import concurrent.futures
import io
import mimetypes
import os
import random
import sys
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
import requests
from requests.adapters import HTTPAdapter

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from proxy_guard import apply_proxy_to_session, verify_indonesian_ip

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# ==========================================================
# KONFIGURASI SKRIP PENGUJIAN SKYVOTE
# ==========================================================
SUPABASE_URL = "https://jslxlhxpwecrxjprhisx.supabase.co"
SUPABASE_ANON_KEY = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImpzbHhsaHhwd2VjcnhqcHJoaXN4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODY1ODY1MzIsImV4cCI6MjEwMjE2MjUzMn0."
    "UDL98uwq_ltqP2NaXqUYrjL16ZC60J5aZ9ko5t4pu1U"
)
STORAGE_BUCKET = "survey-bukti"

TARGET_NAMA = "Booster 1"
BOOSTER_SEQUENCE = [f"Booster {i}" for i in range(1, 11)]
STAKEHOLDER_DAILY_LIMIT = 1000
SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshot")
MAX_IMAGE_DIMENSION = 1280
JPEG_QUALITY = 50
MAX_WORKERS = 10               # Pengiriman paralel (10 jalur)


_THREAD_LOCAL = threading.local()
_SESSIONS_LOCK = threading.Lock()
_ACTIVE_SESSIONS: List[requests.Session] = []


def get_http_session(pool_maxsize: int = 32) -> requests.Session:
    """Return a thread-local requests.Session with persistent HTTPS connection pooling."""
    session = getattr(_THREAD_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        apply_proxy_to_session(session)
        adapter = HTTPAdapter(pool_connections=pool_maxsize, pool_maxsize=pool_maxsize)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({
            "apikey": SUPABASE_ANON_KEY,
            "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
        })
        _THREAD_LOCAL.session = session
        with _SESSIONS_LOCK:
            _ACTIVE_SESSIONS.append(session)
    return session


def get_supabase_headers(content_type: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def fetch_target_employee(nama: str = TARGET_NAMA) -> Dict[str, Any]:
    """Mengambil data pegawai target (misal: Booster 1) dari API SkyVote."""
    url = f"{SUPABASE_URL}/rest/v1/employees"
    params = {"select": "*", "nama": f"eq.{nama}", "is_active": "eq.true"}
    res = get_http_session().get(url, params=params, timeout=15)
    res.raise_for_status()
    data = res.json()
    if not data:
        raise ValueError(f"Pegawai '{nama}' tidak ditemukan atau tidak aktif.")
    return data[0]


def fetch_active_external_survey() -> Dict[str, Any]:
    """Mengambil survei eksternal aktif (default) dari API SkyVote."""
    url = f"{SUPABASE_URL}/rest/v1/surveys"
    params = {"select": "*", "status": "eq.Aktif", "tipe": "eq.Eksternal"}
    res = get_http_session().get(url, params=params, timeout=15)
    res.raise_for_status()
    data = res.json()
    if not data:
        raise ValueError("Tidak ada survei eksternal yang sedang aktif.")
    # Prioritaskan is_default=True jika ada
    for item in data:
        if item.get("is_default"):
            return item
    return data[0]


class QuotaFullError(RuntimeError):
    """Dilempar khusus ketika kuota harian pegawai sudah penuh (bukan error jaringan/server)."""


def fetch_employee_day_count(survey_id: int, nama: str, tanggal: str) -> int:
    """Ambil jumlah pengisian harian pegawai dari RPC employee_submission_count."""
    url = f"{SUPABASE_URL}/rest/v1/rpc/employee_submission_count"
    res = get_http_session().post(
        url,
        json={"p_survey_id": survey_id, "p_nama": nama, "p_tanggal": tanggal},
        timeout=15,
    )
    res.raise_for_status()
    return int(res.json() or 0)


def fetch_employee_day_limit(employee: Dict[str, Any], survey: Dict[str, Any], tanggal: str) -> int:
    """Menentukan batas kuota harian efektif (Stakeholder=1000, lainnya max_pengisian/RPC)."""
    if (employee.get("jenis_pegawai") or "").strip() == "Stakeholder":
        return STAKEHOLDER_DAILY_LIMIT
    url = f"{SUPABASE_URL}/rest/v1/rpc/employee_day_limit"
    res = get_http_session().post(
        url,
        json={"p_survey_id": survey["id"], "p_nama": employee["nama"], "p_tanggal": tanggal},
        timeout=15,
    )
    res.raise_for_status()
    rpc_limit = res.json()
    base_limit = int(survey.get("max_pengisian") or 1)
    return max(base_limit, int(rpc_limit)) if isinstance(rpc_limit, (int, float)) else base_limit


def get_booster_candidates(start_nama: str, auto_switch: bool = True) -> List[str]:
    """Menghasilkan daftar kandidat target (misal Booster 1 -> Booster 2 -> ... -> Booster 10)."""
    if not auto_switch:
        return [start_nama]
    if start_nama in BOOSTER_SEQUENCE:
        idx = BOOSTER_SEQUENCE.index(start_nama)
        return BOOSTER_SEQUENCE[idx:]
    return [start_nama]


def resolve_available_target(
    start_nama: str,
    survey: Dict[str, Any],
    tanggal: str,
    auto_switch: bool = True,
) -> tuple[Dict[str, Any], int, int]:
    """Mencari target yang kuotanya belum penuh; pindah ke Booster berikutnya hanya jika penuh."""
    candidates = get_booster_candidates(start_nama, auto_switch=auto_switch)
    for nama in candidates:
        emp = fetch_target_employee(nama)
        count = fetch_employee_day_count(survey["id"], emp["nama"], tanggal)
        limit = fetch_employee_day_limit(emp, survey, tanggal)
        if count < limit:
            return emp, count, limit
        print(f"[KUOTA PENUH] {emp['nama']}: {count}/{limit} -> pindah ke target berikutnya...")
    raise QuotaFullError(f"Kuota penuh untuk semua target ({', '.join(candidates)}).")


def list_screenshots(folder: str = SCREENSHOT_DIR) -> List[str]:
    """Mengambil daftar file gambar (.jpg, .jpeg, .png) dari folder screenshot secara urut."""
    if not os.path.exists(folder):
        return []
    valid_ext = (".jpg", ".jpeg", ".png")

    def sort_key(name: str):
        base = os.path.splitext(name)[0]
        return (0, int(base)) if base.isdigit() else (1, name.lower())

    files = [
        os.path.join(folder, f)
        for f in sorted(os.listdir(folder), key=sort_key)
        if f.lower().endswith(valid_ext)
    ]
    return files


_IMAGE_CACHE: Dict[str, tuple[bytes, str, str]] = {}
_CACHE_LOCK = threading.Lock()


def prepare_image_bytes(filepath: str) -> tuple[bytes, str, str]:
    """
    Membaca dan mengompres gambar sesuai aturan frontend SkyVote (max 1280px, quality 65%).
    Hasil kompresi disimpan di RAM cache agar tidak mengulang kompresi CPU saat 1000x upload.
    """
    with _CACHE_LOCK:
        if filepath in _IMAGE_CACHE:
            return _IMAGE_CACHE[filepath]

    filename = os.path.basename(filepath)
    mime_type, _ = mimetypes.guess_type(filepath)
    mime_type = mime_type or "image/jpeg"

    if HAS_PIL and mime_type in ("image/jpeg", "image/png"):
        with Image.open(filepath) as img:
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            base_name = os.path.splitext(filename)[0] + ".jpg"
            result = (buf.getvalue(), "image/jpeg", base_name)
    else:
        with open(filepath, "rb") as f:
            result = (f.read(), mime_type, filename)

    with _CACHE_LOCK:
        _IMAGE_CACHE[filepath] = result
    return result


def prewarm_image_cache(filepaths: List[str], max_workers: int = 4) -> None:
    """Pre-compress all unique screenshots in parallel into RAM cache before upload starts."""
    uncached = [fp for fp in dict.fromkeys(filepaths) if fp not in _IMAGE_CACHE]
    if not uncached:
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(uncached))) as ex:
        list(ex.map(prepare_image_bytes, uncached))


def upload_bukti_to_storage(
    survey_id: int,
    filepath: str,
    suffix: str = "",
    session: Optional[requests.Session] = None,
) -> str:
    """Mengunggah 1 file screenshot ke Supabase Storage bucket 'survey-bukti'."""
    img_bytes, content_type, clean_name = prepare_image_bytes(filepath)
    timestamp_ms = int(time.time() * 1000)
    unique_tag = uuid.uuid4().hex[:4]
    object_path = f"{survey_id}/{timestamp_ms}-{unique_tag}{suffix}-{clean_name}"

    upload_url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{object_path}"
    http = session or get_http_session()
    headers = {"Content-Type": content_type, "x-upsert": "false"}

    res = http.post(upload_url, headers=headers, data=img_bytes, timeout=20)
    if res.status_code not in (200, 201):
        raise RuntimeError(f"Gagal upload storage ({res.status_code}): {res.text}")

    return object_path


def submit_vote_bukti(
    employee: Dict[str, Any],
    survey: Dict[str, Any],
    file1_path: str,
    file2_path: Optional[str] = None,
    tanggal: Optional[str] = None,
    session: Optional[requests.Session] = None,
) -> Dict[str, Any]:
    """Upload bukti screenshot lalu simpan record submission ke tabel 'submissions'."""
    survey_id = survey["id"]
    tgl = tanggal or datetime.now().strftime("%Y-%m-%d")
    http = session or get_http_session()

    uploaded_1 = upload_bukti_to_storage(survey_id, file1_path, session=http)
    uploaded_2 = ""
    if file2_path:
        try:
            uploaded_2 = upload_bukti_to_storage(survey_id, file2_path, suffix="-2", session=http)
        except Exception:
            # Rollback file 1 jika file 2 gagal
            del_url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{uploaded_1}"
            http.delete(del_url, timeout=10)
            raise

    payload = {
        "nama": employee["nama"],
        "tanggal": tgl,
        "survey_id": survey_id,
        "jenis_pegawai": employee.get("jenis_pegawai", ""),
        "departemen": employee.get("unit_kerja", ""),
        "file_bukti": uploaded_1,
        "file_bukti_2": uploaded_2,
    }

    insert_url = f"{SUPABASE_URL}/rest/v1/submissions"
    # Wajib return=minimal karena role anon hanya punya izin INSERT, bukan SELECT (RLS)
    headers = {"Content-Type": "application/json", "Prefer": "return=minimal"}

    res = http.post(insert_url, headers=headers, json=payload, timeout=15)
    if res.status_code not in (200, 201, 204):
        # Rollback file di storage jika insert gagal
        to_remove = [p for p in (uploaded_1, uploaded_2) if p]
        for p in to_remove:
            http.delete(
                f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{p}",
                timeout=10
            )
        err_lower = res.text.lower()
        if res.status_code in (400, 403, 409) and any(
            kw in err_lower for kw in ("penuh", "kuota", "limit", "maksimal", "melebihi")
        ):
            raise QuotaFullError(f"Kuota target penuh ({res.status_code}): {res.text}")
        raise RuntimeError(f"Gagal insert submission ({res.status_code}): {res.text}")

    return {
        "success": True,
        "nama": employee["nama"],
        "tanggal": tgl,
        "file_bukti": uploaded_1,
        "file_bukti_2": uploaded_2,
        "response": res.json() if res.text.strip() else {"status": "inserted"},
    }


def build_randomized_screenshot_queue(screenshots: List[str], count: int) -> List[str]:
    """
    Membuat antrean sebanyak `count` gambar secara acak dari daftar `screenshots`.
    Mengacak per siklus penuh agar distribusi penggunaan gambar merata dan tidak monoton.
    """
    queue: List[str] = []
    while len(queue) < count:
        pool = screenshots.copy()
        random.shuffle(pool)
        queue.extend(pool)
    return queue[:count]


def run_vote_batch(
    target_nama: str,
    survey: Dict[str, Any],
    screenshots: List[str],
    target_count: int,
    workers: int,
    allow_non_id: bool = False,
    auto_switch: bool = True,
) -> Dict[str, int]:
    """Jalankan batch upload & submit SkyVote dengan IP Guard dan auto-switch saat kuota penuh."""
    ip_info = verify_indonesian_ip(allow_non_id=allow_non_id)
    print(f"[IP GUARD] OK -> {ip_info.get('ip')} ({ip_info.get('country')} - {ip_info.get('city')})")

    tgl = datetime.now().strftime("%Y-%m-%d")
    selected_files = build_randomized_screenshot_queue(screenshots, target_count)
    prewarm_image_cache(selected_files)

    start_time = time.time()
    sukses = 0
    gagal = 0
    done_count = 0
    file_cursor = 0
    current_target = target_nama

    while file_cursor < target_count:
        employee, current_count, daily_limit = resolve_available_target(
            current_target, survey, tgl, auto_switch=auto_switch
        )
        current_target = employee["nama"]
        remaining_quota = max(0, daily_limit - current_count)
        remaining_needed = target_count - file_cursor
        chunk_size = min(remaining_needed, remaining_quota)
        chunk_files = selected_files[file_cursor: file_cursor + chunk_size]
        file_cursor += chunk_size

        print("-" * 42)
        print(f" Target  : {current_target} (Kuota: {current_count}/{daily_limit}, Sisa: {remaining_quota})")
        print(f" Mengirim {len(chunk_files)} bukti ({workers} jalur)...")
        print("-" * 42)

        lock = threading.Lock()
        hit_quota_full = False

        def worker(filepath: str):
            nonlocal sukses, gagal, done_count, hit_quota_full
            fname = os.path.basename(filepath)
            try:
                res = submit_vote_bukti(
                    employee=employee,
                    survey=survey,
                    file1_path=filepath,
                    tanggal=tgl,
                    session=get_http_session(pool_maxsize=max(32, workers)),
                )
                with lock:
                    done_count += 1
                    sukses += 1
                    print(f"[{done_count}/{target_count}] OK ({current_target}) | {fname}")
                    print(f"       -> {res['file_bukti']}")
            except QuotaFullError as qe:
                with lock:
                    done_count += 1
                    gagal += 1
                    hit_quota_full = True
                    print(f"[{done_count}/{target_count}] PENUH ({current_target}) | {fname}")
                    print(f"       -> {qe}")
            except Exception as e:
                with lock:
                    done_count += 1
                    gagal += 1
                    print(f"[{done_count}/{target_count}] GAGAL ({current_target}) | {fname}")
                    print(f"       -> {e}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(worker, fp) for fp in chunk_files]
            concurrent.futures.wait(futures)

        if file_cursor < target_count or hit_quota_full:
            if not auto_switch:
                break
            next_candidates = get_booster_candidates(current_target, auto_switch=True)
            if len(next_candidates) > 1:
                current_target = next_candidates[1]
            else:
                break

    durasi = round(time.time() - start_time, 2)
    print("=" * 42)
    print(f" Selesai  : {durasi} detik")
    print(f" Berhasil : {sukses}/{target_count}")
    print(f" Gagal    : {gagal}")
    print("=" * 42 + "\n")
    return {"sukses": sukses, "gagal": gagal, "total": target_count}


def main():
    parser = argparse.ArgumentParser(description="SkyVote Submitter")
    parser.add_argument("--count", type=int, choices=[10, 100, 1000], help="Jumlah vote non-interaktif (10/100/1000)")
    parser.add_argument("--target", type=str, default=TARGET_NAMA, help="Nama target awal (default: Booster 1)")
    parser.add_argument("--no-auto-switch", action="store_true", help="Matikan pindah otomatis ke Booster berikutnya saat penuh")
    parser.add_argument("--yes", action="store_true", help="Lewati konfirmasi interaktif")
    parser.add_argument("--allow-non-id", action="store_true", help="Izinkan IP non-Indonesia (hanya untuk tes)")
    args = parser.parse_args()

    auto_switch = not args.no_auto_switch
    target_nama = (args.target or TARGET_NAMA).strip()

    title = f"SKYVOTE TEST SUBMITTER ({target_nama.upper()})"
    banner_width = max(42, len(title) + 6)
    print("=" * banner_width)
    print(title.center(banner_width))
    print("=" * banner_width)

    try:
        ip_info = verify_indonesian_ip(allow_non_id=args.allow_non_id)
        print(f"[IP GUARD] Terverifikasi: {ip_info.get('ip')} ({ip_info.get('country')} - {ip_info.get('city')})")
    except Exception as e:
        print(f"[!] {e}")
        sys.exit(2)

    screenshots = list_screenshots()
    if not screenshots:
        print(f"[!] Tidak ada gambar ditemukan di:\n    {SCREENSHOT_DIR}")
        sys.exit(1)

    try:
        tgl = datetime.now().strftime("%Y-%m-%d")
        survey = fetch_active_external_survey()
        employee, current_count, daily_limit = resolve_available_target(
            target_nama, survey, tgl, auto_switch=auto_switch
        )
    except Exception as e:
        print(f"[!] Gagal mengambil data awal: {e}")
        sys.exit(1)

    if args.count is not None:
        workers = 25 if args.count >= 1000 else MAX_WORKERS
        if not args.yes:
            confirm = input(f" Kirim {args.count}x Vote mulai dari {employee['nama']}? (gas/batal): ").strip().lower()
            if confirm != "gas":
                print("\n[BATAL] Pengiriman dibatalkan.\n")
                return
        run_vote_batch(
            target_nama=employee["nama"],
            survey=survey,
            screenshots=screenshots,
            target_count=args.count,
            workers=workers,
            allow_non_id=args.allow_non_id,
            auto_switch=auto_switch,
        )
        return

    while True:
        print(f" Target : {employee['nama']} ({employee.get('unit_kerja')}) [{current_count}/{daily_limit}]")
        print(f" Survei : {survey['nama']}")
        print("-" * 42)
        print(" [1] 10x Vote   (10 threads)")
        print(" [2] 100x Vote  (10 threads)")
        print(" [3] 1000x Vote (25 threads)")
        print(" [0] Keluar")
        print("=" * 42)

        choice = input(" Pilih [1/2/3/0]: ").strip()
        if choice == "0":
            print("Keluar.")
            break
        elif choice == "1":
            target_count = 10
            workers = MAX_WORKERS
        elif choice == "2":
            target_count = 100
            workers = MAX_WORKERS
        elif choice == "3":
            target_count = 1000
            workers = 25
        else:
            print("\n[!] Pilih 1, 2, 3, atau 0.\n")
            continue

        selected_files = build_randomized_screenshot_queue(screenshots, target_count)
        preview_names = ", ".join(os.path.basename(p) for p in selected_files[:5])

        print("-" * 42)
        print(f" Mode    : {target_count}x Vote (Randomize)")
        print(f" Target  : {employee['nama']}")
        print(f" Threads : {workers} jalur paralel")
        print(f" Sample  : {preview_names}, ...")
        confirm = input(" Lanjut? (gas/batal): ").strip().lower()
        if confirm != "gas":
            print("\n[BATAL] Pengiriman dibatalkan.\n")
            continue

        run_vote_batch(
            target_nama=employee["nama"],
            survey=survey,
            screenshots=screenshots,
            target_count=target_count,
            workers=workers,
            allow_non_id=args.allow_non_id,
            auto_switch=auto_switch,
        )
        employee, current_count, daily_limit = resolve_available_target(
            target_nama, survey, datetime.now().strftime("%Y-%m-%d"), auto_switch=auto_switch
        )


if __name__ == "__main__":
    main()
