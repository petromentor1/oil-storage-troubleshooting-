# Oil Storage & Troubleshooting Toolkit

A Python toolkit for the **Oil Movement, Storage & Troubleshooting** course.

It covers:

- Water-in-crude settling (Stokes, hindered settling, coalescence)
- Dehydration and desalting calculations
- Crude assay handling and viscosity–temperature correlations
- Tank gauging, volume correction, ROB/TOV/GSV/NSV
- Blending and compatibility (API, density, sulphur, asphaltenes)
- Custody transfer and meter factor
- Emissions (breathing + standing loss)
- Static electricity relaxation time
- Cathodic protection sizing
- Pigging frequency
- Spill evaporation and spread
- LPG bulk storage and refrigeration
- SPM loading checklist
- Tank cleaning
- Quality assurance and work permit

## Quick start

```bash
git clone https://github.com/<your-username>/oil-storage-troubleshooting.git
cd oil-storage-troubleshooting
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
pytest -q
