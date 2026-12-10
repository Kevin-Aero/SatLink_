# SatLink

SatLink is a Streamlit dashboard for studying free-space satellite communication links. Configure an RF link, analyze its receiver performance, and compare two missions with independent inputs.

## What you can calculate

- Free-space path loss (FSPL), effective isotropic radiated power (EIRP), total losses, and received carrier power.
- Thermal noise, carrier-to-noise density (C/N₀), energy per bit to noise density (Eb/N₀), and link margin against a configurable Eb/N₀ threshold.
- Received power and link margin over a distance sweep, FSPL over a frequency sweep, and a waterfall of the link budget terms.
- Geometric satellite-to-station slant range as a function of elevation for a fixed altitude. The orbit tab displays zenith, horizon, and minimum-elevation ranges.

Enter slant range manually in the link budget sidebar. The geometry tab calculates a separate spherical-Earth example. Station coordinates and orbital shape are recorded as inputs for future work. Enter any modeled propagation, hardware, or miscellaneous losses in **System Losses**.

The Python backend also supports [TLE-based SGP4 orbital propagation](docs/orbit_propagation.md), including TEME state vectors and WGS84 subsatellite coordinates. Pass prediction and ground coverage are roadmap items.

## Run locally

The project was tested with Python 3.12.

```bash
git clone https://github.com/Kevin-Aero/SatLink_.git
cd SatLink_
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\activate` on Windows Command Prompt. Then run:

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Streamlit entry point and tab navigation |
| `modules/dashboard/` | Mission inputs, charts, and tab rendering |
| `modules/calculations/link_budget.py` | RF calculations and sensitivity analysis |
| `modules/calculations/orbit_geometry.py` | Spherical-Earth slant-range formulas |
| `docs/` | [Link quality](docs/link_quality.md), [orbital geometry](docs/orbit_geometry.md), and [antenna backend](docs/antenna_backend.md) |
| `tests/` | Calculation regressions and Streamlit interaction tests |

Install the development requirements and run the test suite from the repository root:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Contributors

- Ananya N Rao
- Kevin Patel

The project is under active development. A license will be added in a future release.
