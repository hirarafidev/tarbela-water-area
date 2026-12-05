"""Helpers shared by the step scripts in this repo.

Heavy libraries (odc-stac, rasterio, geopandas, planetary-computer) are
imported inside the functions that use them, so the small maths helpers
can be tested on their own with only numpy and scipy installed.
"""
from __future__ import annotations

import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
RASTERS = OUTPUTS / "rasters"

PC_STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
GEOBOUNDARIES_URL = "https://www.geoboundaries.org/api/current/gbOpen/{iso3}/{level}/"

# Sentinel-2 scene classification (SCL) values treated as unusable:
# 0 no data, 1 saturated, 3 cloud shadow, 8 and 9 cloud, 10 thin cirrus, 11 snow
SCL_UNUSABLE = (0, 1, 3, 8, 9, 10, 11)
# The subset that means "the view was blocked": no data, defects, cloud, shadow
SCL_BLOCKED = (0, 1, 3, 8, 9, 10)
S2_REFLECTANCE_BANDS = (
    "B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12",
)
# From this date (processing baseline 04.00) Sentinel-2 L2A values carry a +1000 offset
S2_BASELINE_CHANGE = datetime(2022, 1, 25, tzinfo=timezone.utc)


# ---------------------------------------------------------------- settings

def load_env(filename: str) -> dict[str, str]:
    """Read KEY=VALUE lines from the settings file in the repo root.

    Blank lines and lines starting with # are ignored. A variable set in the
    shell with the same name overrides the file, e.g. RESOLUTION=20 bash 05-...
    """
    path = ROOT / filename
    if not path.exists():
        raise SystemExit(f"Settings file not found: {path}")
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = re.split(r"\s+#", value, maxsplit=1)[0].strip().strip('"').strip("'")
        values[key.strip()] = value
    for key in values:
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    """'west,south,east,north' in degrees -> tuple of floats, with a sanity check."""
    parts = [float(p) for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Expected west,south,east,north but got: {text}")
    west, south, east, north = parts
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError(f"Bounding box looks wrong (west,south,east,north): {text}")
    return west, south, east, north


def parse_list(text: str, sep: str = ",") -> list[str]:
    return [part.strip() for part in text.split(sep) if part.strip()]


def ensure_dirs() -> None:
    for folder in (DATA, OUTPUTS, RASTERS):
        folder.mkdir(parents=True, exist_ok=True)


def say(*parts) -> None:
    print(*parts, flush=True)


# ---------------------------------------------------------------- small maths

def utm_epsg(lon: float, lat: float) -> int:
    """EPSG code of the WGS 84 / UTM zone that contains the point."""
    zone = int((lon + 180.0) // 6.0) + 1
    zone = min(max(zone, 1), 60)
    return (32600 if lat >= 0 else 32700) + zone


def normalized_difference(a, b):
    """(a - b) / (a + b), NaN where a + b is zero. Works on numpy arrays and xarray."""
    if isinstance(a, np.ndarray) or np.isscalar(a):
        a = np.asarray(a, dtype="float64")
        b = np.asarray(b, dtype="float64")
        total = a + b
        with np.errstate(divide="ignore", invalid="ignore"):
            out = (a - b) / total
        return np.where(total != 0, out, np.nan)
    total = a + b
    return ((a - b) / total).where(total != 0)


def s2_offset_for(baseline, when: datetime | None = None) -> int:
    """Digital-number offset for Sentinel-2 L2A: -1000 from baseline 04.00 on, else 0."""
    try:
        return -1000 if float(baseline) >= 4.0 else 0
    except (TypeError, ValueError):
        pass
    if when is not None:
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return -1000 if when >= S2_BASELINE_CHANGE else 0
    return 0


def scl_usable(scl) -> np.ndarray:
    """True where the Sentinel-2 scene classification says the pixel can be used."""
    return ~np.isin(np.asarray(scl), SCL_UNUSABLE)


def blocked_share(scl) -> float:
    """Percent of pixels with no data, cloud or cloud shadow (snow does not count)."""
    scl = np.asarray(scl)
    if scl.size == 0:
        return 100.0
    return 100.0 * float(np.isin(scl, SCL_BLOCKED).sum()) / scl.size


def largest_component(mask: np.ndarray) -> np.ndarray:
    """Keep only the biggest 8-connected patch of True pixels."""
    from scipy import ndimage

    mask = np.asarray(mask, dtype=bool)
    labels, count = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    if count == 0:
        return np.zeros_like(mask)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return labels == sizes.argmax()


def pixel_area_km2(resolution_m: float) -> float:
    return (float(resolution_m) ** 2) / 1e6


def normalise_name(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def decimate(array: np.ndarray, max_pixels: int = 1600) -> np.ndarray:
    """Thin a big raster for plotting so the longest side is about max_pixels."""
    step = max(1, math.ceil(max(array.shape[:2]) / max_pixels))
    return array[::step, ::step]


def raster_extent(transform, shape) -> tuple[float, float, float, float]:
    """(left, right, bottom, top) for matplotlib's imshow from an affine transform."""
    height, width = shape[:2]
    left, top = transform.c, transform.f
    right = left + transform.a * width
    bottom = top + transform.e * height
    return left, right, bottom, top


# ---------------------------------------------------------------- downloads

def download(urls: list[str], dest: Path) -> Path:
    """Download the first URL that works to dest, keeping a finished copy as a cache."""
    import requests

    if dest.exists():
        say(f"Already downloaded: {dest.name}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")
    for url in urls:
        try:
            say(f"Downloading {url}")
            with requests.get(url, stream=True, timeout=120) as response:
                response.raise_for_status()
                done = 0
                with open(partial, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=1 << 20):
                        handle.write(chunk)
                        done += len(chunk)
                        if done % (10 << 20) < (1 << 20):
                            say(f"  {done / 1e6:,.0f} MB")
            partial.replace(dest)
            say(f"Saved {dest.name} ({dest.stat().st_size / 1e6:,.1f} MB)")
            return dest
        except requests.RequestException as exc:
            say(f"  failed: {exc}")
    raise SystemExit(f"Could not download {dest.name}. Check your internet connection or the URL in the settings file.")


# ---------------------------------------------------------------- boundaries

def admin_boundaries(iso3: str = "PAK", level: str = "ADM2"):
    """Administrative boundaries from geoBoundaries (gbOpen), cached in data/."""
    import geopandas as gpd
    import requests

    ensure_dirs()
    cache = DATA / f"geoboundaries-{iso3}-{level}.geojson"
    if not cache.exists():
        say(f"Downloading {iso3} {level} boundaries from geoBoundaries ...")
        meta = requests.get(GEOBOUNDARIES_URL.format(iso3=iso3, level=level), timeout=60)
        meta.raise_for_status()
        info = meta.json()
        if isinstance(info, list):
            info = info[0]
        url = info.get("gjDownloadURL") or info.get("simplifiedGeometryGeoJSON")
        if not url:
            raise SystemExit("geoBoundaries did not return a download link.")
        response = requests.get(url, timeout=300)
        response.raise_for_status()
        cache.write_bytes(response.content)
    units = gpd.read_file(cache)
    if units.crs is None:
        units = units.set_crs(4326)
    return units.to_crs(4326)


def pick_units(units, name: str, column: str = "shapeName"):
    """Rows whose name matches, ignoring case, spaces and punctuation."""
    names = units[column].astype(str)
    normalised = names.map(normalise_name)
    key = normalise_name(name)
    hit = units[normalised == key]
    if hit.empty:
        hit = units[normalised.str.contains(key, regex=False)]
    if hit.empty:
        listing = ", ".join(sorted(names.unique()))
        raise SystemExit(f"No area named '{name}'. Names available at this level: {listing}")
    return hit


def pick_units_by_keywords(units, keywords: list[str], column: str = "shapeName"):
    normalised = units[column].astype(str).map(normalise_name)
    keys = [normalise_name(k) for k in keywords if k]
    return units[normalised.map(lambda n: any(k in n for k in keys))]


def bbox_polygon(bbox):
    from shapely.geometry import box

    return box(*bbox)


# ---------------------------------------------------------------- STAC

def search_pc(collection: str, bbox, start: str, end: str, query: dict | None = None) -> list:
    """Search the Microsoft Planetary Computer STAC API. Items come back unsigned."""
    from pystac_client import Client

    client = Client.open(PC_STAC_URL)
    search = client.search(
        collections=[collection], bbox=list(bbox), datetime=f"{start}/{end}", query=query
    )
    return list(search.items())


def save_items(items: list, path: Path) -> None:
    import pystac

    path.parent.mkdir(parents=True, exist_ok=True)
    pystac.ItemCollection(items).save_object(str(path))


def read_items(path: Path) -> list:
    import pystac

    if not Path(path).exists():
        raise SystemExit(f"{Path(path).name} not found. Run the search step first.")
    return list(pystac.ItemCollection.from_file(str(path)))


def load_pc(items, bands, bbox, epsg: int, resolution: float, chunk: int = 1024):
    """Load Planetary Computer items onto one UTM grid as a lazy (dask) xarray Dataset.

    Nearest-neighbour resampling everywhere keeps class codes intact and
    avoids smearing no-data edges into real values.
    """
    import odc.stac
    import planetary_computer

    if not items:
        raise SystemExit("No scenes to load.")
    bands = list(bands)
    return odc.stac.load(
        items,
        bands=bands,
        bbox=tuple(bbox),
        crs=f"EPSG:{epsg}",
        resolution=resolution,
        groupby="solar_day",
        resampling={band: "nearest" for band in bands},
        chunks={"x": chunk, "y": chunk},
        patch_url=planetary_computer.sign,
        fail_on_error=False,
    )


def load_s2(items, bands, bbox, epsg: int, resolution: float, chunk: int = 1024):
    """Sentinel-2 L2A as surface reflectance (0-1), with the 2022 offset handled.

    Scenes processed with baseline 04.00 or later store reflectance + 1000, so
    the items are loaded in groups by offset and put back on one scale.
    The SCL band is left as class codes.
    """
    import xarray as xr

    if not items:
        raise SystemExit("No scenes to load.")
    groups: dict[int, list] = {}
    for item in items:
        offset = s2_offset_for(item.properties.get("s2:processing_baseline"), item.datetime)
        groups.setdefault(offset, []).append(item)
    parts = []
    for offset, group in sorted(groups.items()):
        ds = load_pc(group, bands, bbox, epsg, resolution, chunk)
        for band in bands:
            if band in S2_REFLECTANCE_BANDS:
                raw = ds[band]
                ds[band] = ((raw.where(raw != 0) + offset) / 10000.0).astype("float32")
        parts.append(ds)
    ds = parts[0] if len(parts) == 1 else xr.concat(parts, dim="time")
    return ds.sortby("time")


def median_over_time(data_array) -> np.ndarray:
    """Per-pixel median through time, ignoring NaN, computed chunk by chunk."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        result = data_array.chunk({"time": -1}).median("time", skipna=True).compute()
    return np.asarray(result.values, dtype="float32")


# ---------------------------------------------------------------- rasters

def polygon_mask(gdf, crs, transform, shape) -> np.ndarray:
    """True for pixels whose centre falls inside the polygons."""
    from rasterio.features import geometry_mask

    shapes = [g for g in gdf.to_crs(crs).geometry if g is not None and not g.is_empty]
    if not shapes:
        return np.zeros(tuple(shape), dtype=bool)
    return geometry_mask(shapes, out_shape=tuple(shape), transform=transform, invert=True)


def write_geotiff(path: Path, array, crs, transform, nodata=None) -> None:
    import rasterio

    arr = np.asarray(array)
    if arr.dtype == bool:
        arr = arr.astype("uint8")
    profile = {
        "driver": "GTiff",
        "height": arr.shape[0],
        "width": arr.shape[1],
        "count": 1,
        "dtype": arr.dtype.name,
        "crs": crs,
        "transform": transform,
        "compress": "deflate",
    }
    if nodata is not None:
        profile["nodata"] = nodata
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr, 1)


def read_geotiff(path: Path):
    """Return (array, crs as text, transform, nodata) for a single-band GeoTIFF."""
    import rasterio

    if not Path(path).exists():
        raise SystemExit(f"{Path(path).name} not found. Run the earlier steps first.")
    with rasterio.open(path) as src:
        return src.read(1), src.crs.to_string(), src.transform, src.nodata
