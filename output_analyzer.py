from pathlib import Path
import re
import pandas as pd
from pathlib import Path
import re
import pandas as pd
import matplotlib.pyplot as plt

# ============================================================
# CONFIG
# ============================================================

RESULTS_CSV = Path("rentcars_output/rentcars_results.csv")
OUTPUT_DIR = Path("rentcars_output/analysis")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
PLOTS_DIR = OUTPUT_DIR / "plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# HELPERS
# ============================================================

def parse_price_value(price_text):
    if pd.isna(price_text):
        return None

    s = str(price_text).strip()
    s = re.sub(r"[^\d\.,]", "", s)

    if not s:
        return None

    # Formato argentino: 169.636,77
    if "," in s and "." in s:
        s = s.replace(".", "")
        s = s.replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif "." in s:
        parts = s.split(".")
        if len(parts[-1]) == 3:
            s = s.replace(".", "")

    try:
        return float(s)
    except ValueError:
        return None


def extract_total_price_from_text_path(text_path):
    """
    Busca el precio total real en el texto completo de la página.
    Evita cashback y precio por día.

    Devuelve el menor precio total encontrado entre autos.
    """
    if pd.isna(text_path) or not Path(str(text_path)).exists():
        return None

    text = Path(str(text_path)).read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r"\s+", " ", text.replace("\xa0", " "))

    # Eliminamos importes de cashback: "$ 12.212,84 Cashback"
    text_no_cashback = re.sub(
        r"\$ ?[\d\.\,]+\s*Cashback",
        " ",
        text,
        flags=re.IGNORECASE,
    )

    # Eliminamos precios por día: "$ 56.545,59/día"
    text_no_cashback = re.sub(
        r"\$ ?[\d\.\,]+\s*/\s*d[ií]a",
        " ",
        text_no_cashback,
        flags=re.IGNORECASE,
    )

    # Patrón típico visible:
    # $ 169.636,77 Por 3 días
    pattern_total_before_days = re.compile(
        r"\$ ?([\d\.\,]+)\s+Por\s+\d+\s+d[ií]as",
        flags=re.IGNORECASE,
    )

    values = []
    for match in pattern_total_before_days.finditer(text_no_cashback):
        value = parse_price_value(match.group(1))
        if value is not None:
            values.append(value)

    if values:
        return min(values)

    # Fallback: buscar precios grandes, excluyendo cashback y por día.
    # Esto es menos fino, pero evita agarrar 12k si los autos están 160k+.
    all_prices = re.findall(
        r"\$ ?([\d\.\,]+)",
        text_no_cashback,
        flags=re.IGNORECASE,
    )

    parsed = []
    for p in all_prices:
        value = parse_price_value(p)
        if value is not None:
            parsed.append(value)

    # Heurística: para alquiler de 2+ días, ignoramos valores chicos.
    # Ajustá este piso si buscás otro país/moneda.
    parsed = [v for v in parsed if v >= 50_000]

    if not parsed:
        return None

    return min(parsed)



def extract_n_unique_prices(prices_found):
    if pd.isna(prices_found) or str(prices_found).strip() == "":
        return 0

    prices = [p.strip() for p in str(prices_found).split("|") if p.strip()]
    return len(set(prices))


def show_section(title):
    print()
    print("=" * 100)
    print(title)
    print("=" * 100)

def save_current_plot(filename):
    plt.tight_layout()
    plt.savefig(PLOTS_DIR / filename, dpi=150, bbox_inches="tight")
    plt.close()


def safe_numeric(series):
    return pd.to_numeric(series, errors="coerce")

def plot_heatmap_from_pivot(pivot_df, title, xlabel, ylabel, filename):
    if pivot_df.empty:
        return

    fig, ax = plt.subplots(figsize=(12, 8))
    im = ax.imshow(pivot_df.values, aspect="auto")

    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)

    ax.set_xticks(range(len(pivot_df.columns)))
    ax.set_xticklabels([str(c) for c in pivot_df.columns], rotation=45, ha="right")

    ax.set_yticks(range(len(pivot_df.index)))
    ax.set_yticklabels([str(i) for i in pivot_df.index])

    cbar = plt.colorbar(im, ax=ax)
    cbar.set_label("Precio mínimo mediano")

    save_current_plot(filename)
