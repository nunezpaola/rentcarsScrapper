from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import itertools
import time
import random
import re
import pandas as pd

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


# ============================================================
# CONFIG
# ============================================================

TZ = ZoneInfo("America/Argentina/Buenos_Aires")

PICKUP_POINTS = {
    "aeropuerto_bariloche": 2793,
    "centro_bariloche": 98788,
}

# Parametros de la ventana de búsqueda
WINDOW_START = datetime(2026, 5, 28, 0, 0, tzinfo=TZ)
WINDOW_END = datetime(2026, 5, 31, 23, 59, tzinfo=TZ)

# Restricciones
MIN_DURATION = timedelta(days=2)

# Horarios candidatos
PICKUP_HOURS = [
    (7, 0),
    (7, 30),
    (8, 0),
    (8, 30),
    (9, 0),
    (9, 30),
    (10, 0),
    (10, 30),
    (11, 0)
]

DROPOFF_HOURS = [
    (17, 30),
    (18, 0),
    (18, 30),
    (19, 0),
    (19, 30),
    (20, 0),
    (20, 30),
    (21, 0),
    (21, 30),
    (22, 0)
]

OUTPUT_DIR = Path("rentcars_output")
OUTPUT_DIR.mkdir(exist_ok=True)

RESULTS_CSV = OUTPUT_DIR / "rentcars_results.csv"
TEXT_DIR = OUTPUT_DIR / "texts"
TEXT_DIR.mkdir(exist_ok=True)

# Para testear primero, usar un número chico. None para correr todo.
MAX_URLS = None

# Pausa entre requests
MIN_SLEEP = 3
MAX_SLEEP = 7


# ============================================================
# HELPERS
# ============================================================

def daterange(start_dt, end_dt):
    current = start_dt.date()
    end = end_dt.date()

    while current <= end:
        yield current
        current += timedelta(days=1)


def to_ts(dt: datetime) -> int:
    return int(dt.timestamp())


def is_time_strictly_after(dt: datetime, hour: int, minute: int) -> bool:
    return (dt.hour, dt.minute) > (hour, minute)


def build_url(
    pickup_point: int,
    dropoff_point: int,
    pickup_dt: datetime,
    dropoff_dt: datetime,
) -> str:
    pickup_ts = to_ts(pickup_dt)
    dropoff_ts = to_ts(dropoff_dt)

    return (
        "https://www.rentcars.com/es-ar/booking/list/"
        f"{pickup_point}-{pickup_ts}-{dropoff_point}-{dropoff_ts}-0-0-0-0-0-0-0-0"
    )


def generate_candidates() -> list[dict]:
    candidates = []

    for pickup_name, pickup_point in PICKUP_POINTS.items():
        dropoff_name = pickup_name
        dropoff_point = pickup_point

        for pickup_date, dropoff_date in itertools.product(
            daterange(WINDOW_START, WINDOW_END),
            daterange(WINDOW_START, WINDOW_END),
        ):
            for ph, pm in PICKUP_HOURS:
                for dh, dm in DROPOFF_HOURS:

                    pickup_dt = datetime(
                        pickup_date.year,
                        pickup_date.month,
                        pickup_date.day,
                        ph,
                        pm,
                        tzinfo=TZ,
                    )

                    dropoff_dt = datetime(
                        dropoff_date.year,
                        dropoff_date.month,
                        dropoff_date.day,
                        dh,
                        dm,
                        tzinfo=TZ,
                    )

                    if pickup_dt < WINDOW_START:
                        continue

                    if dropoff_dt > WINDOW_END:
                        continue

                    if dropoff_dt - pickup_dt < MIN_DURATION:
                        continue

                    url = build_url(
                        pickup_point=pickup_point,
                        dropoff_point=dropoff_point,
                        pickup_dt=pickup_dt,
                        dropoff_dt=dropoff_dt,
                    )

                    candidates.append({
                        "pickup_name": pickup_name,
                        "pickup_point": pickup_point,
                        "dropoff_name": dropoff_name,
                        "dropoff_point": dropoff_point,
                        "pickup_dt": pickup_dt,
                        "dropoff_dt": dropoff_dt,
                        "duration_hours": (dropoff_dt - pickup_dt).total_seconds() / 3600,
                        "url": url,
                    })

    return candidates


