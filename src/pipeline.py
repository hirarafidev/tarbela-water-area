"""Tarbela Reservoir filling and draining, month by month, from Sentinel-2.

For every month the clearest Sentinel-2 date is picked, water is found with
the Modified Normalised Difference Water Index (MNDWI), and the largest
connected body of water in the box (the reservoir) is measured in km2.

Each numbered step script runs one command here:
    check   test that the Python packages import
    search  find scenes and rank the clearest dates in each month
    water   map the reservoir and measure its surface area for every month
    report  draw the chart, the low and high water maps and an animation
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

import geo_common as gc

SETTINGS = "tarbela.env"
SCENES_FILE = gc.DATA / "scenes.json"
CANDIDATES_FILE = gc.DATA / "candidate_dates.csv"
TABLE_FILE = gc.OUTPUTS / "water_area_monthly.csv"

# Codes in water_YYYY-MM.tif
LAND, WATER, NO_VIEW = 0, 1, 255


def pick_candidates(dates: pd.DataFrame, per_month: int) -> pd.DataFrame:
    """The `per_month` least cloudy dates in each month (columns: date, cloud_pct)."""
    table = dates.copy()
    table["month"] = table["date"].str[:7]
    table = table.sort_values(["month", "cloud_pct", "date"])
    table["rank"] = table.groupby("month").cumcount() + 1
    return table[table["rank"] <= per_month].reset_index(drop=True)


def water_map(mndwi: np.ndarray, usable: np.ndarray, threshold: float) -> np.ndarray:
    """1 for the reservoir (largest connected water patch), 0 for land, 255 for no clear view."""
    with np.errstate(invalid="ignore"):
        wet = (mndwi > threshold) & usable
    reservoir = gc.largest_component(wet)
    out = np.where(usable, LAND, NO_VIEW).astype("uint8")
    out[reservoir] = WATER
    return out


def study_box(cfg):
    bbox = gc.parse_bbox(cfg["BBOX"])
    lon, lat = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return bbox, gc.utm_epsg(lon, lat)


def cmd_check(cfg):
    import geopandas, matplotlib, odc.stac, planetary_computer, pystac_client, rasterio, xarray  # noqa: F401
    from PIL import Image  # noqa: F401

    gc.say("Python environment ready.")


def cmd_search(cfg):
    bbox, _ = study_box(cfg)
    gc.say("Searching Planetary Computer (several years of scenes, this can take a minute) ...")
    items = gc.search_pc(
        "sentinel-2-l2a", bbox, cfg["START_DATE"], cfg["END_DATE"],
        query={"eo:cloud_cover": {"lt": float(cfg["MAX_SCENE_CLOUD"])}},
    )
    if not items:
        raise SystemExit("No scenes found. Raise MAX_SCENE_CLOUD or change the dates in tarbela.env.")
    gc.save_items(items, SCENES_FILE)
    scenes = pd.DataFrame(
        {"date": item.datetime.date().isoformat(), "cloud_pct": item.properties.get("eo:cloud_cover", 100.0)}
        for item in items
    )
    dates = scenes.groupby("date", as_index=False)["cloud_pct"].mean()
    candidates = pick_candidates(dates, int(cfg["CANDIDATES_PER_MONTH"]))
    candidates.to_csv(CANDIDATES_FILE, index=False)
    months = pd.period_range(cfg["START_DATE"], cfg["END_DATE"], freq="M").astype(str)
    missing = sorted(set(months) - set(candidates["month"]))
    gc.say(f"{len(items)} scenes on {len(dates)} dates; candidates for {candidates['month'].nunique()} of {len(months)} months")
    if missing:
        gc.say(f"Months with no scene under the cloud limit: {', '.join(missing)}")


def cmd_water(cfg):
    bbox, epsg = study_box(cfg)
    resolution = float(cfg["RESOLUTION"])
    threshold = float(cfg["WATER_MNDWI"])
    max_blocked = float(cfg["MAX_AOI_CLOUD_PCT"])

    items = gc.read_items(SCENES_FILE)
    by_date: dict[str, list] = {}
    for item in items:
        by_date.setdefault(item.datetime.date().isoformat(), []).append(item)
    if not CANDIDATES_FILE.exists():
        raise SystemExit("candidate_dates.csv not found. Run step 03 first.")
    candidates = pd.read_csv(CANDIDATES_FILE)

    rows = []
    for month in pd.period_range(cfg["START_DATE"], cfg["END_DATE"], freq="M").astype(str):
        options = candidates[candidates["month"] == month].sort_values("rank")
        result = None
        for date in options["date"]:
            ds = gc.load_s2(by_date[date], ["B03", "B11", "SCL"], bbox, epsg, resolution).compute()
            scl = ds["SCL"].values[0]
            blocked = gc.blocked_share(scl)
            if blocked > max_blocked:
                gc.say(f"{month}: {date} skipped, {blocked:.0f}% of the box is cloud or outside the image")
                continue
            green, swir = ds["B03"].values[0], ds["B11"].values[0]
            usable = gc.scl_usable(scl) & np.isfinite(green) & np.isfinite(swir)
            water = water_map(gc.normalized_difference(green, swir), usable, threshold)
            area = float((water == WATER).sum()) * gc.pixel_area_km2(resolution)
            gbox = ds.odc.geobox
            gc.write_geotiff(gc.RASTERS / f"water_{month}.tif", water, str(gbox.crs), gbox.transform, nodata=NO_VIEW)
            result = {"month": month, "date": date, "water_km2": round(area, 2),
                      "blocked_pct": round(blocked, 1), "scenes": len(by_date[date])}
            gc.say(f"{month}: {date} reservoir {area:,.1f} km2")
            break
        if result is None:
            result = {"month": month, "date": None, "water_km2": np.nan, "blocked_pct": np.nan, "scenes": 0}
            gc.say(f"{month}: no clear date")
        rows.append(result)

    table = pd.DataFrame(rows)
    table.to_csv(TABLE_FILE, index=False)
    gc.say(f"Saved {TABLE_FILE.relative_to(gc.ROOT)}: {table['water_km2'].notna().sum()} months measured")


def cmd_report(cfg):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from PIL import Image, ImageDraw

    if not TABLE_FILE.exists():
        raise SystemExit("water_area_monthly.csv not found. Run step 04 first.")
    table = pd.read_csv(TABLE_FILE)
    measured = table.dropna(subset=["water_km2"])
    if measured.empty:
        raise SystemExit("No month was measured.")
    name = cfg["RESERVOIR"]
    months = pd.to_datetime(table["month"])
    low = measured.loc[measured["water_km2"].idxmin()]
    high = measured.loc[measured["water_km2"].idxmax()]

    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.plot(months, table["water_km2"], color="#2171b5", marker="o", markersize=3, linewidth=1.5,
            label="Water surface")
    for row, label, colour in ((low, "Lowest", "#e6550d"), (high, "Highest", "#08306b")):
        when = pd.Timestamp(row["month"])
        ax.plot([when], [row["water_km2"]], marker="o", markersize=9, linestyle="", color=colour,
                label=f"{label}: {row['water_km2']:,.0f} km2 ({when:%b %Y})")
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=3)
    ax.set_ylim(0, float(measured["water_km2"].max()) * 1.2)
    ax.set_ylabel("Water surface (km2)")
    ax.set_title(f"{name} Reservoir water surface area by month (Sentinel-2, MNDWI)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(gc.OUTPUTS / "water_area_chart.png", dpi=150)
    plt.close(fig)

    cmap = ListedColormap(["#efe9dc", "#2171b5", "#bdbdbd"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 7))
    for ax, row in zip(axes, (low, high)):
        arr, crs, transform, _ = gc.read_geotiff(gc.RASTERS / f"water_{row['month']}.tif")
        shown = np.select([arr == LAND, arr == WATER], [0, 1], default=2)
        ax.imshow(gc.decimate(shown), cmap=cmap, vmin=0, vmax=2, interpolation="nearest",
                  extent=gc.raster_extent(transform, arr.shape))
        ax.set_title(f"{pd.Timestamp(row['month']):%B %Y}: {row['water_km2']:.0f} km2")
        ax.set_axis_off()
    fig.suptitle(f"{name}: lowest and highest water in the record", fontsize=13)
    fig.savefig(gc.OUTPUTS / "low_vs_high_water.png", dpi=140, bbox_inches="tight")
    plt.close(fig)

    palette = {LAND: (239, 233, 220), WATER: (33, 113, 181), NO_VIEW: (189, 189, 189)}
    frames = []
    for _, row in measured.iterrows():
        arr, _, _, _ = gc.read_geotiff(gc.RASTERS / f"water_{row['month']}.tif")
        arr = gc.decimate(arr, 520)
        rgb = np.zeros(arr.shape + (3,), dtype="uint8")
        for code, colour in palette.items():
            rgb[arr == code] = colour
        frame = Image.fromarray(rgb)
        canvas = Image.new("RGB", (frame.width, frame.height + 26), (255, 255, 255))
        canvas.paste(frame, (0, 26))
        ImageDraw.Draw(canvas).text((8, 7), f"{name}  {row['month']}  {row['water_km2']:.0f} km2", fill=(0, 0, 0))
        frames.append(canvas)
    if frames:
        frames[0].save(gc.OUTPUTS / "water_animation.gif", save_all=True, append_images=frames[1:],
                       duration=350, loop=0)

    first_year, last_year = months.min().year, months.max().year
    headline = (
        f"{name}'s water surface ranged from {low['water_km2']:.0f} km2 ({pd.Timestamp(low['month']):%b %Y}) "
        f"to {high['water_km2']:.0f} km2 ({pd.Timestamp(high['month']):%b %Y}) across {len(measured)} clear months, "
        f"{first_year}-{last_year}."
    )
    (gc.OUTPUTS / "headline.txt").write_text(headline + "\n", encoding="utf-8")
    gc.say("Saved outputs/water_area_chart.png, low_vs_high_water.png and water_animation.gif")
    gc.say(headline)


COMMANDS = {
    "check": cmd_check,
    "search": cmd_search,
    "water": cmd_water,
    "report": cmd_report,
}


def main(argv: list[str]) -> None:
    if len(argv) != 2 or argv[1] not in COMMANDS:
        raise SystemExit(f"usage: python src/pipeline.py [{'|'.join(COMMANDS)}]")
    gc.ensure_dirs()
    COMMANDS[argv[1]](gc.load_env(SETTINGS))


if __name__ == "__main__":
    main(sys.argv)