# ============================================================
# LOAD
# ============================================================

df = pd.read_csv(RESULTS_CSV)

# Fechas
df["pickup_dt"] = pd.to_datetime(df["pickup_dt"], errors="coerce")
df["dropoff_dt"] = pd.to_datetime(df["dropoff_dt"], errors="coerce")

# Booleanos
if "ok" in df.columns:
    df["ok"] = df["ok"].astype(str).str.lower().isin(["true", "1", "yes"])

# Métricas de precios
if "prices_found" in df.columns:
    df["n_unique_prices"] = df["prices_found"].apply(extract_n_unique_prices)
else:
    df["n_unique_prices"] = 0

if "text_path" in df.columns:
    df["min_price"] = df["text_path"].apply(extract_total_price_from_text_path)
else:
    df["min_price"] = None

if "n_prices_found" not in df.columns:
    df["n_prices_found"] = df["n_unique_prices"]

# Variables útiles
df["pickup_date"] = df["pickup_dt"].dt.date
df["dropoff_date"] = df["dropoff_dt"].dt.date
df["pickup_hour"] = df["pickup_dt"].dt.strftime("%H:%M")
df["dropoff_hour"] = df["dropoff_dt"].dt.strftime("%H:%M")

df["route"] = df["pickup_name"].astype(str) + " -> " + df["dropoff_name"].astype(str)
df["has_prices"] = df["n_prices_found"].fillna(0).astype(float) > 0
df["has_min_price"] = df["min_price"].notna()

df["min_price"] = safe_numeric(df["min_price"])
df["duration_hours"] = safe_numeric(df["duration_hours"])
if "status" in df.columns:
    df["status"] = df["status"].astype(str)

# ============================================================
# GENERAL METRICS
# ============================================================

show_section("MÉTRICAS GENERALES")

total = len(df)
ok_count = int(df["ok"].sum()) if "ok" in df.columns else None
with_prices = int(df["has_prices"].sum())
with_min_price = int(df["has_min_price"].sum())

print(f"Filas totales: {total}")

if ok_count is not None:
    print(f"Requests OK: {ok_count} ({ok_count / total:.1%})")
    print(f"Requests fallidos: {total - ok_count} ({(total - ok_count) / total:.1%})")

print(f"Filas con algún precio detectado: {with_prices} ({with_prices / total:.1%})")
print(f"Filas con precio mínimo parseable: {with_min_price} ({with_min_price / total:.1%})")

if "status" in df.columns:
    print()
    print("Status codes:")
    print(df["status"].value_counts(dropna=False).to_string())

if "error" in df.columns:
    errors = df[df["error"].notna() & (df["error"].astype(str).str.strip() != "")]
    print()
    print(f"Errores no vacíos: {len(errors)}")
    if len(errors) > 0:
        print(errors["error"].value_counts().head(10).to_string())


# ============================================================
# COVERAGE BY ROUTE
# ============================================================

show_section("COBERTURA POR RUTA")

route_summary = (
    df.groupby("route", dropna=False)
    .agg(
        n=("url", "count"),
        ok=("ok", "sum") if "ok" in df.columns else ("url", "count"),
        with_prices=("has_prices", "sum"),
        with_min_price=("has_min_price", "sum"),
        avg_n_prices=("n_prices_found", "mean"),
        min_price=("min_price", "min"),
        median_min_price=("min_price", "median"),
    )
    .reset_index()
)

route_summary["pct_with_prices"] = route_summary["with_prices"] / route_summary["n"]
route_summary["pct_with_min_price"] = route_summary["with_min_price"] / route_summary["n"]

print(route_summary.sort_values(["pct_with_prices", "min_price"], ascending=[False, True]).to_string(index=False))


# ============================================================
# BEST OPTIONS
# ============================================================

