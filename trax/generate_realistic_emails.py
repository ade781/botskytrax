"""
Generator 50.000 base email realistis (tanpa angka) untuk Botskytrax.
- Panjang local-part: 4-10 karakter (a-z dan opsional 1 titik di batas kata)
- 0% angka (angka acak 1-100 disisipkan dinamis oleh submit_survey.py)
- 90% @gmail.com, 10% domain realistis (yahoo, icloud, outlook, hotmail)
- 80% nama orang Indonesia (termasuk variasi ejaan, marga, panggilan, inisial), 20% global/estetik
- 10% memakai titik (.)
- 100% bebas duplikat terhadap email.json yang sudah ada, di-append tanpa mengubah urutan lama.
"""

import argparse
import json
import os
import random
import re
from typing import List, Set, Tuple

EMAIL_REGEX = re.compile(r"^[a-z]+(?:\.[a-z]+)?@[a-z0-9.-]+\.[a-z]{2,}$")

NON_GMAIL_DOMAINS = [
    ("yahoo.com", 30),
    ("yahoo.co.id", 15),
    ("icloud.com", 25),
    ("outlook.com", 18),
    ("hotmail.com", 12),
]

ID_NAMES = [
    # Nama umum & panggilan pendek Indonesia
    "adi", "agung", "agus", "ahmad", "aisyah", "akbar", "alam", "aldi", "alif",
    "alya", "amalia", "amar", "amel", "amin", "amir", "ana", "anda", "andi",
    "andra", "andre", "angga", "anggi", "ani", "anisa", "anita", "anton", "anwar",
    "april", "ara", "ardi", "ari", "arif", "arin", "arina", "aris", "arief",
    "arya", "asep", "asih", "asri", "asti", "astri", "atika", "aulia", "ayu",
    "azis", "aziz", "azka", "bagas", "bagus", "bambang", "banu", "bastian", "bayu",
    "bela", "bella", "benny", "bima", "bintang", "boby", "budi", "bunga", "cahya",
    "cahyo", "candra", "citra", "dadang", "daeng", "danang", "dani", "danu", "dara",
    "darma", "darryl", "daud", "david", "dea", "dede", "dedi", "dedy", "dela",
    "deni", "denny", "desi", "desy", "devi", "devy", "dewa", "dewi", "dhani",
    "dhea", "dhika", "diah", "dian", "diana", "dicky", "dika", "dimas", "dina",
    "dinda", "dini", "dino", "dio", "dita", "dodi", "dona", "doni", "donny",
    "dwi", "edi", "edo", "edwin", "edy", "eka", "eko", "elga", "elisa", "elma",
    "elsa", "elva", "ely", "ema", "emil", "enda", "endah", "endang", "enny",
    "era", "eri", "eric", "erik", "erika", "erin", "erna", "erwin", "esa",
    "esti", "eva", "evi", "fadil", "fadli", "fahmi", "fahri", "faiz", "fajar",
    "fani", "fanny", "farah", "farhan", "farid", "faris", "fatah", "fatimah",
    "fauzan", "fauzi", "febi", "febri", "febry", "fera", "ferdi", "feri", "ferry",
    "fika", "fikri", "fiona", "fira", "firman", "fitra", "fitri", "frans",
    "galih", "galuh", "ganda", "gani", "gebi", "genta", "gery", "ghani", "gibran",
    "gilang", "gina", "gita", "grace", "gunawan", "gusti", "habib", "hadi",
    "hafiz", "hakim", "halim", "hana", "handoko", "hani", "hanif", "hanna",
    "haris", "hari", "harto", "hary", "hasan", "hasna", "hendra", "hendri",
    "hendro", "hengky", "heni", "henny", "hera", "heri", "herman", "hero",
    "heru", "hesti", "hilda", "hilman", "huda", "husen", "husna", "ibnu",
    "ibrahim", "ica", "ichsan", "ida", "idris", "ifah", "ihsan", "ika", "ikbal",
    "ike", "ikhsan", "ilham", "ima", "imam", "iman", "imel", "ina", "indah",
    "indi", "indra", "indri", "ines", "inga", "inge", "intan", "iqbal", "ira",
    "iran", "irfan", "irma", "irvan", "irwan", "isa", "ismet", "isna", "isti",
    "ita", "ivan", "iwan", "izah", "jaka", "jamal", "jaya", "jefri", "jeni",
    "jenny", "jihan", "joko", "joni", "julia", "julian", "juli", "juna", "juned",
    "juni", "kadek", "kamal", "kamil", "karin", "karina", "karno", "kartika",
    "kasih", "kemal", "ken", "kevin", "kiki", "kiky", "komang", "kris", "krisna",
    "kurnia", "kusuma", "laila", "lala", "lana", "laras", "latif", "leni",
    "leny", "leo", "lestari", "lia", "liana", "lidia", "lila", "lili", "lilis",
    "lina", "linda", "lisa", "lola", "luki", "lukman", "lulu", "luna", "lusi",
    "luthfi", "made", "mahendra", "mahesa", "mala", "malik", "maman", "manda",
    "mardi", "maria", "marisa", "marno", "marta", "martha", "martin", "marwan",
    "maryam", "maulana", "mawar", "maya", "mega", "mei", "meilani", "melati",
    "meli", "melisa", "melly", "mery", "meta", "mia", "miftah", "mika", "mila",
    "mira", "mirna", "misbah", "mona", "monica", "mufti", "muh", "mulya",
    "mulyadi", "murni", "musa", "mutia", "mutiara", "nabila", "nada", "nadia",
    "nadine", "nadya", "nafi", "naila", "nana", "nanda", "nani", "naomi",
    "nasir", "nata", "natasha", "naufal", "nayla", "nela", "neli", "nena",
    "neneng", "neni", "nia", "nicky", "nico", "niken", "niko", "nila", "nina",
    "ninda", "nindy", "ning", "nining", "nisa", "nita", "noer", "nona", "noor",
    "nova", "novi", "novia", "novita", "nugroho", "nur", "nuri", "nurul",
    "nyoman", "oka", "oki", "okky", "okta", "oktav", "olan", "olga", "oliv",
    "omar", "opik", "ori", "oscar", "owi", "pandu", "panji", "pasha", "patra",
    "pebi", "pegy", "pita", "popi", "poppy", "prabu", "prama", "pratama",
    "prima", "puji", "puput", "puspa", "putra", "putri", "putu", "qori",
    "raden", "radit", "rafi", "rafli", "ragil", "rahma", "rahman", "rahmat",
    "rahmi", "raisa", "raja", "raka", "rama", "ramdan", "randi", "randy",
    "rangga", "rani", "ratih", "ratna", "ratu", "ravi", "rayhan", "reza",
    "rehan", "rendi", "rendra", "rendy", "reni", "renny", "reny", "resa",
    "resti", "reta", "retno", "reva", "rey", "reza", "rezky", "ria", "rian",
    "riana", "rianti", "ricky", "rico", "rida", "ridho", "ridwan", "rifai",
    "rifki", "rifqi", "rika", "riki", "riko", "rina", "rindi", "rini", "rino",
    "rio", "riri", "risma", "risna", "rista", "rita", "riva", "rival", "riyan",
    "rizal", "rizka", "rizki", "rizky", "rizqi", "rizqy", "robi", "roby",
    "rohim", "rohman", "romi", "romy", "rona", "roni", "rosa", "rosi", "rosita",
    "roy", "rudi", "rudy", "ruli", "rully", "rusdi", "rusli", "ryan", "sabar",
    "sabrina", "siti", "sadam", "safira", "sahid", "saiful", "sakti", "salim",
    "salma", "salman", "salsa", "samsul", "sandi", "sandra", "sandy", "sani",
    "santoso", "saputra", "sara", "sarah", "sari", "sarip", "sastro", "satria",
    "satrio", "sekar", "selly", "selvi", "sendi", "seno", "septi", "sera",
    "setia", "setyo", "shinta", "shofi", "sidik", "sigit", "silvi", "silvia",
    "sinta", "siregar", "siska", "slamet", "sofia", "sofyan", "soleh", "soni",
    "sonia", "sonny", "sri", "suci", "sudar", "sugi", "suharto", "soeharto",
    "sukma", "sulist", "sultan", "sumi", "sunar", "surya", "susan", "susanti",
    "susi", "sutris", "syafiq", "syahrul", "syarif", "syifa", "tania", "tanti",
    "tari", "tarno", "tata", "tatang", "tati", "taufik", "teguh", "tesa",
    "tia", "tiara", "tika", "tina", "tini", "tio", "tirta", "tita", "titi",
    "titik", "titin", "tito", "tjandra", "toha", "tomy", "toni", "tono",
    "tony", "tri", "trisna", "tuti", "ucok", "udin", "ujang", "ulfa", "umar",
    "umi", "usman", "utami", "utama", "vera", "veron", "vicky", "vina", "vini",
    "vita", "vivi", "wahyu", "wanda", "wati", "wayan", "wendy", "widi",
    "widia", "widya", "wiji", "wildan", "willy", "wina", "winda", "windi",
    "windy", "wira", "wisnu", "wiwik", "wiwin", "wulan", "yani", "yanti",
    "yanto", "yasmin", "yati", "yayan", "yenni", "yenny", "yesi", "yoga",
    "yogi", "yohan", "yola", "yopi", "yosep", "yuda", "yudha", "yudi", "yuli",
    "yulia", "yuliana", "yulianti", "yunus", "yuni", "yunita", "yusuf", "yuyun",
    "zahra", "zain", "zaki", "zakki", "zidan", "zidane", "zul", "zulfi",
]

