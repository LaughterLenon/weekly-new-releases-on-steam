"""Zbiera gry wydane na Steam w ostatnich dniach i ocenia je wg biblioteki i listy zyczen.

  py steam_nowosci.py [--days N] [--keep 75]   -> kandydaci.json obok skryptu
  py steam_nowosci.py --mark 123,456           -> zapamietaj polecone gry (nie wroca)
  py steam_nowosci.py --unmark-last            -> cofnij zapis z biezacego przebiegu
  py steam_nowosci.py --unmark-last 2027-01-03 -> cofnij zapis z podanego dnia

Bez --days szuka od ostatniego pelnego przebiegu: co najmniej 7, najwyzej 21 dni.

Tylko biblioteka standardowa; bez klucza API i bez logowania.
"""
import argparse, html, http.client, json, math, os, re, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"  # opcjonalny, wzor: config.example.json
STEAM_ID_BASE = 76561197960265728
HISTORY = HERE / "polecone.json"
OUT = HERE / "kandydaci.json"
AI_CANARY = 1808500  # ARC Raiders: ma deklaracje AI, sluzy do testu wykrywania
COOKIE = "birthtime=0; lastagecheckage=1-0-1990; wants_mature_content=1"
DAY = 86400
MIN_DAYS, MAX_DAYS = 7, 21
TIME_LIMIT = 480  # s; zadanie ma limit 10 minut
deadline = None  # wspolny dla wszystkich zapytan, ustawiany na poczatku przebiegu
MAX_UNKNOWN_IN_ROW = 10
NETWORK_ERRORS = (OSError, http.client.HTTPException)
warnings = []


class SteamError(Exception):
    """Steam nie odpowiada albo zwraca niepelne dane - wynik bylby niewiarygodny."""


class OutOfTime(SteamError):
    """Minal TIME_LIMIT."""