show_section("MEJORES OPCIONES POR PRECIO MÍNIMO DETECTADO")

best = (
    df[df["has_min_price"]]
    .sort_values(["min_price", "duration_hours"], ascending=[True, False])
    .copy()
)

cols = [
    "pickup_name",
    "dropoff_name",
    "pickup_dt",
    "dropoff_dt",
    "duration_hours",
    "min_price",
    "n_prices_found",
    "n_unique_prices",
    "url",
]

available_cols = [c for c in cols if c in best.columns]

if best.empty:
    print("No hay precios parseables todavía.")
else:
    print(best[available_cols].head(20).to_string(index=False))


# ============================================================
# BEST BY ROUTE
# ============================================================

show_section("MEJOR OPCIÓN POR RUTA")

if best.empty:
    print("No hay precios parseables todavía.")
else:
    idx = best.groupby("route")["min_price"].idxmin()
    best_by_route = best.loc[idx].sort_values("min_price")

    cols = [
        "route",
        "pickup_dt",
        "dropoff_dt",
        "duration_hours",
        "min_price",
        "n_prices_found",
        "url",
    ]

    available_cols = [c for c in cols if c in best_by_route.columns]
    print(best_by_route[available_cols].to_string(index=False))


# ============================================================
# METRICS BY PICKUP / DROPOFF HOUR
# ============================================================

show_section("PRECIOS POR HORARIO DE SALIDA")

if best.empty:
    print("No hay precios parseables todavía.")
else:
    pickup_hour_summary = (
        df[df["has_min_price"]]
        .groupby("pickup_hour")
        .agg(
            n=("url", "count"),
            min_price=("min_price", "min"),
            median_price=("min_price", "median"),
            avg_price=("min_price", "mean"),
        )
        .reset_index()
        .sort_values("min_price")
    )

    print(pickup_hour_summary.to_string(index=False))


show_section("PRECIOS POR HORARIO DE DEVOLUCIÓN")

if best.empty:
    print("No hay precios parseables todavía.")
else:
    dropoff_hour_summary = (
        df[df["has_min_price"]]
        .groupby("dropoff_hour")
        .agg(
            n=("url", "count"),
            min_price=("min_price", "min"),
            median_price=("min_price", "median"),
            avg_price=("min_price", "mean"),
        )
        .reset_index()
        .sort_values("min_price")
    )

    print(dropoff_hour_summary.to_string(index=False))


# ============================================================
# FAILED / EMPTY CASES
# ============================================================

show_section("CASOS SIN PRECIOS")

no_prices = df[~df["has_prices"]].copy()

cols = [
    "pickup_name",
    "dropoff_name",
    "pickup_dt",
    "dropoff_dt",
    "duration_hours",
    "ok",
    "status",
    "error",
    "text_path",
    "url",
]

available_cols = [c for c in cols if c in no_prices.columns]

print(f"Filas sin precios: {len(no_prices)}")
print(no_prices[available_cols].head(20).to_string(index=False))


# ============================================================
# SAVE OUTPUTS
# ============================================================

df.to_csv(OUTPUT_DIR / "rentcars_results_enriched.csv", index=False)
route_summary.to_csv(OUTPUT_DIR / "route_summary.csv", index=False)

if not best.empty:
    best[available_cols if False else best.columns].to_csv(
        OUTPUT_DIR / "best_options.csv",
        index=False,
    )

    best_by_route.to_csv(
        OUTPUT_DIR / "best_by_route.csv",
        index=False,
    )

print()
print("=" * 100)
print("Archivos generados")
print("=" * 100)
print(OUTPUT_DIR / "rentcars_results_enriched.csv")
print(OUTPUT_DIR / "route_summary.csv")

if not best.empty:
    print(OUTPUT_DIR / "best_options.csv")
    print(OUTPUT_DIR / "best_by_route.csv")

# ============================================================
# PLOTS
# ============================================================

show_section("GENERANDO GRÁFICOS")

priced_df = df[df["has_min_price"]].copy()

