"""Build www/guide.xml.gz: real listings under the exact names in channels.txt (US English only).

python -I build_guide.py [--no-download]
Real schedules come from epg6 (its "dummy-" filler is ignored), then the EXTRA sources for names it lacks. Single-show 24/7 channels just get the show's name.
Anything unsure is left out and listed in report.txt. No logins are used or written.
"""
import collections, gzip, os, re, sys, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

H = Path(__file__).resolve().parent
URL = "https://github.com/ferteque/Curated-M3U-Repository/raw/refs/heads/main/epg6.xml.gz"
SRC, OUT = H/"src/epg6.xml.gz", H/"www/guide.xml.gz"
LIST = H/"channels.txt"     # "group | exact channel name"
UNSCANNED = H/"channels-unscanned.txt"   # same format: likely names not yet seen on the TV, used only when a real schedule matches
# Used in this order, only for channels epg6 has no sure match for. One being down is not fatal.
EXTRA = {"roku": "https://i.mjh.nz/Roku/all.xml.gz",
         "free": "https://raw.githubusercontent.com/acidjesuz/EPGTalk/master/FreeTV_guide.xml.gz",
         "pluto": "https://i.mjh.nz/PlutoTV/us.xml.gz", "samsung": "https://i.mjh.nz/SamsungTVPlus/us.xml.gz",
         "plex": "https://i.mjh.nz/Plex/us.xml.gz",
         "us2": "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
         "xumo": "https://raw.githubusercontent.com/BuddyChewChew/xumo-playlist-generator/main/playlists/xumo_epg.xml.gz",
         "whale": "https://epgshare01.online/epgshare01/epg_ripper_WHALETVPLUS1.xml.gz",
         "fanduel": "https://epgshare01.online/epgshare01/epg_ripper_FANDUEL1.xml.gz"}
MIN_REAL = 300            # fewer matches than this means the source broke: keep the old guide
SHOW_GROUPS = {"24/7 CLASSIC", "24/7 REALITY", "24/7 ONEPLAY", "24/7 PRIME VIDEO", "24/7 CRIME",
               "24/7 COMEDY", "24/7 ACTION", "24/7 MOVIES/ACTORS"}
SKIP_GROUPS = {"HBO MAX", "PARAMOUNT+ ORIGINAL"}   # event channels, nothing published
# Channels renamed by their owners (HBO/Cinemax Sept 2025, EPIX Jan 2023)
ALIAS = {"HBO 2": "HBO HITS", "HBO EAST 2": "HBO HITS", "HBO SIGNATURE": "HBO DRAMA", "HBO ZONE": "HBO MOVIES", "EPIX": "MGM+",
         "EPIX 2": "MGM+ HITS", "EPIX HITS": "MGM+ MARQUEE", "EPIX DRIVE IN": "MGM+ DRIVE IN",
         "ACTION MAX": "CINEMAX ACTION", "ACTIONMAX": "CINEMAX ACTION", "CINEMAX ACTIONMAX": "CINEMAX ACTION",
         "MOREMAX": "CINEMAX HITS", "CINEMAX MOREMAX": "CINEMAX HITS", "5STARMAX": "CINEMAX CLASSICS",
         "5STARMAX EAST": "CINEMAX CLASSICS", "CINEMAX 5 STAR MAX": "CINEMAX CLASSICS",
         "CINEMAX 5 STARMAX": "CINEMAX CLASSICS", "ACTIONMAX EAST": "CINEMAX ACTION", "CINEMAX ACTION EAST": "CINEMAX ACTION",
         "CINEMAX MOREMAX HDAR": "CINEMAX HITS", "SHOWTIME WEST": "PARAMOUNT+ WITH SHOWTIME WEST",
         "STARZ FAMILY": "STARZ KIDS AND FAMILY", "STARZ BLACK": "STARZ IN BLACK"}
# Same channel under a longer or shorter name in the extra sources
ALIAS |= {"KABC ABC7 LOS ANGELES": "ABC7 LOS ANGELES", "KGO ABC7 BAY AREA": "ABC7 BAY AREA",
    "KTRK ABC13 HOUSTON": "ABC13 HOUSTON", "BOSTON 25 NEWS FOX": "BOSTON 25 NEWS", "ESPN OCHO": "ESPN8 THE OCHO",
    "CHRIS HANSENS TRUBLU CRIME NETWORK": "TRUBLU CRIME CHANNEL", "DUNGEONS AND DRAGONS": "DUNGEONS AND DRAGONS ADVENTURES",
    "FILMRISE WESTERNS": "FILMRISE WESTERN", "GARDENING WITH MONTY DON": "GARDEN WITH MONTY DON",
    "GROWING UP HIP HOP WE TV": "GROWING UP HIP HOP WETV", "HOLIDAYSCAPES": "STINGRAY HOLIDAYSCAPES",
    "KIRO SEATTLE CBS": "KIRO 7 SEATTLE", "LIVE NOW BY FOX": "LIVENOW FROM FOX", "NBA FAST CHANNEL": "NBA FAST",
    "FILMRISE FORENSIC FILES": "FORENSIC FILES", "DR PHILS MERIT TV": "MERIT TV"}