ID_SHORT = [n for n in ID_NAMES if 3 <= len(n) <= 5]

ID_PREFIXES = ["mas", "mbak", "kang", "bang", "teh", "dek", "kak", "om", "si", "bung", "neng"]
ID_SUFFIXES = [
    "ku", "id", "aja", "oke", "bro", "sis", "top", "pro", "art", "dev",
    "sky", "hub", "box", "lab", "max", "zen", "joy", "fun", "one", "real",
    "ad", "ak", "am", "an", "ap", "ar", "as", "aw", "az", "bp", "bs", "dk",
    "dp", "dr", "ds", "dw", "ek", "fa", "fp", "fr", "gh", "ha", "hd", "hk",
    "hs", "ik", "ir", "is", "ka", "kd", "km", "kp", "kr", "ks", "ma", "md",
    "mk", "mr", "ms", "na", "nd", "nr", "ns", "nu", "pa", "pd", "pk", "pr",
    "ps", "ra", "rd", "rk", "rm", "rn", "rp", "rs", "ry", "sa", "sd", "sk",
    "sm", "sn", "sp", "sr", "st", "su", "sy", "ta", "td", "tk", "tr", "ts",
    "wd", "wp", "wr", "ws", "ya", "yk", "yn", "yp", "ys", "za", "zk", "zn",
]