# ------------------------------------------------------------
# 1. Cantidad de URLs por ruta
# ------------------------------------------------------------
route_counts = (
    df.groupby("route")
    .size()
    .sort_values(ascending=False)
)

if not route_counts.empty:
    plt.figure(figsize=(10, 6))
    route_counts.plot(kind="bar")
    plt.title("Cantidad de búsquedas por ruta")
    plt.xlabel("Ruta")
    plt.ylabel("Cantidad")
    plt.xticks(rotation=45, ha="right")
    save_current_plot("01_route_counts.png")

# ------------------------------------------------------------
# 2. % de rutas con precio parseable
# ------------------------------------------------------------
if not route_summary.empty:
    route_pct = (
        route_summary
        .sort_values("pct_with_min_price", ascending=False)
        .set_index("route")["pct_with_min_price"]
    )

    plt.figure(figsize=(10, 6))
    route_pct.plot(kind="bar")
    plt.title("Porcentaje de búsquedas con precio parseable por ruta")
    plt.xlabel("Ruta")
    plt.ylabel("Porcentaje")
    plt.xticks(rotation=45, ha="right")
    save_current_plot("02_pct_with_price_by_route.png")

# ------------------------------------------------------------
# 3. Distribución de precio mínimo
# ------------------------------------------------------------
if not priced_df.empty:
    plt.figure(figsize=(10, 6))
    priced_df["min_price"].dropna().plot(kind="hist", bins=30)
    plt.title("Distribución del precio mínimo")
    plt.xlabel("Precio mínimo")
    plt.ylabel("Frecuencia")
    save_current_plot("03_min_price_distribution.png")

# ------------------------------------------------------------
# 4. Precio mínimo por ruta (boxplot)
# ------------------------------------------------------------
if not priced_df.empty and priced_df["route"].nunique() > 0:
    route_order = (
        priced_df.groupby("route")["min_price"]
        .median()
        .sort_values()
        .index
    )

    data = [
        priced_df.loc[priced_df["route"] == route, "min_price"].dropna()
        for route in route_order
    ]

    if len(data) > 0:
        plt.figure(figsize=(10, 6))
        plt.boxplot(data, tick_labels=list(route_order))
        plt.title("Distribución de precios por ruta")
        plt.xlabel("Ruta")
        plt.ylabel("Precio mínimo")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("04_min_price_boxplot_by_route.png")

# ------------------------------------------------------------
# 5. Precio mínimo mediano por horario de salida
# ------------------------------------------------------------
if not priced_df.empty:
    pickup_hour_summary = (
        priced_df.groupby("pickup_hour")["min_price"]
        .median()
        .sort_index()
    )

    if not pickup_hour_summary.empty:
        plt.figure(figsize=(10, 6))
        pickup_hour_summary.plot(kind="line", marker="o")
        plt.title("Precio mínimo mediano por horario de salida")
        plt.xlabel("Horario de salida")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("05_median_price_by_pickup_hour.png")

# ------------------------------------------------------------
# 6. Precio mínimo mediano por horario de devolución
# ------------------------------------------------------------
if not priced_df.empty:
    dropoff_hour_summary = (
        priced_df.groupby("dropoff_hour")["min_price"]
        .median()
        .sort_index()
    )

    if not dropoff_hour_summary.empty:
        plt.figure(figsize=(10, 6))
        dropoff_hour_summary.plot(kind="line", marker="o")
        plt.title("Precio mínimo mediano por horario de devolución")
        plt.xlabel("Horario de devolución")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("06_median_price_by_dropoff_hour.png")

# ------------------------------------------------------------
# 7. Precio mínimo vs duración
# ------------------------------------------------------------
if not priced_df.empty:
    scatter_df = priced_df.dropna(subset=["duration_hours", "min_price"]).copy()

    if not scatter_df.empty:
        plt.figure(figsize=(10, 6))
        plt.scatter(scatter_df["duration_hours"], scatter_df["min_price"])
        plt.title("Precio mínimo vs duración del alquiler")
        plt.xlabel("Duración (horas)")
        plt.ylabel("Precio mínimo")
        save_current_plot("07_price_vs_duration.png")