FOX = {"2 DETROIT": "DETROIT", "2 SAN FRANCISCO": "SAN FRANCISCO", "2 KTVU": "SAN FRANCISCO", "4 DALLAS": "DALLAS FORT WORTH", "5 ATLANTA": "ATLANTA",
    "5 NEW YORK": "NEW YORK", "5 WASHINGTON": "WASHINGTON DC", "6 MILWAUKEE": "MILWAUKEE", "7 AUSTIN": "AUSTIN",
    "9 MINNEAPOLIS": "MINNESOTA", "10 PHOENIX": "PHOENIX", "11 LOS ANGELES": "LOS ANGELES", "13 SEATTLE": "SEATTLE",
    "13 TAMPA": "TAMPA BAY", "26 HOUSTON": "HOUSTON", "29 PHILADELPHIA": "PHILADELPHIA", "32 CHICAGO": "CHICAGO", "35 ORLANDO": "ORLANDO"}
# Local stations: a word in our name -> the label of that station's own stream (not its broadcast channel).
STATIONS = {"ABC30 FRESNO": "ABC30 CENTRAL CA", "ABC7 WWSB": "ABC7 SARASOTA", "WUSA 9": "WUSASTR",
            "ACTION NEWS JAX": "ACTION NEWS JAX", "WKYC CLEVELAND": "WKYCSTR"}

def alias(k):
    for word, label in STATIONS.items():
        if word in k: return label
    for a, c in FOX.items():
        if k.startswith("FOX "+a): return "FOX LOCAL "+c
    return ALIAS.get(k, k)
# Never use this listing for this name (the source file's own labels are wrong)
BAD_IDS = {"RedbullTV.us", "cine.us", "spectrumnews1.us", "outermax.us"}
NO_MATCH = {"HEARTLAND", "COSMOS", "BBC COMEDY", "ABC CINCINNATI WCPO"}  # ambiguous name, or mislabelled in the source
FOREIGN = re.compile(r"\b(CINE|ESPANOL|LATINO|LATINA|LATINX|TELEMUNDO|UNIVISION|UNIMAS|CANELA|ESTRELLA\w*|NOTICIAS|"
    r"NOVELAS?|TELENOVELAS?|PELICULAS|DEPORTES|INTERNACIONAL|MEXICO|MEXICANO|ZEE|FILMEX|CORAZON|AZTECA|HOLA|AMOR|"
    r"DINAMITA|CASO|CRIMENES|GALANES|PAREJAS|JAJAJA|LUCHA|MISTERIOS|MOOVIMEX|AMERICATEVE|VIX|GRATIS|SPANISH|BANDA|ESTELAR|SURENO|"
    r"ACCION|COMEDIA|RISAS|CASOS|AQUI|AHORA|LA|EL|LOS|LAS|DE|DEL|MI|TU|Y|EN|SONY CINE|AL JAZEERA|DEUTSCH|FRANCE)\b")
FOREIGN_OK = re.compile(r"\b(LOS ANGELES|LAS VEGAS|EL PASO|LA LAW|LOS ALAMOS|DE NIRO)\b")

def norm(s):
    s = re.sub("[\u1d2c-\u1d6a\u02b0-\u02ff\u2070-\u209f]+", " ", s)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).upper()
    s = re.sub(r"^\s*(US|RK|PRIME|TUBI|24/7)\s*[:|-]\s*", "", s)
    s = re.sub(r"\b(HD|4K|RAW|US|USA)\b", " ", s).replace("&", " AND ")
    s = re.sub("['’`]", "", s)
    return re.sub(r"[^A-Z0-9+]+", " ", s).strip()

def core(s):
    """Name with words that don't change which channel it is removed, for comparing labels."""
    s = re.sub(r"\bPLUS\b", "+", norm(re.sub(r"^(Tubi|ROKU|Plex|Samsung Tv)\s*[|:]\s*", "", s)))
    s = re.sub(r" BY [A-Z0-9 +]+$", "", s)
    s = re.sub(r"\b(TV|CHANNEL|NETWORK|EAST|THE)\b", " ", s)
    return re.sub(r"[^A-Z0-9+]", "", s)