GLOBAL_WORDS = [
    "alex", "alice", "amber", "amy", "andy", "anna", "aoife", "arc", "aria",
    "ash", "atlas", "aura", "axel", "bay", "bean", "bear", "bela", "ben",
    "berry", "blaze", "bloom", "blue", "breeze", "brook", "bryn", "caleb",
    "cape", "cedar", "chai", "chloe", "claire", "clay", "cloud", "clover",
    "cobalt", "cocoa", "code", "cole", "coral", "cove", "creek", "crimson",
    "daisy", "dale", "dan", "dawn", "dean", "dill", "dusk", "dune", "echo",
    "eden", "elena", "eli", "ella", "elm", "emma", "era", "eric", "evan",
    "felix", "fern", "fig", "finn", "flora", "flux", "fox", "frost", "gale",
    "gem", "glen", "grace", "hail", "hana", "haru", "hazel", "hero", "honey",
    "hope", "hugo", "iris", "isle", "ivan", "ivory", "ivy", "jack", "jade",
    "jake", "jane", "jay", "jean", "jen", "jill", "joel", "josh", "jude",
    "june", "kai", "kate", "kenji", "kuro", "kyle", "lake", "larch", "lark",
    "latte", "leaf", "leo", "liam", "lily", "lime", "lisa", "logan", "lotus",
    "luca", "lucas", "lucy", "luke", "luna", "lux", "lynn", "mango", "maple",
    "marc", "mark", "mars", "max", "maya", "mesa", "mia", "mika", "mila",
    "milo", "mint", "mist", "mocha", "moon", "moss", "nate", "neon", "noah",
    "noel", "nora", "nova", "oak", "ocean", "ochre", "olive", "omar", "opal",
    "orion", "owen", "paul", "peach", "peak", "pear", "pearl", "pete", "pine",
    "pixel", "plum", "pond", "poppy", "rain", "raven", "reed", "reef", "ren",
    "rex", "rio", "river", "rock", "root", "rose", "ruby", "ryan", "sage",
    "sakura", "sam", "sara", "sasha", "sean", "seed", "seth", "sky", "slate",
    "snow", "sol", "sora", "spice", "star", "stone", "storm", "sugar", "sunny",
    "theo", "thorn", "thyme", "troy", "tulip", "twig", "vale", "vera", "vibe",
    "vine", "violet", "wave", "will", "wind", "wren", "yuki", "zack", "zane",
    "zen", "zoe",
]

