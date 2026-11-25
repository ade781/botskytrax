"""
ADE7-OPS Dedicated UI Demo (100% Offline / Simulated)
Menampilkan seluruh alur UI & animasi tanpa mengirim request HTTP nyata
dan tanpa mengubah progress.json maupun email.json.

Penggunaan:
  python trax/demo_ui.py          -> Mode interaktif (pilih 1, 2, 3, D=Auto Demo, 0=Exit)
  python trax/demo_ui.py --auto   -> Langsung menjalankan Auto-Demo Opsi 3 + Validasi 4 Opsi
"""

import argparse
import os
import random
import re
import sys
import time
from datetime import datetime
from typing import Dict, List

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
except Exception:
    winsound = None  # type: ignore

GREEN = "\033[92m"
CYAN = "\033[96m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
WHITE = "\033[97m"
DIM = "\033[90m"
BOLD = "\033[1m"
RESET = "\033[0m"

C_CYAN = Fore.LIGHTCYAN_EX + Style.BRIGHT
C_MAG = Fore.LIGHTMAGENTA_EX + Style.BRIGHT
C_GREEN = Fore.LIGHTGREEN_EX + Style.BRIGHT
C_YEL = Fore.LIGHTYELLOW_EX + Style.BRIGHT
C_RED = Fore.LIGHTRED_EX + Style.BRIGHT
C_DIM = Fore.LIGHTBLACK_EX
C_WHITE = Fore.WHITE + Style.BRIGHT
C_RST = Style.RESET_ALL

C_GRAY = Fore.LIGHTBLACK_EX
C_AMBER = Style.BRIGHT + Fore.YELLOW
C_RESET = Style.RESET_ALL

UI_WIDTH = 80
INNER_WIDTH = UI_WIDTH - 2
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
BRAILLE_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
GLITCH_CHARS = "!@#$%^&*░▒▓█<>/\\[]{}01ABCDEF"


def beep(freq: int = 880, duration_ms: int = 45, enabled: bool = True) -> None:
    if not enabled or winsound is None:
        return
    try:
        winsound.Beep(freq, duration_ms)
    except Exception:
        pass


def clear_screen() -> None:
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def now_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def pad_right(text: str, width: int) -> str:
    vis_len = len(strip_ansi(text))
    if vis_len >= width:
        return text
    return text + (" " * (width - vis_len))


def center_text(text: str, width: int) -> str:
    vis_len = len(strip_ansi(text))
    if vis_len >= width:
        return text
    left_pad = (width - vis_len) // 2
    right_pad = width - vis_len - left_pad
    return (" " * left_pad) + text + (" " * right_pad)


def pad_line(text: str, width: int = INNER_WIDTH, align: str = "left") -> str:
    if align == "center":
        return center_text(text, width)
    return pad_right(text, width)