def save(path, data):
    """Zapis przez plik tymczasowy: przerwanie nie zostawia uszkodzonego pliku."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def load_batches():
    """Zapisane przebiegi, od najstarszego: [{"przebieg", "okno_od", "okno_do", "zapisano", "gry"}]."""
    data = json.loads(HISTORY.read_text("utf-8")) if HISTORY.exists() else {"partie": []}
    if "partie" in data:
        return data["partie"]
    by_day = defaultdict(dict)  # starszy format: {appid: data}
    for a, day in data.items():
        by_day[day][a] = ""
    return [{"okno_do": time.mktime(time.strptime(day, "%Y-%m-%d")), "zapisano": day, "gry": games}
            for day, games in sorted(by_day.items())]


def mark(text):
    if not OUT.exists():
        sys.exit("BLAD: brak kandydaci.json - najpierw uruchom skrypt bez --mark.")
    result = json.loads(OUT.read_text("utf-8"))
    names = {str(k["appid"]): k["nazwa"] for k in result["kandydaci"]}
    ids = [x.strip() for x in text.split(",") if x.strip()]
    wrong = [a for a in ids if a not in names]
    if wrong or not ids:
        sys.exit(f"BLAD: nic nie zapisano. Numery spoza kandydaci.json: {', '.join(wrong) or 'pusta lista'}")
    batches = load_batches()
    done = {a for b in batches for a in b["gry"]}
    games = {a: names[a] for a in ids if a not in done}
    if games:
        # kilka zapisow z jednego przebiegu to jedna partia, wiec cofaja sie razem
        if not batches or batches[-1].get("przebieg") != result["przebieg"]:
            batches.append({"przebieg": result["przebieg"], "gry": {}})
        batches[-1]["gry"].update(games)
        batches[-1].update(okno_od=result["okno_od_czas"], okno_do=result["okno_do"],
                           zapisano=time.strftime("%Y-%m-%d %H:%M"), lista_zyczen=result["statystyki"]["lista_zyczen"])
        save(HISTORY, {"partie": batches})
    print(f"Zapisano {len(games)} gier (wczesniej zapisane: {len(set(ids)) - len(games)}):")
    print("\n".join(f"  {a} {n}" for a, n in games.items()))


def last_saved(batches):
    return next((b for b in reversed(batches) if b["gry"]), None)


def unmark(day):
    """Bez daty cofa tylko zapis z biezacego kandydaci.json, zeby nie ruszyc poprzedniego tygodnia."""
    batches = load_batches()
    if day:
        found = last_saved([b for b in batches if b["zapisano"][:10] == day])
        problem = f"nie ma zapisu z dnia {day} (format: RRRR-MM-DD)"
    else:
        current = json.loads(OUT.read_text("utf-8")).get("przebieg") if OUT.exists() else None
        found = last_saved([b for b in batches if current and b.get("przebieg") == current])
        problem = "biezacy przebieg niczego nie zapisal"
    if not found:
        last = last_saved(batches)
        hint = f" Ostatni zapis: {last['zapisano']}, {len(last['gry'])} gier." if last else " Historia jest pusta."
        sys.exit(f"BLAD: nic nie cofnieto, {problem}.{hint}")
    print(f"Cofnieto zapis z {found['zapisano']} ({len(found['gry'])} gier):")
    print("\n".join(f"  {a} {n}" for a, n in found["gry"].items()))
    # okno wraca do poczatku cofnietego przebiegu, inaczej jego gry bylyby juz poza nim
    start = found.get("okno_od", found["okno_do"] - MIN_DAYS * DAY)
    found["gry"] = {}
    for b in batches[batches.index(found):]:
        b["okno_do"] = min(b["okno_do"], start)
    save(HISTORY, {"partie": batches})


def find_steam():
    """Folder Steam: rejestr na Windows, typowe sciezki na Linuksie i macOS."""
    found = []
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                found.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        found.append(Path(r"C:\Program Files (x86)\Steam"))
    home = Path.home()
    found += [home / ".steam/steam", home / ".local/share/Steam", home / "Library/Application Support/Steam"]
    return next((p for p in found if (p / "userdata").is_dir()), None)


def settings():
    """Zwraca (folder Steam, id konta, kod kraju) z config.json albo wykryte automatycznie."""
    cfg = json.loads(CONFIG.read_text("utf-8-sig")) if CONFIG.exists() else {}
    steam = Path(cfg["steam_path"]) if cfg.get("steam_path") else find_steam()
    if not steam or not (steam / "userdata").is_dir():
        sys.exit("BLAD: nie znaleziono folderu Steam. Podaj steam_path w config.json.")
    account = int(cfg.get("account_id") or 0)
    if account > STEAM_ID_BASE:  # podano SteamID64
        account -= STEAM_ID_BASE
    if not account:
        files = [f for f in steam.glob("userdata/*/config/localconfig.vdf") if f.parts[-3] not in ("0", "ac")]
        if not files:
            sys.exit("BLAD: brak konta Steam na tym komputerze. Zaloguj sie w aplikacji Steam.")
        if len(files) > 1:
            sys.exit("BLAD: na tym komputerze jest kilka kont Steam: " + ", ".join(sorted(f.parts[-3] for f in files))
                     + ". Wpisz swoje jako account_id w config.json (wzor: config.example.json).")
        account = int(files[0].parts[-3])
    country = str(cfg.get("country") or "PL").upper()
    country = {"UK": "GB"}.get(country, country)
    if not re.fullmatch("[A-Z]{2}", country):
        sys.exit("BLAD: country w config.json musi byc dwuliterowym kodem kraju, np. PL albo GB.")
    return steam, account, country


def pause(seconds):
    """Czeka przed ponowieniem; False, jesli zabrakloby na to czasu."""
    if deadline and time.monotonic() + seconds >= deadline:
        return False
    time.sleep(seconds)
    return True


def fetch(url, tries=4):
    for i in range(tries):
        left = deadline - time.monotonic() if deadline else 40
        if left <= 0:
            raise OutOfTime("Steam odpowiada zbyt wolno - przekroczono limit czasu")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Cookie": COOKIE})
            with urllib.request.urlopen(req, timeout=max(1, min(40, left))) as r:
                return r.read().decode("utf-8", "replace")
        except NETWORK_ERRORS:
            if i == tries - 1 or not pause(5 * 3 ** i):
                raise


def fetch_filled(url, pick, tries=3):
    """pick(JSON) z ponawianiem; pusta lub uszkodzona odpowiedz to blad, a nie brak danych."""
    for i in range(tries):
        try:
            data = pick(json.loads(fetch(url)))
        except (ValueError, KeyError):
            data = None
        if data:
            return data
        if i < tries - 1 and not pause(5 * 3 ** i):
            break
    raise SteamError("Steam kilka razy zwrocil pusta odpowiedz")


def parse_vdf(text):
    root, stack, key = {}, [], None
    cur = root
    for m in re.finditer(r'"((?:\\.|[^"\\])*)"|([{}])', text):
        if m[2] == "{":
            new = {}
            cur[key.lower()] = new
            stack.append(cur)
            cur, key = new, None
        elif m[2] == "}":
            cur, key = stack.pop(), None
        elif key is None:
            key = m[1]
        else:
            cur[key.lower()] = m[1]
            key = None
    return root


def library(steam, account):
    """Zwraca ({appid: (minuty, ostatnio_grane)}, gry z pamieci podrecznej Steam, gry zainstalowane)."""
    cfg = steam / "userdata" / str(account) / "config"
    data = parse_vdf((cfg / "localconfig.vdf").read_text("utf-8", "replace"))
    apps = data["userlocalconfigstore"]["software"]["valve"]["steam"]["apps"]
    played = {int(a): (int(v.get("playtime", 0)), int(v.get("lastplayed", 0)))
              for a, v in apps.items() if a.isdigit() and isinstance(v, dict) and int(v.get("playtime", 0))}
    cached = {int(p.stem) for p in (cfg / "librarycache").glob("*.json") if p.stem.isdigit()}
    return played, cached, installed(steam)


def installed(steam):
    """Gry zainstalowane na tym komputerze, we wszystkich folderach biblioteki."""
    folders = {steam}
    index = steam / "steamapps" / "libraryfolders.vdf"
    if index.exists():
        entries = parse_vdf(index.read_text("utf-8", "replace")).get("libraryfolders", {})
        folders |= {Path(v["path"].replace("\\\\", "\\")) for v in entries.values()
                    if isinstance(v, dict) and v.get("path")}
    return {int(m[1]) for f in folders for p in (f / "steamapps").glob("appmanifest_*.acf")
            if (m := re.fullmatch(r"appmanifest_(\d+)", p.stem))}


def wishlist(account):
    url = f"https://api.steampowered.com/IWishlistService/GetWishlist/v1/?steamid={account + STEAM_ID_BASE}"
    for i in range(3):  # pusta odpowiedz moze byc chwilowa
        items = fetch_filled(url, lambda d: d).get("response", {}).get("items", [])
        if items or not pause(5):
            break
    if not items:
        warnings.append("Lista zyczen jest pusta lub prywatna - profil oparty tylko na bibliotece, a na liscie "
                        "moga byc gry, ktore juz masz, ale ich nie uruchamiales.")
    return {i["appid"] for i in items}


def details(ids, country):
    out, ids = {}, list(ids)
    for i in range(0, len(ids), 50):
        q = {"ids": [{"appid": a} for a in ids[i:i + 50]],
             "context": {"language": "english", "country_code": country},
             "data_request": {"include_release": True, "include_tag_count": 20,
                              "include_reviews": True, "include_basic_info": True}}
        url = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json=" + \
              urllib.parse.quote(json.dumps(q, separators=(",", ":")))
        for it in fetch_filled(url, lambda d: d["response"].get("store_items")):
            if it.get("success") == 1 and it.get("appid"):
                out[it["appid"]] = it
    return out


def released_since(cutoff, country):
    """(gry od najnowszych do cutoff, czy sprawdzono cale okno)."""
    found, lost = {}, 0
    for start in range(0, 5000, 100):
        url = ("https://store.steampowered.com/search/results/?query&count=100&sort_by=Released_DESC"
               f"&category1=998&infinite=1&l=english&cc={country}&ndl=1&start={start}")
        ids = fetch_filled(url, lambda d: [int(x) for x in re.findall(r'data-ds-appid="(\d+)"', d["results_html"])])
        page = details(ids, country)
        missing = len(set(ids) - set(page))
        if missing > 0.1 * len(set(ids)):
            raise SteamError(f"brak danych o {missing} z {len(set(ids))} gier na stronie wynikow")
        lost += missing
        fresh = {a: d for a, d in page.items()
                 if cutoff <= d.get("release", {}).get("steam_release_date", 0) <= time.time()}
        found.update(fresh)
        if not fresh:
            complete = True
            break
        time.sleep(0.3)
    else:
        complete = False
        warnings.append("Osiagnieto limit stron wyszukiwarki - lista nowosci moze byc niepelna.")
    if lost:
        warnings.append(f"Steam nie podal danych o {lost} nowosciach - pominieto je.")
    return found, complete


def ai_status(appid):
    """(status, tresc deklaracji); status: 'ai', 'czysta' albo 'nieznany'."""
    try:
        page = fetch(f"https://store.steampowered.com/app/{appid}/?l=english", tries=3)
    except (OutOfTime, *NETWORK_ERRORS):
        return "nieznany", ""
    m = re.search(r"<h2>\s*AI Generated Content Disclosure\s*</h2>(.{0,3000})", page, re.I | re.S)
    if m:
        quote = re.search(r"<i>(.*?)</i>", m[1], re.S)
        text = re.sub(r"<[^>]+>|\s+", " ", quote[1] if quote else "")
        return "ai", html.unescape(text).strip()[:200]
    # tylko pelna strona gry (nie bramka wieku ani strona glowna) dowodzi braku deklaracji
    ok = 'id="game_area_description"' in page and f"/app/{appid}" in page
    return ("czysta" if ok else "nieznany"), ""


def tag_vector(item, idf):
    tags = item.get("tags", [])
    top = max((t["weight"] for t in tags), default=0) or 1
    v = {t["tagid"]: math.sqrt(t["weight"] / top) * idf.get(t["tagid"], 1) for t in tags}
    n = math.sqrt(sum(x * x for x in v.values())) or 1
    return {k: x / n for k, x in v.items()}


def check_ai_detector():
    """Bez dzialajacego wykrywania AI kazda gra wygladalaby na czysta, wiec lepiej przerwac."""
    status = ai_status(AI_CANARY)[0]
    if status == "nieznany":
        raise SteamError("nie mozna otworzyc stron gier w sklepie (blokada lub awaria)")
    if status != "ai":
        raise SteamError("test wykrywania AI nie przeszedl - Steam prawdopodobnie zmienil wyglad strony gry")


def window(now, days, batches):
    """Poczatek okna premier. Po spoznionym przebiegu siega do poprzedniego, zeby nie bylo luki."""
    if days:
        return now - days * DAY
    last = batches[-1]["okno_do"] if batches else now
    if last < now - MAX_DAYS * DAY:
        warnings.append(f"Od ostatniego przebiegu minelo ponad {MAX_DAYS} dni - starszych premier nie sprawdzono.")
    elif last < now - MIN_DAYS * DAY - 3600:
        warnings.append(f"Premiery sprawdzono wczesniej w pelni tylko do {time.strftime('%Y-%m-%d', time.localtime(last))}, "
                        "wiec okno wydluzono, zeby niczego nie pominac.")
    return max(now - MAX_DAYS * DAY, min(now - MIN_DAYS * DAY, last))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=75)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--days", type=int)
    mode.add_argument("--mark")
    mode.add_argument("--unmark-last", nargs="?", const="", metavar="RRRR-MM-DD")
    args = ap.parse_args()
    if args.keep < 1 or (args.days is not None and args.days < 1):
        ap.error("--days i --keep musza byc wieksze od zera")
    if args.unmark_last is not None:
        return unmark(args.unmark_last)
    if args.mark is not None:
        return mark(args.mark)
    try:
        collect(args)
    except (SteamError, *NETWORK_ERRORS) as e:
        sys.exit(f"BLAD: {e}. Nie zapisano kandydatow; sprobuj pozniej.")


def collect(args):
    global deadline
    deadline, now = time.monotonic() + TIME_LIMIT, time.time()
    OUT.unlink(missing_ok=True)  # po bledzie nie moze zostac wynik z poprzedniego tygodnia
    batches = load_batches()
    history = {a for b in batches for a in b["gry"]}
    previous = last_saved(batches)
    if previous and now - previous.get("przebieg", previous["okno_do"]) < 6 * DAY:
        day = previous["zapisano"][:10]
        warnings.append(f"Pominieto {len(previous['gry'])} gier zapisanych {day} jako polecone. Jesli ich lista "
                        f"nie dotarla do uzytkownika, cofnij zapis przez --unmark-last {day} i uruchom ponownie.")
    cutoff = window(now, args.days, batches)
    steam, account, country = settings()
    check_ai_detector()
    played, cached, installed_ids = library(steam, account)
    wished = wishlist(account)
    # Steam trzyma w pamieci podrecznej takze gry, ktorych nie masz; kupione znikaja z listy zyczen
    # bez listy zyczen nie da sie ich odroznic, wiec wtedy ta pamiec niczego nie dowodzi
    owned = set(played) | installed_ids | ((cached - wished) if wished else set())
    names = {t["tagid"]: t["name"] for t in
             fetch_filled("https://store.steampowered.com/tagdata/populartags/english", lambda d: d)}
    new, complete = released_since(cutoff, country)
    if not new:
        raise SteamError("wyszukiwarka Steam nie zwrocila zadnych nowosci")
    if len(new) >= 20 and not any(it.get("best_purchase_option") for it in new.values()):
        sys.exit(f"BLAD: Steam nie podaje cen dla kraju {country}. Sprawdz country w config.json.")
    known = details(set(played) | wished, country)

    df = defaultdict(int)
    corpus = list(new.values()) + list(known.values())
    for it in corpus:
        for t in it.get("tags", []):
            df[t["tagid"]] += 1
    idf = {t: math.log(1 + len(corpus) / n) for t, n in df.items()}

    likes = {}
    for a, (minutes, last) in played.items():
        w = math.log1p(minutes / 60)
        likes[a] = w * (1.5 if now - last < 2 * 365 * 86400 else 1)
    for a in wished:
        likes[a] = likes.get(a, 0) + 2.5
    vectors = {a: tag_vector(known[a], idf) for a in likes if a in known}
    if not vectors:
        sys.exit("BLAD: brak gier do porownania - konto nie ma czasu gry ani publicznej listy zyczen. "
                 "Sprawdz account_id w config.json i widocznosc listy zyczen.")
    profile = defaultdict(float)
    for a, v in vectors.items():
        for t, x in v.items():
            profile[t] += likes[a] * x
    norm = math.sqrt(sum(x * x for x in profile.values())) or 1

    early = {a for a, it in new.items() if it["release"].get("is_early_access")}
    scored = []
    for a, it in new.items():
        if a in owned or a in early or str(a) in history or it.get("type", 0) != 0:
            continue
        v = tag_vector(it, idf)
        fit = sum(x * profile.get(t, 0) for t, x in v.items()) / norm
        near = sorted(((sum(x * w.get(t, 0) for t, x in v.items()) * (1 + likes[g] / 10), g)
                       for g, w in vectors.items() if g != a), reverse=True)[:4]
        close = sum(s for s, _ in near) / 4
        r = it.get("reviews", {}).get("summary_filtered", {})
        n, pct = r.get("review_count", 0), r.get("percent_positive", 0)
        quality = (pct / 100 - 0.65) * min(1, math.log10(1 + n) / 3)
        scored.append((fit + close + 0.6 * quality + (5 if a in wished else 0), a, near, n, pct))
    scored.sort(key=lambda s: -s[0])

    kept, ai, unknown = [], [], []
    in_row = 0
    pool = ThreadPoolExecutor(4)  # umiarkowanie, zeby Steam nie zablokowal
    checked = ((row, st) for i in range(0, len(scored), 20)
               for row, st in zip(scored[i:i + 20], pool.map(ai_status, [r[1] for r in scored[i:i + 20]])))
    for (score, a, near, n, pct), (status, quote) in checked:
        it = new[a]
        if time.monotonic() > deadline - 20:  # zapas na trwajace zapytania
            complete = False
            warnings.append(f"Przerwano po {TIME_LIMIT // 60} minutach - sprawdzono tylko czesc nowosci.")
            break
        in_row = in_row + 1 if status == "nieznany" else 0
        if in_row >= MAX_UNKNOWN_IN_ROW:
            pool.shutdown(cancel_futures=True)
            raise SteamError(f"nie udalo sie otworzyc {in_row} stron gier z rzedu (blokada lub awaria)")
        if status != "czysta":
            (ai if status == "ai" else unknown).append({"appid": a, "nazwa": it["name"], "deklaracja": quote,
                                                        "na_liscie_zyczen": a in wished})
            continue
        offer = it.get("best_purchase_option", {})
        rel, info = it["release"], it.get("basic_info", {})
        kept.append({
            "appid": a, "nazwa": it["name"], "url": f"https://store.steampowered.com/app/{a}/",
            "wynik": round(score, 3), "na_liscie_zyczen": a in wished,
            "premiera": time.strftime("%Y-%m-%d", time.localtime(rel["steam_release_date"])),
            "cena": "za darmo" if it.get("is_free") else offer.get("formatted_final_price", "brak ceny"),
            "znizka_proc": offer.get("discount_pct", 0), "recenzje": n, "pozytywne_proc": pct,
            "tagi": [names.get(t["tagid"], str(t["tagid"])) for t in it.get("tags", [])[:10]],
            "opis": html.unescape(info.get("short_description", "")),
            "tworcy": [d["name"] for d in info.get("developers", [])],
            "podobne_u_ciebie": [
                {"nazwa": known[g]["name"],
                 "skad": f"biblioteka, {played[g][0] / 60:.0f} h" if g in played
                 else "biblioteka" if g in owned else "lista życzeń"} for _, g in near],
        })
        if len(kept) >= args.keep:
            break
    pool.shutdown(cancel_futures=True)
    if scored and not kept:
        raise SteamError("zadna nowosc nie przeszla sprawdzenia AI")
    missed = [u["nazwa"] for u in unknown if u["na_liscie_zyczen"]]
    if missed:
        warnings.append("Nie udalo sie sprawdzic gier z listy zyczen: " + ", ".join(missed))
    # niepelny przebieg nie przesuwa daty, od ktorej zacznie sie nastepne szukanie
    if missed or (not wished and batches and batches[-1].get("lista_zyczen")):
        complete = False
    last = batches[-1]["okno_do"] if batches else cutoff
    covered_to = now if complete and (not args.days or not batches or cutoff <= last) else last
    if len(unknown) > 0.05 * (len(kept) + len(ai) + len(unknown)):
        warnings.append(f"Nie udalo sie sprawdzic {len(unknown)} gier - lista moze pomijac dobre tytuly.")
    top = sorted((a for a in played if a in known), key=lambda a: -played[a][0])[:40]
    recent = sorted((a for a in played if a in known), key=lambda a: -played[a][1])[:20]
    result = {
        "wygenerowano": time.strftime("%Y-%m-%d %H:%M"), "przebieg": now, "okno_od_czas": cutoff, "okno_do": covered_to,
        "okno_od": time.strftime("%Y-%m-%d %H:%M", time.localtime(cutoff)), "dni": round((now - cutoff) / DAY, 1),
        "poprzedni_zapis": {"dzien": previous["zapisano"][:10], "gier": len(previous["gry"])} if previous else None,
        "ostrzezenia": warnings,
        "statystyki": {"nowe_gry": len(new), "pominiete_wczesny_dostep": len(early),
                       "pominiete_posiadane": len(owned & set(new)),
                       "sprawdzone_pod_katem_ai": len(kept) + len(ai) + len(unknown),
                       "odrzucone_ai": len(ai), "nie_dalo_sie_sprawdzic_ai": len(unknown),
                       "gry_z_czasem_gry": len(played), "lista_zyczen": len(wished)},
        "odrzucone_ai": ai, "nie_dalo_sie_sprawdzic_ai": unknown,
        "profil": {"ulubione_tagi": [names.get(t, str(t)) for t, _ in
                                     sorted(profile.items(), key=lambda p: -p[1])[:25]],
                   "najdluzej_grane": [f"{known[a]['name']} ({played[a][0] // 60} h)" for a in top],
                   "ostatnio_grane": [known[a]["name"] for a in recent],
                   "z_listy_zyczen": [known[a]["name"] for a in wished if a in known][:60]},
        "kandydaci": kept}
    save(OUT, result)
    print(json.dumps(result["statystyki"], ensure_ascii=False), "\nOstrzezenia:", warnings, "\nZapisano:", OUT)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