def normalize_text(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_price_signals(text: str) -> dict:
    """
    No sabemos todavía el formato exacto de Rentcars.
    Buscamos señales flexibles.
    """

    normalized = normalize_text(text)

    # Ejemplos posibles:
    # AR$ 123.456
    # $ 123.456
    # USD 120
    # US$ 120
    price_patterns = [
        r"AR\$ ?[\d\.\,]+",
        r"\$ ?[\d\.\,]+",
        r"USD ?[\d\.\,]+",
        r"US\$ ?[\d\.\,]+",
    ]

    prices = []

    for pattern in price_patterns:
        prices.extend(re.findall(pattern, normalized, flags=re.IGNORECASE))

    # Palabras útiles para diagnosticar
    keywords = [
        "Localiza",
        "Hertz",
        "Alamo",
        "Europcar",
        "Budget",
        "Avis",
        "rentadora",
        "proveedor",
        "económico",
        "compacto",
        "intermedio",
        "SUV",
        "manual",
        "automático",
        "no encontramos",
        "sin resultados",
        "no hay disponibilidad",
    ]

    found_keywords = [
        kw for kw in keywords
        if kw.lower() in normalized.lower()
    ]

    return {
        "prices_found": prices[:20],
        "n_prices_found": len(prices),
        "keywords_found": found_keywords,
        "text_sample": normalized[:1000],
    }


def fetch_rentcars_page(page, url: str) -> dict:
    try:
        response = page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=60_000,
        )

        status = response.status if response else None

        # Espera adicional porque la web puede cargar resultados vía JS
        try:
            page.wait_for_load_state("networkidle", timeout=30_000)
        except PlaywrightTimeoutError:
            pass

        # Espera humana adicional
        page.wait_for_timeout(5_000)

        body_text = page.locator("body").inner_text(timeout=20_000)
        body_text = normalize_text(body_text)

        title = page.title()

        return {
            "ok": True,
            "status": status,
            "title": title,
            "body_text": body_text,
            "error": None,
        }

    except Exception as e:
        return {
            "ok": False,
            "status": None,
            "title": None,
            "body_text": "",
            "error": repr(e),
        }


def save_text_file(index: int, text: str) -> str:
    path = TEXT_DIR / f"page_{index:05d}.txt"
    path.write_text(text, encoding="utf-8")
    return str(path)


def load_existing_results() -> pd.DataFrame:
    if RESULTS_CSV.exists():
        return pd.read_csv(RESULTS_CSV)
    return pd.DataFrame()


# ============================================================
# MAIN
# ============================================================

def main():
    candidates = generate_candidates()

    print(f"Combinaciones generadas: {len(candidates)}")

    if MAX_URLS is not None:
        candidates = candidates[:MAX_URLS]
        print(f"Corriendo solo primeras {len(candidates)} combinaciones por MAX_URLS={MAX_URLS}")

    existing = load_existing_results()

    already_done_urls = set()
    if not existing.empty and "url" in existing.columns:
        already_done_urls = set(existing["url"].dropna().unique())

    rows = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
        )

        context = browser.new_context(
            locale="es-AR",
            timezone_id="America/Argentina/Buenos_Aires",
            viewport={"width": 1366, "height": 768},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            ),
        )

        page = context.new_page()

        for i, candidate in enumerate(candidates, start=1):
            url = candidate["url"]

            if url in already_done_urls:
                print(f"[{i}/{len(candidates)}] Ya procesada, salteando.")
                continue

            print("=" * 100)
            print(f"[{i}/{len(candidates)}]")
            print(f"{candidate['pickup_name']} -> {candidate['dropoff_name']}")
            print(f"{candidate['pickup_dt']} -> {candidate['dropoff_dt']}")
            print(url)

            fetched = fetch_rentcars_page(page, url)
            signals = extract_price_signals(fetched["body_text"])

            text_path = save_text_file(i, fetched["body_text"])

            row = {
                **candidate,
                "pickup_dt": candidate["pickup_dt"].isoformat(),
                "dropoff_dt": candidate["dropoff_dt"].isoformat(),
                "ok": fetched["ok"],
                "status": fetched["status"],
                "error": fetched["error"],
                "n_prices_found": signals["n_prices_found"],
                "prices_found": " | ".join(signals["prices_found"]),
                "text_path": text_path,
            }

            rows.append(row)

            print(f"OK: {row['ok']}")
            print(f"Status: {row['status']}")
            print(f"Precios encontrados: {row['n_prices_found']}")

            # Guardado incremental, por si se corta
            partial = pd.DataFrame(rows)

            if existing.empty:
                output = partial
            else:
                output = pd.concat([existing, partial], ignore_index=True)

            output.to_csv(RESULTS_CSV, index=False)

            sleep_time = random.uniform(MIN_SLEEP, MAX_SLEEP)
            print(f"Sleep {sleep_time:.1f}s")
            time.sleep(sleep_time)

        context.close()
        browser.close()

    print("=" * 100)
    print(f"Listo. Resultados en: {RESULTS_CSV}")


if __name__ == "__main__":
    main()