def box_top(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╔{'═' * (width - 2)}╗{RESET}"


def box_sep(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╠{'═' * (width - 2)}╣{RESET}"


def box_thin_sep(width: int = UI_WIDTH, color: str = DIM) -> str:
    return f"{color}╟{'─' * (width - 2)}╢{RESET}"


def box_bottom(width: int = UI_WIDTH, color: str = GREEN) -> str:
    return f"{color}╚{'═' * (width - 2)}╝{RESET}"


def box_line(text: str = "", width: int = UI_WIDTH, color: str = GREEN, align: str = "left") -> str:
    inner = pad_line(text, width - 2, align=align)
    return f"{color}║{RESET}{inner}{color}║{RESET}"


def render_progress_bar(current: int, total: int, bar_width: int = 32, fill_color: str = GREEN) -> str:
    ratio = (current / total) if total > 0 else 0.0
    ratio = max(0.0, min(1.0, ratio))
    filled = int(round(ratio * bar_width))
    empty = bar_width - filled
    pct = int(ratio * 100)
    return f"{fill_color}[{'█' * filled}{'░' * empty}]{RESET} {pct:3d}%"


def v2_box_top(border_color: str = C_CYAN, tag: str = "") -> str:
    if tag:
        label = f"[ {tag} ]"
        rem = max(0, UI_WIDTH - 4 - len(label))
        return f"{border_color}╔═{C_YEL}{label}{border_color}{'═' * rem}╗{C_RST}"
    return f"{border_color}╔{'═' * INNER_WIDTH}╗{C_RST}"


def v2_box_sep(border_color: str = C_CYAN, tag: str = "") -> str:
    if tag:
        label = f"[ {tag} ]"
        rem = max(0, UI_WIDTH - 4 - len(label))
        return f"{border_color}╠═{C_MAG}{label}{border_color}{'═' * rem}╣{C_RST}"
    return f"{border_color}╠{'═' * INNER_WIDTH}╣{C_RST}"


def v2_box_bottom(border_color: str = C_CYAN) -> str:
    return f"{border_color}╚{'═' * INNER_WIDTH}╝{C_RST}"


def v2_box_row(content: str, border_color: str = C_CYAN, align: str = "left") -> str:
    inner = pad_line(content, INNER_WIDTH, align=align)
    return f"{border_color}║{C_RST}{inner}{border_color}║{C_RST}"


def hud_tag_row(left_tag: str, right_tag: str, color: str = C_CYAN) -> str:
    left = f"[{left_tag}]"
    right = f"[{right_tag}]"
    gap = max(1, UI_WIDTH - len(left) - len(right))
    return f"{color}{left}{' ' * gap}{right}{C_RST}"


def v2_progress_bar(ratio: float, width: int = 32, fill_color: str = C_GREEN) -> str:
    ratio = max(0.0, min(1.0, ratio))
    filled = int(round(ratio * width))
    empty = width - filled
    return f"{fill_color}{'█' * filled}{C_DIM}{'░' * empty}{C_RST}"


def v3_box_top(border_color: str = C_GRAY) -> str:
    return f"{border_color}┌{'─' * INNER_WIDTH}┐{C_RESET}"


def v3_box_sep(border_color: str = C_GRAY) -> str:
    return f"{border_color}├{'─' * INNER_WIDTH}┤{C_RESET}"


def v3_box_bottom(border_color: str = C_GRAY) -> str:
    return f"{border_color}└{'─' * INNER_WIDTH}┘{C_RESET}"


def v3_box_row(content: str = "", border_color: str = C_GRAY, align: str = "left") -> str:
    inner = pad_line(content, UI_WIDTH - 4, align=align)
    return f"{border_color}│ {C_RESET}{inner}{border_color} │{C_RESET}"


def run_boot_sequence(total_emails: int, speed: float = 1.0) -> None:
    """Intro boot sequence 6.5 detik (4.50s standar + 2.00s multi-line matrix HUD)."""
    clear_screen()
    print(hud_tag_row("NEON_BREACH v3.0", "DEMO::SANDBOX", C_CYAN))
    print(v2_box_top(C_CYAN, "HUD::NEURAL_LINK"))
    print(v2_box_row(f"{C_MAG}CYBERDECK KERNEL{C_RST} :: {C_YEL}BLACK-ICE BYPASS PROTOCOL [DEMO]{C_RST}", C_CYAN, align="center"))
    print(v2_box_bottom(C_CYAN))

    # Phase 1 (1.50s): Cyberdeck boot sweep animation (30 * 0.05s)
    init_frames = 30
    for idx in range(init_frames + 1):
        ratio = idx / init_frames
        pct = int(ratio * 100)
        spin = BRAILLE_FRAMES[idx % len(BRAILLE_FRAMES)]
        bar = v2_progress_bar(ratio, width=28, fill_color=C_MAG if idx < init_frames else C_GREEN)
        sys.stdout.write(f"\r  {C_CYAN}[{spin}] BOOT_SEQUENCE{C_RST} [{bar}] {C_YEL}{pct:>3}%{C_RST}")
        sys.stdout.flush()
        if idx < init_frames:
            time.sleep(0.05 * speed)
    print(f"\n  {C_GREEN}[✓] KERNEL_MOUNTED :: CYBERDECK ONLINE (SIMULATED){C_RST}\n")
    beep(660, 35)

    # Phase 2 (1.50s): 4-step neural handshake (4 * 5 * 0.075s)
    steps = [
        ("NEURAL_SYNC", "Establishing cortical socket @ 9.6 Tbps", C_CYAN),
        ("ICE_PROBE", f"Indexing {total_emails} demo target nodes", C_YEL),
        ("CIPHER_HOOK", "Injecting polymorphic ghost-key [0x7F::ADE]", C_MAG),
        ("ICE_BYPASS", "Subverting sentinel lattice :: ZERO TRACE", C_GREEN),
    ]
    for code, msg, col in steps:
        for i in range(5):
            spinner = BRAILLE_FRAMES[i % len(BRAILLE_FRAMES)]
            sys.stdout.write(f"\r  {col}[{spinner}] {code:<12}{C_RST} │ {msg}...")
            sys.stdout.flush()
            time.sleep(0.075 * speed)
        sys.stdout.write(f"\r  {C_GREEN}[✓] {code:<12}{C_RST} │ {msg} {C_GREEN}[OK]{C_RST}\n")
        sys.stdout.flush()
        beep(740, 30)

    # Phase 3 (1.50s): Glitch decryption + settle (20 * 0.06s + 0.30s)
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
        time.sleep(0.06 * speed)
    print("\n")
    beep(1046, 70)
    time.sleep(0.30 * speed)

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
        time.sleep(0.10 * speed)
    print()
    beep(1180, 60)


def print_welcome_banner() -> None:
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
    print(box_line(f"{BOLD}{MAGENTA}<< ADE7-OPS DEMO :: OFFLINE SIMULATION COMMAND CENTER >>{RESET}", UI_WIDTH, GREEN, align="center"))


def run_option3_loading(speed: float = 1.0) -> None:
    print()
    print(f" {BOLD}{YELLOW}[*] ENGAGING 1000x OVERDRIVE VECTOR (25 THREADS) [DEMO]...{RESET}")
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
            time.sleep(0.07 * speed)
        sys.stdout.write(f"\r {BOLD}{GREEN}[✓] {code:<13}{RESET} │ {desc} {GREEN}[ARMED]{RESET}\n")
        sys.stdout.flush()
        beep(780, 25)

    target_key = "0xADE71000"
    hex_chars = "0123456789ABCDEF"
    total_steps = 15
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
            time.sleep(0.07 * speed)
    print(f"\n {BOLD}{GREEN}[+] 1000x MATRIX INITIALIZED :: PROCEEDING TO 4-OPTION VALIDATION{RESET}")
    beep(880, 45)


def verify_1000x_matrix_demo(auto_play: bool = False, speed: float = 1.0) -> bool:
    """Validasi 4 opsi pada Opsi 3 dengan animasi khusus per-opsi & quad-lock finale."""
    modules: Dict[str, bool] = {"CORE": False, "NET": False, "AUTH": False, "EXEC": False}
    secret_commands = {
        "root init core": "CORE",
        "root sync net": "NET",
        "root auth ade7asli": "AUTH",
        "root exec 1000x": "EXEC",
    }
    auto_sequence = [
        "root init core",
        "root sync net",
        "root auth ade7asli",
        "root exec 1000x",
    ]
    hidden_abort_commands = {"root exit", "root abort", "batal"}

    def fmt_status(name: str, desc: str, is_ready: bool) -> str:
        state = f"{BOLD}{GREEN}[READY]{RESET}" if is_ready else f"{BOLD}{RED}[ OFF ]{RESET}"
        return f"{CYAN}{name:<4}{RESET} {DIM}({desc:<13}){RESET} : {state}"

    def verify_loading(mod_name: str, unlocked_count: int) -> None:
        """Animasi 2.5 detik yang berbeda-beda untuk tiap validasi + tampilan khusus setelah selesai."""
        steps = 25
        frame_delay = (2.5 / steps) * speed  # Tepat 2.5 detik (normal speed)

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

    def run_4_option_validation_finale() -> None:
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
            time.sleep(0.06 * speed)
        print()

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
            time.sleep(0.045 * speed)
        print()

        for count in ["3", "2", "1"]:
            sys.stdout.write(f"\r {BOLD}{RED}[!] OVERDRIVE IGNITION IN {count}...{RESET}   ")
            sys.stdout.flush()
            beep(650 + (4 - int(count)) * 120, 40)
            time.sleep(0.22 * speed)
        sys.stdout.write(f"\r {BOLD}{GREEN}[⚡] OVERDRIVE IGNITION :: FULL MATRIX LOCKED!{RESET}\n")
        sys.stdout.flush()
        beep(1180, 80)

    auto_idx = 0
    while not all(modules.values()):
        print()
        print(box_top(UI_WIDTH, YELLOW))
        print(box_line(f"{BOLD}{RED}[!] 1000X HEAVY LAUNCH MATRIX :: ROOT AUTHORIZATION REQUIRED{RESET}", UI_WIDTH, YELLOW, align="center"))
        print(box_sep(UI_WIDTH, YELLOW))
        row1 = f" {fmt_status('CORE', 'Thread Pool', modules['CORE'])}   │   {fmt_status('NET', 'TLS Socket', modules['NET'])}"
        row2 = f" {fmt_status('AUTH', 'Root Key', modules['AUTH'])}   │   {fmt_status('EXEC', '1000x Bus', modules['EXEC'])}"
        print(box_line(row1, UI_WIDTH, YELLOW))
        print(box_line(row2, UI_WIDTH, YELLOW))
        print(box_thin_sep(UI_WIDTH, YELLOW))
        print(box_line(f" {DIM}HINTS: root init core │ root sync net │ root auth ade7asli │ root exec 1000x{RESET}", UI_WIDTH, YELLOW))
        print(box_bottom(UI_WIDTH, YELLOW))

        if auto_play:
            cmd = auto_sequence[auto_idx]
            auto_idx += 1
            sys.stdout.write(f" {BOLD}{GREEN}root@Ade7asli:~#{RESET} ")
            sys.stdout.flush()
            for ch in cmd:
                sys.stdout.write(ch)
                sys.stdout.flush()
                time.sleep(0.025 * speed)
            print()
        else:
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


def run_preflight_and_loading(mode_label: str, speed: float = 1.0) -> None:
    print()
    print(hud_tag_row("PRE-FLIGHT", f"MODE::{mode_label.upper().replace(' ', '_')}", C_CYAN))
    print(v2_box_top(C_CYAN, "ROUTING & PROXY HOP TRACE"))
    hops = [
        ("LOCAL", "127.0.0.1:9050", "Neural Deck Origin", "0.4ms"),
        ("SG-RELAY", "103.21.244.8", "Singapore Dark-Fiber", "14.2ms"),
        ("EU-NODE", "185.220.101.4", "Zurich Onion Exit", "38.7ms"),
        ("TARGET", "198.51.100.77", "Vault Gateway [DEMO]", "51.9ms"),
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

    steps = 12
    for step in range(steps + 1):
        ratio = step / steps
        pct = int(ratio * 100)
        spin = BRAILLE_FRAMES[step % len(BRAILLE_FRAMES)]
        bar = v2_progress_bar(ratio, width=32, fill_color=C_CYAN if step < steps else C_GREEN)
        sys.stdout.write(f"\r  {C_CYAN}[{spin}] ARMING PAYLOAD{C_RST} [{bar}] {C_YEL}{pct:>3}%{C_RST}")
        sys.stdout.flush()
        if step < steps:
            time.sleep(0.06 * speed)
    print(f"\n  {C_GREEN}[✓] TUNNEL LOCKED :: STREAMING SIMULATED PACKETS{C_RST}\n")
    beep(1000, 50)


def run_simulated_stream(mode_label: str, total_votes: int, max_workers: int, speed: float = 1.0) -> None:
    print(v3_box_top(C_GRAY))
    print(v3_box_row(
        f"{C_RED}[DEMO STREAM]{C_RESET} {C_WHITE}{mode_label.upper()}{C_RESET}  {C_GRAY}//  {total_votes} SIMULATED VOTES ({max_workers} THREADS){C_RESET}",
        C_GRAY,
        align="center"
    ))
    print(v3_box_bottom(C_GRAY))

    sample_count = min(10, total_votes)
    start_ts = time.time()
    for idx in range(1, sample_count + 1):
        lat = random.randint(42, 165)
        fake_email = f"ade7.demo.{random.randint(10, 99)}+{idx}@example.test"
        print(f" {C_GREEN}[OK]{C_RESET} [{idx:03d}/{total_votes:03d}] {C_WHITE}{fake_email:<34}{C_RESET} {C_GRAY}│ HTTP 200 │ {lat}ms{C_RESET}")
        time.sleep(0.07 * speed)
    elapsed = max(0.1, time.time() - start_ts)
    speed_rate = round(total_votes / (elapsed * 4), 2)

    print()
    print(v3_box_top(C_AMBER))
    print(v3_box_row(f"{C_AMBER}AFTER-ACTION REPORT (DEMO){C_RESET}  {C_GRAY}//  {C_WHITE}{mode_label.upper()}{C_RESET}", C_AMBER, align="center"))
    print(v3_box_sep(C_AMBER))
    print(v3_box_row(f"  {C_GRAY}MISSION STATUS :{C_RESET} {C_AMBER}DEMO OBJECTIVE SECURED (NO REAL REQUESTS){C_RESET}", C_AMBER))
    print(v3_box_row(f"  {C_GRAY}OPERATOR       :{C_RESET} {C_WHITE}ADE7ASLI{C_RESET}  {C_GRAY}(CLEARANCE: LEVEL-5){C_RESET}", C_AMBER))
    print(v3_box_row(f"  {C_GRAY}PACKETS LOGGED :{C_RESET} {C_WHITE}{total_votes:03d}/{total_votes:03d}{C_RESET}  {C_GRAY}(GAGAL: 0){C_RESET}", C_AMBER))
    print(v3_box_row(f"  {C_GRAY}VELOCITY       :{C_RESET} {C_AMBER}{speed_rate:.2f} pkt/s (sim){C_RESET}", C_AMBER))
    print(v3_box_bottom(C_AMBER))
    print()
    beep(960, 100)


def execute_demo_mode(
    mode_label: str,
    total_votes: int,
    max_workers: int,
    require_matrix_auth: bool,
    auto_play: bool = False,
    speed: float = 1.0,
) -> None:
    if require_matrix_auth:
        run_option3_loading(speed=speed)
        if not verify_1000x_matrix_demo(auto_play=auto_play, speed=speed):
            return
    run_preflight_and_loading(mode_label, speed=speed)
    if auto_play:
        print(f" {BOLD}{GREEN}root@Ade7asli:~#{RESET} Eksekusi misi demo? ({GREEN}gas{RESET}/{RED}batal{RESET}): {GREEN}gas{RESET}")
        time.sleep(0.2 * speed)
    else:
        confirm = input(f"\n {BOLD}{GREEN}root@Ade7asli:~#{RESET} Eksekusi misi demo? ({GREEN}gas{RESET}/{RED}batal{RESET}): ").strip().lower()
        if confirm != "gas":
            print(f"\n {YELLOW}[BATAL] Demo dibatalkan.{RESET}\n")
            return
    run_simulated_stream(mode_label, total_votes, max_workers, speed=speed)


def main() -> None:
    parser = argparse.ArgumentParser(description="ADE7-OPS Dedicated UI Demo")
    parser.add_argument("--auto", action="store_true", help="Jalankan auto-demo Opsi 3 + Validasi 4 Opsi lalu keluar")
    parser.add_argument("--fast", action="store_true", help="Percepat animasi untuk pengujian cepat")
    args = parser.parse_args()

    speed = 0.25 if args.fast else 1.0
    demo_emails = [f"ade7.node{i:03d}@demo.local" for i in range(1, 101)]
    run_boot_sequence(len(demo_emails), speed=speed)

    if args.auto:
        print_welcome_banner()
        print(box_sep(UI_WIDTH, GREEN))
        print(box_line(f" {BOLD}{CYAN}[AUTO-DEMO]{RESET} {WHITE}Menjalankan simulasi Opsi 3 (1000x Overdrive + 4-Opsi Validasi){RESET}", UI_WIDTH, GREEN))
        print(box_bottom(UI_WIDTH, GREEN))
        execute_demo_mode("1000x Vote [DEMO]", 1000, 25, require_matrix_auth=True, auto_play=True, speed=speed)
        return

    sent_votes = 0
    while True:
        print()
        print_welcome_banner()
        print(box_sep(UI_WIDTH, GREEN))
        prog_bar = render_progress_bar(min(sent_votes // 10, 100), 100, bar_width=30, fill_color=CYAN)
        print(box_line(f" {DIM}DEMO PROGRESS  :{RESET} {prog_bar}", UI_WIDTH, GREEN))
        print(box_line(f" {DIM}SIMULATED SENT :{RESET} {BOLD}{GREEN}{sent_votes} votes{RESET}   {DIM}│  MODE :{RESET} {BOLD}{YELLOW}SANDBOX (NO REAL HTTP){RESET}", UI_WIDTH, GREEN))
        print(box_sep(UI_WIDTH, GREEN))
        print(box_line(f" {BOLD}{WHITE}SELECT DEMO VECTOR:{RESET}", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{GREEN}▸{RESET} {WHITE}10x   BURST VECTOR{RESET}  {DIM}│{RESET} {CYAN}10 threads{RESET}  {DIM}│{RESET}  10 simulated votes", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{GREEN}▸{RESET} {WHITE}100x  STORM VECTOR{RESET}  {DIM}│{RESET} {CYAN}10 threads{RESET}  {DIM}│{RESET} 100 simulated votes", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{RED}▸{RESET} {YELLOW}1000x OVERDRIVE{RESET}     {DIM}│{RESET} {RED}25 threads{RESET}  {DIM}│{RESET} 1000 votes {RED}[4-OPSI MATRIX]{RESET}", UI_WIDTH, GREEN))
        print(box_line(f"  {BOLD}{CYAN}▸{RESET} {CYAN}AUTO-PLAY OPSI 3{RESET}    {DIM}│{RESET} {WHITE}Otomatis demo validasi 4 opsi + animasi{RESET}", UI_WIDTH, GREEN))
        print(box_line(f"  {DIM}▸ EXIT DEMO{RESET}", UI_WIDTH, GREEN))
        print(box_bottom(UI_WIDTH, GREEN))

        choice = input(f" {BOLD}{GREEN}root@Ade7asli:~#{RESET} ").strip().lower()
        if choice == "1":
            execute_demo_mode("10x Vote [DEMO]", 10, 10, False, auto_play=False, speed=speed)
            sent_votes += 10
        elif choice == "2":
            execute_demo_mode("100x Vote [DEMO]", 100, 10, False, auto_play=False, speed=speed)
            sent_votes += 100
        elif choice == "3":
            execute_demo_mode("1000x Vote [DEMO]", 1000, 25, True, auto_play=False, speed=speed)
            sent_votes += 1000
        elif choice == "d":
            execute_demo_mode("1000x Vote [AUTO-DEMO]", 1000, 25, True, auto_play=True, speed=speed)
            sent_votes += 1000
        elif choice == "0":
            print(f"\n {CYAN}[*] Demo session terminated. Goodbye Ade7asli.{RESET}\n")
            break
        else:
            print(f"\n {RED}[!] Perintah tidak dikenal.{RESET}\n")


if __name__ == "__main__":
    main()
