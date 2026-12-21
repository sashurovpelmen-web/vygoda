import json, os, statistics, time
import requests
from bs4 import BeautifulSoup

# ---------- НАСТРОЙКИ ----------
# Вставь ссылки поиска с Авито (настрой фильтры на avito.ru и скопируй ссылку).
# Лучше отдельная ссылка на каждую модель/серию: так цена сравнивается честно.
SEARCH_URLS = [
    "https://www.avito.ru/moskva_i_mo/telefony/mobilnye_telefony/apple-ASgBAgICAkS0wA3OqzmwwQ2I_Dc?context=H4sIAAAAAAAA_yyRzW7aQBSFXwXNglUV_IdrD0JVFkmAlritaChsrMEeg_mxicdQnCgSkG4qoi76AH2BbtJKqEhpqJQnuPeNonGY1Z0zM-ccfcOoSa8FLVPi-XwxJRVBLYsS-IEb-I1LuIdH3BTwK-zgAe9wjUvcvCrgCvawxzX8gS2ucSUnvMXv-A12sC3AX7iH_7iEPa7wtvD0K3w_iCP-9HAk_V_LrHEYjQSpMKrS65AqFUY12cOgJOWLVF5TTUrgJ67hH2zhEXa4xjup65TMkrGcNN2kJJkdsXmYxrRUUkthyieiJDhLvMGbyxlPsupLdNFjKe_HSVb3q5ZR9OJIxlRrhqgfH5b75dQ5fldzO604c6L0yhmeaE7YGPb0RtZtnyusbc9a7QuFndmj-jA_V52wcdVtn2YdbRB4k4sR-9wYd_QPoaM3zWaradYn53MvktrHuTdS592zT6GjjcxmK7XfNmsnTDFkdHEceywN46juV01NLRtKcZpwwaM0V1vZlFcFT6akcnMjqE1JkMQTd8r6_MAzCMcpT0SOTaNExLPE424OQGomJS8Y5KZMycIV_ZyxoVASaHbPZD0r6HGDM64GvqJqthYYpqKrvs19bimcWV5urhweu7LB4TfEpSz2HAAA__-3mBPKSQIAAA&f=ASgBAgECAkS0wA3OqzmwwQ2I_DcBRcaaDBV7ImZyb20iOjAsInRvIjoxNTAwMH0&moreExpensive=0&presentationType=serp&radius=0&s=104&user=1",
]

CHEAP_RATIO = 0.85    # дешевле средней на 15%+ -> выгодно
REPAIR_RATIO = 0.75   # разбитые берём, если дешевле средней на 25%+
KEEP = 400            # сколько объявлений хранить в ленте
MAX_PUSH = 15         # лимит уведомлений за один запуск

GOOD_WORDS = ["идеал", "как нов", "полный комплект", "чек", "гарантия",
              "без царапин", "акб 9", "акб 100", "ростест", "не вскрывался"]
BROKEN_WORDS = ["разбит", "трещин", "не включа", "запчаст", "после воды",
                "битый", "на разбор", "не заряжа", "дефект", "полос"]
# Отсекаем всегда: перепродать нельзя или это не продажа.
SKIP_WORDS = ["icloud", "айклауд", "блокир", "рассрочк", "аренд", "кредит"]
# --------------------------------

TOPIC = os.environ.get("NTFY_TOPIC", "")
DATA_FILE = "data.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
}


def load():
    try:
        return json.load(open(DATA_FILE))
    except Exception:
        return {"updated": 0, "items": []}


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code != 200 or "captcha" in r.text.lower()[:3000]:
        print("Блок/капча:", r.status_code, url)
        return []
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for it in soup.select('[data-marker="item"]'):
        a = it.select_one('[data-marker="item-title"]') or it.find("a", href=True)
        if not a or not a.get("href"):
            continue
        pt = it.select_one('meta[itemprop="price"]')
        try:
            price = int(pt["content"]) if pt else 0
        except Exception:
            price = 0
        title = (it.select_one('[itemprop="name"]') or a).get_text(" ", strip=True)
        dt = it.select_one('[class*="description"]') or it.select_one('meta[itemprop="description"]')
        desc = ""
        if dt:
            desc = dt.get("content") or dt.get_text(" ", strip=True)
        img = ""
        im = it.find("img")
        if im:
            img = im.get("src") or ""
            if not img and im.get("srcset"):
                img = im["srcset"].split(",")[0].split(" ")[0]
        items.append({
            "id": str(it.get("data-item-id") or a["href"]),
            "title": title, "price": price, "desc": desc[:350],
            "url": "https://www.avito.ru" + a["href"].split("?")[0],
            "img": img,
        })
    return items


def push(i):
    """Уведомление через ntfy.sh (бесплатно, приложение ntfy на телефоне)."""
    if not TOPIC:
        return
    price = f"{i['price']:,} ₽".replace(",", " ") if i["price"] else "цена не указана"
    if i["cat"] == "deal":
        head = f"🔥 −{i['discount']}% · {price}"
    elif i["cat"] == "repair":
        head = f"🔧 Под ремонт −{i['discount']}% · {price}"
    else:
        head = f"⭐ Хорошее состояние · {price}"
    body = {"topic": TOPIC, "title": head, "message": i["title"] + ("\n" + i["desc"] if i["desc"] else ""),
            "click": i["url"]}
    if i["img"]:
        body["attach"] = i["img"]
    try:
        requests.post("https://ntfy.sh", json=body, timeout=30)
    except Exception as e:
        print("ntfy error", e)
    time.sleep(1)


def main():
    data = load()
    known = {i["id"] for i in data["items"]}
    first_run = not known
    fresh = []

    for url in SEARCH_URLS:
        items = fetch(url)
        prices = [i["price"] for i in items if i["price"] > 0]
        median = statistics.median(prices) if len(prices) >= 5 else None
        for i in items:
            if i["id"] in known:
                continue
            low = (i["title"] + " " + i["desc"]).lower()
            if any(w in low for w in SKIP_WORDS):
                continue
            broken = any(w in low for w in BROKEN_WORDS)
            good = any(w in low for w in GOOD_WORDS)
            ratio = (i["price"] / median) if (median and i["price"] > 0) else None
            if broken:
                if ratio is None or ratio > REPAIR_RATIO:
                    continue
                cat = "repair"
            elif ratio is not None and ratio <= CHEAP_RATIO:
                cat = "deal"
            elif good:
                cat = "good"
            else:
                continue
            i.update({
                "cat": cat,
                "median": int(median) if median else 0,
                "discount": round((1 - ratio) * 100) if ratio else 0,
                "ts": int(time.time()),
            })
            fresh.append(i)
        time.sleep(3)

    if not first_run:
        for i in fresh[:MAX_PUSH]:
            push(i)

    data["items"] = (fresh + data["items"])[:KEEP]
    data["updated"] = int(time.time())
    json.dump(data, open(DATA_FILE, "w"), ensure_ascii=False)
    print("Новых в ленту:", len(fresh))


if __name__ == "__main__":
    main()
