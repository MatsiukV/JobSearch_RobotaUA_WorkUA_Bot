import datetime as dt, html, json, os, pathlib, re, time
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup

SLUG, CITY, PAGES = "mykolaiv_nk", 15, 5
MONTHS = "січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня".split()
TODAY = dt.datetime.now(ZoneInfo("Europe/Kyiv")).date()

s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"

def get(url):
    r = s.get(url, timeout=30)
    r.raise_for_status()
    time.sleep(0.5)
    return r

def clean(node):
    return " ".join(node.get_text(" ").split()) if node else ""

def work_ua():
    for p in range(1, PAGES + 1):
        page = BeautifulSoup(get(f"https://www.work.ua/jobs-{SLUG}/?sort=date&page={p}").text, "html.parser")
        cards = page.select(".job-link")
        if not cards and p == 1:
            raise RuntimeError("немає карток (капча або нова верстка)")
        for c in cards:
            a = c.select_one("h2 a")
            if not a:
                continue
            num = re.search(r"/jobs/(\d+)", a["href"])
            if not num:
                continue
            m = re.search(r"від (\d+) (\S+) (\d{4})", a.get("title", ""))
            icon = c.select_one(".glyphicon-company")
            company = clean(icon.parent.select_one(".strong-600")) if icon else ""
            pay = next((clean(e) for e in c.select(".strong-600") if "грн" in e.get_text()), "")
            yield dict(id="w" + num[1], url=f"https://www.work.ua/jobs/{num[1]}/", title=clean(a),
                       company=company, text=clean(c.select_one("p.ellipsis")), pay=pay,
                       date=dt.date(int(m[3]), MONTHS.index(m[2]) + 1, int(m[1])) if m else TODAY)

def robota_ua():
    for p in range(PAGES):
        docs = get(f"https://api.robota.ua/vacancy/search?cityId={CITY}&page={p}&count=40&sortBy=Date").json().get("documents")
        if not docs:
            break
        for v in docs:
            pay = v.get("salaryFrom") or v.get("salary")
            yield dict(id=f"r{v['id']}", url=f"https://robota.ua/company{v['notebookId']}/vacancy{v['id']}",
                       title=v["name"], company=v.get("companyName") or "", text=v.get("shortDescription") or "",
                       pay=f"{pay} грн" if pay else "",
                       date=dt.date.fromisoformat(v["date"][:10]) if v.get("date") else TODAY)

def military(v, words):
    t = f"{v['title']} {v['company']} {v['text']}".lower()
    t = re.sub(r"військово[- ]?облік\w*|військов\w+ (квит|облік|зобов)\w*", "", t)
    return any(re.search(r"(?<!\w)" + re.escape(w), t) for w in words)

def token():
    m = re.search(r"\d{6,}:[\w-]{30,}", os.environ.get("TG_TOKEN", ""))
    if not m:
        raise SystemExit("TG_TOKEN: у секреті немає токена виду 123456:AA... (порожній або вставлено не те)")
    return m[0]

def send(text):
    r = requests.post(f"https://api.telegram.org/bot{token()}/sendMessage", timeout=30,
                      json={"chat_id": os.environ["TG_CHAT"].strip(), "text": text, "parse_mode": "HTML",
                            "link_preview_options": {"is_disabled": True}})
    if not r.ok:  # без URL у помилці, бо в ньому токен
        raise SystemExit(f"Telegram: {r.status_code} {r.text}")

def main():
    check = requests.get(f"https://api.telegram.org/bot{token()}/getMe", timeout=30)
    if not check.ok:
        raise SystemExit("TG_TOKEN: Telegram не визнає цей токен (старий або скопійований не повністю)")
    words = [w.strip().lower() for w in pathlib.Path("stopwords.txt").read_text("utf-8").splitlines() if w.strip()]
    path = pathlib.Path("seen.json")
    seen = json.loads(path.read_text()) if path.exists() else {}
    new, errors = {}, []
    for name, source in (("work.ua", work_ua), ("robota.ua", robota_ua)):
        try:
            for v in source():
                if v["id"] not in seen and v["date"] >= TODAY - dt.timedelta(days=1) and not military(v, words):
                    new[v["id"]] = v
        except Exception as e:
            errors.append(f"{name}: {e}")
    items = list(new.values())[:40]
    for i in range(0, len(items), 8):
        part = items[i:i + 8]
        send("\n\n".join(
            f'<a href="{v["url"]}">{html.escape(v["title"][:150])}</a>\n'
            + html.escape(", ".join(x for x in (v["company"][:100], v["pay"]) if x)) for v in part))
        seen.update({v["id"]: str(TODAY) for v in part})
        path.write_text(json.dumps(seen))
        time.sleep(1)
    old = str(TODAY - dt.timedelta(days=30))
    path.write_text(json.dumps({k: d for k, d in seen.items() if d >= old}))
    if errors:
        send(html.escape("Не вдалося зібрати. " + "; ".join(errors))[:3000])

main()