GLOBAL_SHORT = [w for w in GLOBAL_WORDS if 3 <= len(w) <= 5]
ALPHA = "abcdefghijklmnopqrstuvwxyz"


def _valid_local(local: str) -> bool:
    if not (4 <= len(local) <= 10):
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    return all(c in ALPHA or c == "." for c in local)


def _build_id_pools(rng: random.Random) -> Tuple[List[str], List[str]]:
    nodot: Set[str] = set()
    dotted: Set[str] = set()

    for n in ID_NAMES:
        if _valid_local(n):
            nodot.add(n)
        # Pengulangan huruf akhir (gaya kasual)
        if _valid_local(n + n[-1]):
            nodot.add(n + n[-1])
        if _valid_local(n + n[-1] * 2):
            nodot.add(n + n[-1] * 2)
        # Nama + inisial / inisial + nama
        for ch in ALPHA:
            for cand in (n + ch, ch + n):
                if _valid_local(cand):
                    nodot.add(cand)
            for dcand in (f"{n}.{ch}", f"{ch}.{n}"):
                if _valid_local(dcand):
                    dotted.add(dcand)
        # Awalan & akhiran khas Indonesia
        for suf in ID_SUFFIXES:
            if _valid_local(n + suf):
                nodot.add(n + suf)
            if _valid_local(f"{n}.{suf}"):
                dotted.add(f"{n}.{suf}")
        for pre in ID_PREFIXES:
            if _valid_local(pre + n):
                nodot.add(pre + n)
            if _valid_local(f"{pre}.{n}"):
                dotted.add(f"{pre}.{n}")

    # Gabungan 2 nama pendek Nusantara
    for a in ID_SHORT:
        for b in ID_SHORT:
            if a == b:
                continue
            if _valid_local(a + b):
                nodot.add(a + b)
            if _valid_local(f"{a}.{b}"):
                dotted.add(f"{a}.{b}")

    nodot_list = list(nodot)
    dotted_list = list(dotted)
    rng.shuffle(nodot_list)
    rng.shuffle(dotted_list)
    return nodot_list, dotted_list


def _build_global_pools(rng: random.Random) -> Tuple[List[str], List[str]]:
    nodot: Set[str] = set()
    dotted: Set[str] = set()

    for w in GLOBAL_WORDS:
        if _valid_local(w):
            nodot.add(w)
        if _valid_local(w + w[-1]):
            nodot.add(w + w[-1])
        for ch in ALPHA:
            for cand in (w + ch, ch + w):
                if _valid_local(cand):
                    nodot.add(cand)
            for dcand in (f"{w}.{ch}", f"{ch}.{w}"):
                if _valid_local(dcand):
                    dotted.add(dcand)
        for suf in ID_SUFFIXES:
            if _valid_local(w + suf):
                nodot.add(w + suf)
            if _valid_local(f"{w}.{suf}"):
                dotted.add(f"{w}.{suf}")

    for a in GLOBAL_SHORT:
        for b in GLOBAL_SHORT:
            if a == b:
                continue
            if _valid_local(a + b):
                nodot.add(a + b)
            if _valid_local(f"{a}.{b}"):
                dotted.add(f"{a}.{b}")

    nodot_list = list(nodot)
    dotted_list = list(dotted)
    rng.shuffle(nodot_list)
    rng.shuffle(dotted_list)
    return nodot_list, dotted_list