def spectrum(s):
    """'SPECTRUM NEWS <region>' when s is a regional Spectrum News channel, else None."""
    k = norm(s)
    if not k.startswith("SPECTRUM NEWS"): return None
    k = re.sub(r"\b(SPECTRUM|NEWS|1|STVA|NEW YORK|CAROLINAS|MA|FT WORTH|TEXAS|CAPITAL REGION)\b", " ", k)
    k = re.sub(r"KENTUCKY(?= +[A-Z])", " ", k)
    return "SPECTRUM NEWS " + " ".join(k.split()) if k.strip() else None

def foreign(k): return bool(FOREIGN.search(FOREIGN_OK.sub(" ", k)))

def pretty(name):
    s = re.sub("[\u1d2c-\u1d6a\u02b0-\u02ff\u2070-\u209f/]+$", "", name.strip()).strip()
    s = re.sub(r"^(US|24/7)\s*:\s*", "", s); s = re.sub(r"^(24/7|ONEPLAY\s*-?)\s+", "", s)
    s = re.sub(r"\s+(HD|4K|RAW|24H)$", "", s).strip()
    if s.upper() != s: return s
    return " ".join(w if re.search(r"\d", w) or re.fullmatch(r"(US|UK|TV|NCIS|CSI|FBI|ALF|SAS|AU|II|III|IV|[A-Z](\.[A-Z])+\.?)", w)
                    else w[:1] + w[1:].lower() for w in s.split())

def load_list(path=LIST):
    seen = {}
    for l in path.read_text(encoding="utf-8").splitlines():
        if " | " in l:
            g, name = l.split(" | ", 1); seen.setdefault(name, g)
    return seen

def fetch(url, path):
    """Download to path, replacing the old copy only if the new one is a whole gzip file."""
    tmp = path.with_suffix(".new")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 home-tv-guide"})
    with urllib.request.urlopen(req, timeout=60) as r: tmp.write_bytes(r.read(200_000_000))
    with gzip.open(tmp) as f:
        while f.read(1 << 20): pass
    os.replace(tmp, path)

def utc(x):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", x or "")
    return datetime.strptime(m[1]+(m[2] or "+0000"), "%Y%m%d%H%M%S%z").astimezone(timezone.utc) if m else None