# ------------------------------------------------------------
# 9. Top 15 mejores combinaciones
#    - selecciona las 15 más baratas
#    - luego ordena visualmente priorizando salida desde centro
#    - agrega label con precio al final de cada barra
# ------------------------------------------------------------

def add_bar_labels_horizontal(ax, values):
    """
    Agrega un label al final de cada barra horizontal.
    """
    for i, v in enumerate(values):
        if pd.isna(v):
            continue

        label = f"${v:,.2f}"
        label = label.replace(",", "X").replace(".", ",").replace("X", ".")

        ax.text(
            v,
            i,
            f"  {label}",
            va="center",
            ha="left",
            fontsize=9,
        )


def plot_top15_best_combinations(input_df, filename, title, prioritize_center=True):
    if input_df.empty:
        return

    top15 = (
        input_df.sort_values(["min_price", "duration_hours"], ascending=[True, False])
        .head(15)
        .copy()
    )

    if top15.empty:
        return

    if prioritize_center:
        top15["pickup_priority"] = top15["pickup_name"].astype(str).str.contains(
            "centro",
            case=False,
            na=False,
        )

        top15 = top15.sort_values(
            ["pickup_priority", "min_price"],
            ascending=[False, True],
        )
    else:
        top15 = top15.sort_values(
            ["min_price", "duration_hours"],
            ascending=[True, False],
        )

    top15["label"] = (
        top15["pickup_dt"].dt.strftime("%m-%d %H:%M")
        + " -> "
        + top15["dropoff_dt"].dt.strftime("%m-%d %H:%M")
        + " | "
        + top15["route"].astype(str)
    )

    # Para que el más conveniente quede arriba
    top15 = top15.iloc[::-1].reset_index(drop=True)

    fig, ax = plt.subplots(figsize=(13, 8))
    ax.barh(top15["label"], top15["min_price"])

    ax.set_title(title)
    ax.set_xlabel("Precio mínimo")
    ax.set_ylabel("Combinación")

    add_bar_labels_horizontal(ax, top15["min_price"].values)

    save_current_plot(filename)


if not priced_df.empty:
    # --------------------------------------------------------
    # Top 15 general
    # --------------------------------------------------------
    plot_top15_best_combinations(
        input_df=priced_df,
        filename="09_top15_best_combinations.png",
        title="Top 15 mejores combinaciones por precio mínimo | Centro priorizado",
        prioritize_center=True,
    )

    # --------------------------------------------------------
    # Top 15 salida el 28
    # --------------------------------------------------------
    priced_df_28 = priced_df[
        priced_df["pickup_dt"].dt.date == pd.to_datetime("2026-05-28").date()
    ].copy()

    plot_top15_best_combinations(
        input_df=priced_df_28,
        filename="09b_top15_best_combinations_pickup_28.png",
        title="Top 15 mejores combinaciones con salida el 28 | Centro priorizado",
        prioritize_center=True,
    )

    # --------------------------------------------------------
    # Top 15 salida el 29
    # --------------------------------------------------------
    priced_df_29 = priced_df[
        priced_df["pickup_dt"].dt.date == pd.to_datetime("2026-05-29").date()
    ].copy()

    plot_top15_best_combinations(
        input_df=priced_df_29,
        filename="09c_top15_best_combinations_pickup_29.png",
        title="Top 15 mejores combinaciones con salida el 29 | Centro priorizado",
        prioritize_center=True,
    )

    # --------------------------------------------------------
    # Top 15 salida el 28 | SOLO CENTRO
    # --------------------------------------------------------
    priced_df_28_center = priced_df_28[
        priced_df_28["pickup_name"].astype(str).str.contains("centro", case=False, na=False)
    ].copy()

    plot_top15_best_combinations(
        input_df=priced_df_28_center,
        filename="09d_top15_best_combinations_pickup_28_center_only.png",
        title="Top 15 mejores combinaciones con salida el 28 | Solo centro",
        prioritize_center=False,
    )

    # --------------------------------------------------------
    # Top 15 salida el 29 | SOLO CENTRO
    # --------------------------------------------------------
    priced_df_29_center = priced_df_29[
        priced_df_29["pickup_name"].astype(str).str.contains("centro", case=False, na=False)
    ].copy()

    plot_top15_best_combinations(
        input_df=priced_df_29_center,
        filename="09e_top15_best_combinations_pickup_29_center_only.png",
        title="Top 15 mejores combinaciones con salida el 29 | Solo centro",
        prioritize_center=False,
    )
    # --------------------------------------------------------
    # Top 15 duración mayor a 70 horas
    # --------------------------------------------------------
    priced_df_over_70h = priced_df[
        priced_df["duration_hours"] > 70
    ].copy()

    plot_top15_best_combinations(
        input_df=priced_df_over_70h,
        filename="09f_top15_best_combinations_over_70h.png",
        title="Top 15 mejores combinaciones con duración mayor a 70 horas | Centro priorizado",
        prioritize_center=True,
    )

