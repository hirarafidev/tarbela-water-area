# Tarbela Reservoir, filling and draining, seen from space

Every month since 2020, the water surface area of Tarbela Reservoir measured from free Sentinel-2 imagery. The chart shows the yearly cycle: the lake shrinks through winter and spring drawdown, then fills with summer snowmelt and monsoon flow. An animation plays the whole record month by month.

## Scripts to reproduce the Tarbela run

One file per step, in the order they run. Files with `windows` in the name run in PowerShell; files with `ubuntu` in the name run in the Ubuntu (WSL) window.

| Step | File | Run in | What it does |
|---|---|---|---|
| 1 | `01-windows-install-ubuntu-wsl.ps1` | PowerShell as Administrator | Installs Ubuntu 24.04 under WSL2 (skips if it is already there) |
| 2 | `02-ubuntu-install-python-env.sh` | Ubuntu | Creates a Python environment and installs the packages in `requirements.txt` |
| 3 | `03-ubuntu-search-scenes.sh` | Ubuntu | Finds Sentinel-2 scenes on Planetary Computer and ranks the clearest dates per month |
| 4 | `04-ubuntu-measure-water-area.sh` | Ubuntu | Maps the reservoir with MNDWI and measures its area for every month |
| 5 | `05-ubuntu-make-chart-and-animation.sh` | Ubuntu | Draws the chart, the low and high water maps and the animation, prints the headline |
| 6 | `06-windows-open-results.ps1` | PowerShell | Shows the headline and opens the `outputs` folder |

`tarbela.env` holds the run's inputs: the box around the reservoir, the date range, cloud limits, pixel size and water threshold. Edit it to follow another reservoir; the box only needs to contain the whole lake and make it the biggest water body inside.

## Running the PowerShell scripts

Windows blocks PowerShell scripts by default, so start each one like this from the repo folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\01-windows-install-ubuntu-wsl.ps1
```

## Running the Ubuntu scripts

In the Ubuntu window, go to the repo folder and run each file with `bash`. Windows drives appear under `/mnt/c/...`:

```bash
cd /mnt/c/Users/<you>/Documents/GitHub/tarbela-water-area
bash 02-ubuntu-install-python-env.sh
bash 03-ubuntu-search-scenes.sh
```

## What you get

| File | Contents |
|---|---|
| `outputs/water_area_chart.png` | Water surface in km² for every measured month |
| `outputs/low_vs_high_water.png` | The reservoir at its lowest and highest in the record |
| `outputs/water_animation.gif` | Every measured month as one frame |
| `outputs/water_area_monthly.csv` | Month, image date used, area, and how much of the box was blocked |
| `outputs/rasters/water_YYYY-MM.tif` | Monthly water maps as GeoTIFFs (not committed) |

## Results

_Run the steps, then replace this line with the headline from `outputs/headline.txt`._

![Water surface area by month](outputs/water_area_chart.png)

![Lowest and highest water](outputs/low_vs_high_water.png)

![Monthly animation](outputs/water_animation.gif)

## How it works

- **Clearest date:** for each month, the three least cloudy dates are tried in turn. A date is rejected if more than 5% of the box is cloud, shadow or outside the image.
- **Water index:** MNDWI = (Green − SWIR) / (Green + SWIR) from bands B03 and B11; water is above 0. Snow is masked first, because snow also scores high on this index.
- **Offset fix:** scenes from before and after January 2022 use different Sentinel-2 processing baselines. The loader puts them on one reflectance scale so the whole record is comparable.
- **Reservoir only:** the box also holds rivers and small ponds, so only the largest connected patch of water is measured.

## Limits

This is surface area, not volume or water level. At very low levels the lake can split into separate pools, and only the largest is counted. Months with cloud on every candidate date are left blank. Sediment-laden summer water can sit close to the threshold; try `WATER_MNDWI=-0.05` to check.

## Data and credits

- Contains modified Copernicus Sentinel data (2020–2026), accessed through [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a).