def generate_emails(
    count: int = 50000,
    existing_emails: Set[str] | None = None,
    seed: int = 20261205,
) -> List[str]:
    rng = random.Random(seed)
    existing = set(e.strip().lower() for e in (existing_emails or set()))

    id_nodot, id_dotted = _build_id_pools(rng)
    gl_nodot, gl_dotted = _build_global_pools(rng)

    # Target proporsi eksak:
    # - 80% Indonesia (90% tanpa titik, 10% titik)
    # - 20% Global (90% tanpa titik, 10% titik)
    # - 90% @gmail.com, 10% non-Gmail berbobot
    target_id = int(round(count * 0.80))
    target_gl = count - target_id

    target_id_dot = int(round(target_id * 0.10))
    target_id_nodot = target_id - target_id_dot

    target_gl_dot = int(round(target_gl * 0.10))
    target_gl_nodot = target_gl - target_gl_dot

    target_gmail = int(round(count * 0.90))
    domains = (
        ["gmail.com"] * target_gmail
        + rng.choices(
            [d for d, _ in NON_GMAIL_DOMAINS],
            weights=[w for _, w in NON_GMAIL_DOMAINS],
            k=count - target_gmail,
        )
    )
    rng.shuffle(domains)

    chosen_locals: List[str] = []
    used_locals: Set[str] = set()

    # Cek juga local-part existing dengan domain yang akan dipasangkan
    def take(pool: List[str], need: int) -> List[str]:
        picked: List[str] = []
        for lp in pool:
            if lp in used_locals:
                continue
            used_locals.add(lp)
            picked.append(lp)
            if len(picked) == need:
                return picked
        raise RuntimeError(f"Pool tidak cukup: butuh {need}, dapat {len(picked)}")

    chosen_locals.extend(take(id_nodot, target_id_nodot))
    chosen_locals.extend(take(id_dotted, target_id_dot))
    chosen_locals.extend(take(gl_nodot, target_gl_nodot))
    chosen_locals.extend(take(gl_dotted, target_gl_dot))
    rng.shuffle(chosen_locals)

    result: List[str] = []
    seen_full: Set[str] = set(existing)
    fallback_domains = ["gmail.com", "yahoo.com", "outlook.com", "icloud.com", "hotmail.com"]

    for lp, dom in zip(chosen_locals, domains):
        email = f"{lp}@{dom}"
        if email in seen_full:
            # Jika kebetulan tabrakan dengan email.json lama di domain itu, coba domain lain
            for alt in fallback_domains:
                alt_email = f"{lp}@{alt}"
                if alt_email not in seen_full:
                    email = alt_email
                    break
        if email in seen_full or not EMAIL_REGEX.match(email):
            raise RuntimeError(f"Gagal menghasilkan email unik valid untuk {lp}")
        seen_full.add(email)
        result.append(email)

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate & append email realistis ke email.json")
    parser.add_argument("--count", type=int, default=50000, help="Jumlah email baru (default: 50000)")
    parser.add_argument(
        "--file",
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "email.json"),
        help="Path ke email.json",
    )
    parser.add_argument("--seed", type=int, default=20261205, help="Random seed")
    args = parser.parse_args()

    with open(args.file, "r", encoding="utf-8-sig") as f:
        existing_list = json.load(f)

    existing_set = set(str(e).strip().lower() for e in existing_list)
    new_emails = generate_emails(count=args.count, existing_emails=existing_set, seed=args.seed)

    combined = existing_list + new_emails
    with open(args.file, "w", encoding="utf-8") as f:
        json.dump(combined, f, indent=2, ensure_ascii=False)

    print(f"Existing: {len(existing_list)} | Added: {len(new_emails)} | Total: {len(combined)}")


if __name__ == "__main__":
    main()