# ------------------------------------------------------------
# 10. Heatmap pickup_hour × dropoff_hour (precio mediano)
# ------------------------------------------------------------
if not priced_df.empty:
    hour_heatmap = (
        priced_df.pivot_table(
            index="pickup_hour",
            columns="dropoff_hour",
            values="min_price",
            aggfunc="median",
        )
        .sort_index()
    )

    if not hour_heatmap.empty:
        plot_heatmap_from_pivot(
            pivot_df=hour_heatmap,
            title="Heatmap de precio mínimo mediano\nHorario de salida × horario de devolución",
            xlabel="Horario de devolución",
            ylabel="Horario de salida",
            filename="10_heatmap_pickup_hour_vs_dropoff_hour.png",
        )

# ------------------------------------------------------------
# 11. Heatmap pickup_hour × dropoff_hour (cantidad de casos)
# ------------------------------------------------------------
if not priced_df.empty:
    hour_count_heatmap = (
        priced_df.pivot_table(
            index="pickup_hour",
            columns="dropoff_hour",
            values="url",
            aggfunc="count",
        )
        .fillna(0)
        .sort_index()
    )

    if not hour_count_heatmap.empty:
        fig, ax = plt.subplots(figsize=(12, 8))
        im = ax.imshow(hour_count_heatmap.values, aspect="auto")

        ax.set_title("Heatmap de cantidad de combinaciones\nHorario de salida × horario de devolución")
        ax.set_xlabel("Horario de devolución")
        ax.set_ylabel("Horario de salida")

        ax.set_xticks(range(len(hour_count_heatmap.columns)))
        ax.set_xticklabels([str(c) for c in hour_count_heatmap.columns], rotation=45, ha="right")

        ax.set_yticks(range(len(hour_count_heatmap.index)))
        ax.set_yticklabels([str(i) for i in hour_count_heatmap.index])

        cbar = plt.colorbar(im, ax=ax)
        cbar.set_label("Cantidad de combinaciones")

        save_current_plot("11_heatmap_pickup_hour_vs_dropoff_hour_counts.png")

# ------------------------------------------------------------
# 12. Heatmap pickup_date × dropoff_date
# ------------------------------------------------------------
if not priced_df.empty:
    date_heatmap = (
        priced_df.pivot_table(
            index="pickup_date",
            columns="dropoff_date",
            values="min_price",
            aggfunc="median",
        )
        .sort_index()
    )

    if not date_heatmap.empty:
        plot_heatmap_from_pivot(
            pivot_df=date_heatmap,
            title="Heatmap de precio mínimo mediano\nFecha de retiro × fecha de devolución",
            xlabel="Fecha de devolución",
            ylabel="Fecha de retiro",
            filename="12_heatmap_pickup_date_vs_dropoff_date.png",
        )