def load_extra(path, t0):
    """{comparable name: (label, programmes)} for channels with a genuine, current schedule."""
    names, prog, found = {}, collections.defaultdict(list), {}
    with gzip.open(path) as f:
        for _, e in ET.iterparse(f):
            if e.tag == "channel": names[e.get("id")] = [d.text or "" for d in e.findall("display-name")]; e.clear()
            elif e.tag == "programme":
                a, z = utc(e.get("start")), utc(e.get("stop"))
                if a and z and z > t0-timedelta(hours=4) and a < t0+timedelta(days=4):
                    prog[e.get("channel")].append((a.strftime("%Y%m%d%H%M%S +0000"), z.strftime("%Y%m%d%H%M%S +0000"),
                        e.findtext("title") or "", e.findtext("sub-title") or "", e.findtext("desc") or ""))
                e.clear()
    for i, ns in sorted(names.items(), key=lambda x: str(x[0])):
        if len(prog[i]) > 3 and not all(re.search(r"programming|to be announced|sign off", p[2], re.I) for p in prog[i]):
            for n in ns[:1]: found.setdefault(spectrum(n) or core(re.sub(r" \((Tubi|Plex|Pluto TV|Samsung TV Plus)\)$", "", n)), (n, prog[i]))
    return found

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for d in ("src", "www"): (H/d).mkdir(exist_ok=True)
    if "--no-download" not in sys.argv:
        fetch(URL, SRC)
        for x, url in EXTRA.items():
            try: fetch(url, H/"src"/f"{x}.xml.gz")
            except Exception as err: print(f"WARNING: {x} did not download: {err!r}")
    t0 = datetime.now(timezone.utc); lo = (t0-timedelta(hours=4)).strftime("%Y%m%d%H%M%S")
    names, prog = {}, collections.defaultdict(list)
    with gzip.open(SRC) as f:
        for _, e in ET.iterparse(f):
            i = e.get("id") or e.get("channel") or ""
            if e.tag == "channel":
                if not i.startswith("dummy") and i not in BAD_IDS: names[i] = [d.text or "" for d in e.findall("display-name")]
                e.clear()
            elif e.tag == "programme":
                if not i.startswith("dummy") and e.get("stop", "") > lo:
                    prog[i].append((e.get("start"), e.get("stop"), e.findtext("title") or "", e.findtext("sub-title") or "", e.findtext("desc") or ""))
                e.clear()
    ok = lambda i: re.search(r"(\.us|\.plex|\.sling|\.peacocktv|\.paramount\+)$|^\d+$", i) and len({p[2] for p in prog[i]}) > 1
    index = collections.defaultdict(set)
    for i, ns in names.items():
        if ok(i):
            for n in ns: index[norm(n)].add(i)
    # If a feed's label says West/Pacific but the channel name doesn't (or the reverse), it is the wrong feed.
    west = lambda s: bool(re.search(r"west(?!ern)|pacific", s, re.I))
    def pick(k, g):
        if k in NO_MATCH: return None
        want = core(ALIAS.get(k, k))
        def agrees(i):   # the source's extra labels are often wrong, so its id or main label must say the same name
            if foreign(norm(names[i][0])): return False
            if re.match(r"(FOX|ABC|CBS|NBC)\s?\d* .*[A-Z]{4}", k) and not i.isdigit() and re.match(r"(FOX|ABC|CBS|NBC) ?\d", k): return False
            return want in {core(names[i][0]), core(re.sub(r"^plex\.tv\.|\.[a-z+]+$", "", i).replace(".", " "))}
        c = [i for i in index.get(ALIAS.get(k, k), ()) if (west(i) == west(k) or not i.endswith(".us")) and agrees(i)]
        sq = lambda s: re.sub(r"[^a-z0-9+]", "", s.lower())
        # The Tubi group prefers Tubi's own numbered feeds; everything else prefers US broadcast feeds.
        def score(i):
            kind = ("0" if i.isdigit() else "1") if g == "TUBI" else ("0" if i.endswith(".us") else "1" if not i.isdigit() else "2")
            return (kind, sq(i.removesuffix(".us")) != sq(ALIAS.get(k, k)), i != i.lower(), -len(prog[i]), i)
        return min(c, key=score) if c else None
    extra = {}
    for x in EXTRA:
        try: extra[x] = load_extra(H/"src"/f"{x}.xml.gz", t0)
        except Exception as err: print(f"WARNING: {x} not used: {err!r}")
    def pick_extra(k):
        if k == "COSMOS": return None      # the listing is space scenery, not clearly this channel
        for x, found in extra.items():
            hit = found.get(spectrum(k) or core(alias(k)))
            if hit and west(hit[0]) == west(k): return x, *hit
    out, rep, n = [], collections.defaultdict(list), collections.Counter()
    head = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="home-guide">']
    f = lambda t: t.strftime("%Y%m%d%H%M%S +0000")
    base = t0.replace(hour=t0.hour//4*4, minute=0, second=0, microsecond=0)
    known = load_list(); extra_names = {a: b for a, b in load_list(UNSCANNED).items() if a not in known}
    for num, (name, g) in enumerate([*known.items(), *extra_names.items()], 1):
        k, cid = norm(name), f"ib.{num}"
        single = g in SHOW_GROUPS or re.search(r"24/7|24H", name)
        if g in SKIP_GROUPS: kind = "blank: event channel"
        elif foreign(k) and not (g in SHOW_GROUPS): kind = "skipped: not US English"
        elif single: kind = "show name only"
        elif i := pick(k, g): kind, src, label, plist = "real", i, names[i][0], prog[i]
        elif hit := pick_extra(k): kind, (src, label, plist) = "real", hit
        else: kind = "blank: no sure match"
        if name in extra_names: kind = "unscanned, real" if kind == "real" else "unscanned, left out"
        n[kind] += 1; rep[kind].append(f"{g} | {name}" + (f" => {src} [{label}]" if kind.endswith("real") else ""))
        if kind.endswith("real"):
            head.append(f'<channel id="{cid}"><display-name>{escape(name)}</display-name></channel>')
            for a, b, t, s, d in sorted(set(plist)):
                out.append(f'<programme start="{a}" stop="{b}" channel="{cid}"><title>{escape(t)}</title>'
                           + (f"<sub-title>{escape(s)}</sub-title>" if s else "") + (f"<desc>{escape(d)}</desc>" if d else "") + "</programme>")
        elif kind == "show name only":
            head.append(f'<channel id="{cid}"><display-name>{escape(name)}</display-name></channel>')
            for h in range(-4, 24*5, 4):
                a = base+timedelta(hours=h)
                out.append(f'<programme start="{f(a)}" stop="{f(a+timedelta(hours=4))}" channel="{cid}"><title>{escape(pretty(name))}</title>'
                           "<desc>Plays around the clock. The provider does not publish which episode is on.</desc></programme>")
    if n["real"] < MIN_REAL: sys.exit(f"Only {n['real']} real matches: source looks broken, old guide kept.")
    data = "\n".join(head+out+["</tv>"]).encode("utf-8"); ET.fromstring(data)
    tmp = OUT.with_suffix(".new"); tmp.write_bytes(gzip.compress(data, mtime=0)); os.replace(tmp, OUT)
    (H/"report.txt").write_text("".join(f"## {k}: {len(v)}\n" + "\n".join(v) + "\n\n" for k, v in rep.items()), encoding="utf-8")
    print(dict(n), "programmes", len(out), "MB", round(OUT.stat().st_size/1e6, 2))
if __name__ == "__main__": main()