# ------------------------------------------------------------
# 13. Precio mínimo mediano por día de retiro
# ------------------------------------------------------------
if not priced_df.empty:
    pickup_date_summary = (
        priced_df.groupby("pickup_date")["min_price"]
        .median()
        .sort_index()
    )

    if not pickup_date_summary.empty:
        plt.figure(figsize=(12, 6))
        pickup_date_summary.plot(kind="line", marker="o")
        plt.title("Precio mínimo mediano por día de retiro")
        plt.xlabel("Fecha de retiro")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("13_median_price_by_pickup_date.png")

# ------------------------------------------------------------
# 14. Precio mínimo mediano por día de devolución
# ------------------------------------------------------------
if not priced_df.empty:
    dropoff_date_summary = (
        priced_df.groupby("dropoff_date")["min_price"]
        .median()
        .sort_index()
    )

    if not dropoff_date_summary.empty:
        plt.figure(figsize=(12, 6))
        dropoff_date_summary.plot(kind="line", marker="o")
        plt.title("Precio mínimo mediano por día de devolución")
        plt.xlabel("Fecha de devolución")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("14_median_price_by_dropoff_date.png")

# ------------------------------------------------------------
# 15. Precio mínimo mediano por pickup point
# ------------------------------------------------------------
if not priced_df.empty and "pickup_point" in priced_df.columns:
    pickup_point_summary = (
        priced_df.groupby(["pickup_name", "pickup_point"])["min_price"]
        .median()
        .sort_values()
        .reset_index()
    )

    if not pickup_point_summary.empty:
        pickup_point_summary["label"] = (
            pickup_point_summary["pickup_name"].astype(str)
            + " ("
            + pickup_point_summary["pickup_point"].astype(str)
            + ")"
        )

        plt.figure(figsize=(12, 6))
        plt.bar(pickup_point_summary["label"], pickup_point_summary["min_price"])
        plt.title("Precio mínimo mediano por pickup point")
        plt.xlabel("Pickup point")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("15_median_price_by_pickup_point.png")

# ------------------------------------------------------------
# 16. Precio mínimo mediano por dropoff point
# ------------------------------------------------------------
if not priced_df.empty and "dropoff_point" in priced_df.columns:
    dropoff_point_summary = (
        priced_df.groupby(["dropoff_name", "dropoff_point"])["min_price"]
        .median()
        .sort_values()
        .reset_index()
    )

    if not dropoff_point_summary.empty:
        dropoff_point_summary["label"] = (
            dropoff_point_summary["dropoff_name"].astype(str)
            + " ("
            + dropoff_point_summary["dropoff_point"].astype(str)
            + ")"
        )

        plt.figure(figsize=(12, 6))
        plt.bar(dropoff_point_summary["label"], dropoff_point_summary["min_price"])
        plt.title("Precio mínimo mediano por dropoff point")
        plt.xlabel("Dropoff point")
        plt.ylabel("Precio mínimo mediano")
        plt.xticks(rotation=45, ha="right")
        save_current_plot("16_median_price_by_dropoff_point.png")

# ------------------------------------------------------------
# 17. Precio mínimo mediano por combinación pickup → dropoff
# ------------------------------------------------------------
if not priced_df.empty:
    point_pair_summary = (
        priced_df.groupby(
            ["pickup_name", "pickup_point", "dropoff_name", "dropoff_point"]
        )["min_price"]
        .median()
        .sort_values()
        .reset_index()
    )

    if not point_pair_summary.empty:
        point_pair_summary["label"] = (
            point_pair_summary["pickup_name"].astype(str)
            + " ("
            + point_pair_summary["pickup_point"].astype(str)
            + ") -> "
            + point_pair_summary["dropoff_name"].astype(str)
            + " ("
            + point_pair_summary["dropoff_point"].astype(str)
            + ")"
        )

        plt.figure(figsize=(12, 8))
        plt.barh(point_pair_summary["label"], point_pair_summary["min_price"])
        plt.title("Precio mínimo mediano por combinación pickup → dropoff")
        plt.xlabel("Precio mínimo mediano")
        plt.ylabel("Combinación de puntos")
        save_current_plot("17_median_price_by_point_pair.png")