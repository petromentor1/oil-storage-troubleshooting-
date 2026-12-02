# -*- coding: utf-8 -*-
"""
ADVANCED TERMINAL DIGITAL TWIN — FIVE-DAY ENGINEERING SIMULATOR
================================================================
Single-file Streamlit application: oil_storage.py
Existing deployment pattern retained: oil_storage.py + requirements.txt

Dependencies used (same imports as the supplied application):
    streamlit
    numpy
    plotly

Scope:
    Day 1: Crude properties, emulsion physics and droplet-size settling
    Day 2: Tanks, external floating roofs, gauging and overfill safeguards
    Day 3: Multi-crude blending, compatibility screening and custody
    Day 4: Transfer hydraulics, static electricity and marine transfer
    Day 5: Nine-tank farm inventory, drainage, quality release and CDU planning

Engineering limitations:
    - This is a decision-support / training simulator, not a safety system.
    - Tank operating limits, assay data, strapping tables and quality limits
      must be entered from approved site documents.
    - Settling estimates use a stated reduced-order model; actual tank CFD,
      rag-layer behaviour and in-tank population-balance effects are not solved.
    - No treatment is allowed to create larger droplets by an arbitrary
      multiplier. Use measured post-treatment DSD or validated correlations.
    - Session-state records are not a persistent shared database. Export JSON
      snapshots regularly and import them after a session reset.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import plotly.graph_objects as go
import streamlit as st


# -----------------------------------------------------------------------------
# PAGE CONFIGURATION AND CONSTANTS
# -----------------------------------------------------------------------------

st.set_page_config(
    page_title="Advanced Terminal Digital Twin",
    page_icon="🛢️",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_VERSION = "5-day tank-farm upgrade 1.1 — coloured phases and 25 guided cases"
TANK_IDS = [f"TK-{i:02d}" for i in range(1, 10)]
CRUDE_NAMES = ["Kirkuk", "Basrah Medium", "Turkish crude"]
NOMINAL_TANK_CAPACITY_M3 = 100000.0
G = 9.80665
RHO_WATER_REFERENCE = 998.2
EPSILON_0 = 8.8541878128e-12

# Assay values for Kirkuk and Basrah Medium are retained from the supplied
# oil_storage.py. Turkish crude API is stated as 15 degrees by the user;
# its other properties intentionally remain unknown until entered.
DEFAULT_ASSAYS = {
    "Kirkuk": {
        "api": 34.2,
        "viscosity_cst": {20.0: 8.684, 40.0: 5.023, 50.0: 4.007},
        "sulphur_wt_pct": 2.24,
        "sara_wt_pct": {"saturates": 55.0, "aromatics": 30.0, "resins": 12.3, "asphaltenes": 2.7},
        "data_note": "Values carried forward from the supplied simulator; verify against current cargo assay.",
    },
    "Basrah Medium": {
        "api": 28.2,
        "viscosity_cst": {20.0: 25.84, 40.0: 12.44, 50.0: 9.239},
        "sulphur_wt_pct": 3.54,
        "sara_wt_pct": {"saturates": 51.0, "aromatics": 36.6, "resins": 9.0, "asphaltenes": 3.4},
        "data_note": "Values carried forward from the supplied simulator; verify against current cargo assay.",
    },
    "Turkish crude": {
        "api": 15.0,
        "viscosity_cst": {},
        "sulphur_wt_pct": None,
        "sara_wt_pct": None,
        "data_note": "API supplied as approximately 15 degrees. Other assay properties must be entered from a laboratory certificate.",
    },
}

TANK_ROLES = [
    "Available / idle",
    "Receiving",
    "Settling / conditioning",
    "Water draw-off",
    "Quality hold",
    "CDU-ready",
    "CDU charging",
    "Offline / maintenance",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_iso_elapsed_hours(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max((datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600.0, 0.0)
    except (TypeError, ValueError):
        return None


def finite_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def new_tank_record(tank_id: str) -> Dict[str, Any]:
    return {
        "tank_id": tank_id,
        "nominal_capacity_m3": NOMINAL_TANK_CAPACITY_M3,
        "working_capacity_m3": None,
        "high_level_m3": None,
        "high_high_level_m3": None,
        "tank_height_m": None,
        "tank_diameter_m": None,
        "role": "Available / idle",
        "crude_m3": {name: 0.0 for name in CRUDE_NAMES},
        "dispersed_water_m3": 0.0,
        "free_water_m3": 0.0,
        "rag_layer_m3": 0.0,
        "temperature_c": 40.0,
        "measured_blend_viscosity_cst": None,
        "water_level_mm": None,
        "water_measurement_method": "Not confirmed",
        "free_water_confirmed": False,
        "rag_layer_confirmed": False,
        "strapping_curve": [],
        "dsd": {"d10_um": 5.0, "d50_um": 30.0, "d90_um": 100.0, "source": "Planning estimate", "basis": "Volume-based"},
        "last_mix_at": None,
        "last_receipt_at": None,
        "approved_drain_rate_m3_h": None,
        "quality": {
            "released": False,
            "bsw_pct": None,
            "salt_mg_l": None,
            "bsw_limit_pct": None,
            "salt_limit_mg_l": None,
            "compatibility_approved": False,
            "bottom_water_checked": False,
            "sample_at": None,
            "release_note": "No current laboratory release recorded.",
        },
        "roof_checks": {},
        "history": [],
    }


def get_tanks() -> Dict[str, Dict[str, Any]]:
    if "tank_farm_v1" not in st.session_state:
        st.session_state["tank_farm_v1"] = {tid: new_tank_record(tid) for tid in TANK_IDS}
    tanks = st.session_state["tank_farm_v1"]
    # Forward-compatible defaults if an older snapshot is imported.
    for tid in TANK_IDS:
        if tid not in tanks:
            tanks[tid] = new_tank_record(tid)
        defaults = new_tank_record(tid)
        for key, value in defaults.items():
            if key not in tanks[tid]:
                tanks[tid][key] = copy.deepcopy(value)
        for nested_key in ("crude_m3", "dsd", "quality", "roof_checks"):
            if not isinstance(tanks[tid].get(nested_key), dict):
                tanks[tid][nested_key] = copy.deepcopy(defaults[nested_key])
            else:
                for subkey, subvalue in defaults[nested_key].items():
                    tanks[tid][nested_key].setdefault(subkey, copy.deepcopy(subvalue))
        for crude in CRUDE_NAMES:
            tanks[tid].setdefault("crude_m3", {}).setdefault(crude, 0.0)
    return tanks


def tank_crude_volume(tank: Dict[str, Any]) -> float:
    return sum(max(finite_float(v, 0.0) or 0.0, 0.0) for v in tank["crude_m3"].values())


def tank_gross_volume(tank: Dict[str, Any]) -> float:
    return (
        tank_crude_volume(tank)
        + max(finite_float(tank.get("dispersed_water_m3"), 0.0) or 0.0, 0.0)
        + max(finite_float(tank.get("free_water_m3"), 0.0) or 0.0, 0.0)
        + max(finite_float(tank.get("rag_layer_m3"), 0.0) or 0.0, 0.0)
    )


def tank_oil_rich_volume(tank: Dict[str, Any]) -> float:
    return tank_crude_volume(tank) + max(finite_float(tank.get("dispersed_water_m3"), 0.0) or 0.0, 0.0)


def tank_water_cut_pct(tank: Dict[str, Any]) -> float:
    total = tank_oil_rich_volume(tank)
    if total <= 0:
        return 0.0
    return 100.0 * max(finite_float(tank.get("dispersed_water_m3"), 0.0) or 0.0, 0.0) / total


def tank_crude_fractions(tank: Dict[str, Any]) -> List[float]:
    total = tank_crude_volume(tank)
    if total <= 0:
        return [0.0, 0.0, 0.0]
    return [max(tank["crude_m3"].get(name, 0.0), 0.0) / total for name in CRUDE_NAMES]


def add_history(tank: Dict[str, Any], action: str, detail: str, volume_m3: Optional[float] = None) -> None:
    tank.setdefault("history", []).append({
        "timestamp_utc": utc_now_iso(),
        "action": action,
        "detail": detail,
        "volume_m3": volume_m3,
    })
    tank["history"] = tank["history"][-250:]


def invalidate_quality(tank: Dict[str, Any], reason: str) -> None:
    tank["quality"]["released"] = False
    tank["quality"]["release_note"] = f"Release invalidated: {reason}"
    if tank.get("role") == "CDU-ready":
        tank["role"] = "Quality hold"


# -----------------------------------------------------------------------------
# CRUDE PROPERTIES AND BLENDING
# -----------------------------------------------------------------------------

def density_from_api(api: float, temp_c: float, thermal_coeff: float = 0.00065) -> float:
    """Approximate density correction from API reference basis; assay validation required."""
    sg60 = 141.5 / (131.5 + api)
    rho_ref = sg60 * 999.016  # water density at approximately 60°F basis
    return rho_ref * (1.0 - thermal_coeff * (temp_c - 15.56))


def viscosity_at_temperature(assay: Dict[str, Any], temp_c: float) -> Optional[float]:
    """Linear interpolation only within measured temperature points; no extrapolation."""
    points = sorted(
        (float(t), float(v)) for t, v in assay.get("viscosity_cst", {}).items()
        if v is not None and finite_float(v, None) is not None and float(v) > 0
    )
    if not points:
        return None
    for t, v in points:
        if abs(temp_c - t) < 1e-9:
            return v
    if len(points) < 2 or temp_c < points[0][0] or temp_c > points[-1][0]:
        return None
    for (t1, v1), (t2, v2) in zip(points[:-1], points[1:]):
        if t1 <= temp_c <= t2:
            f = (temp_c - t1) / (t2 - t1)
            return v1 + f * (v2 - v1)
    return None


def refutas_blend_viscosity(viscosities_cst: Sequence[float], volume_fractions: Sequence[float]) -> Optional[float]:
    if len(viscosities_cst) != len(volume_fractions) or not viscosities_cst:
        return None
    if any(v is None or v <= 0 for v in viscosities_cst):
        return None
    xsum = sum(volume_fractions)
    if xsum <= 0:
        return None
    x = [v / xsum for v in volume_fractions]
    vbn = [14.534 * math.log(math.log(v + 0.8)) + 10.975 for v in viscosities_cst]
    blend_vbn = sum(xi * bi for xi, bi in zip(x, vbn))
    result = math.exp(math.exp((blend_vbn - 10.975) / 14.534)) - 0.8
    return result if math.isfinite(result) and result > 0 else None


def blend_properties(fractions: Sequence[float], assays: Dict[str, Any], temp_c: float,
                     measured_viscosity_cst: Optional[float] = None) -> Dict[str, Any]:
    if len(fractions) != len(CRUDE_NAMES):
        raise ValueError("Three crude fractions are required.")
    x = np.asarray(fractions, dtype=float)
    if np.any(x < 0) or not np.isclose(float(x.sum()), 1.0, atol=1e-5):
        raise ValueError("Crude fractions must be non-negative and sum to 100%.")
    sgs = np.array([141.5 / (131.5 + float(assays[n]["api"])) for n in CRUDE_NAMES])
    sg_mix = float(np.dot(x, sgs))
    api_mix = 141.5 / sg_mix - 131.5
    rho_ref = sg_mix * 999.016
    rho_temp = rho_ref * (1.0 - 0.00065 * (temp_c - 15.56))

    active_idx = [i for i, f in enumerate(x) if f > 1e-8]
    active_names = [CRUDE_NAMES[i] for i in active_idx]
    active_x = [float(x[i]) for i in active_idx]
    mass_weights = x * sgs
    mass_weights = mass_weights / mass_weights.sum()

    if measured_viscosity_cst is not None and measured_viscosity_cst > 0:
        mu_cst = float(measured_viscosity_cst)
        viscosity_basis = "Measured blend viscosity"
    else:
        crude_viscosities = [viscosity_at_temperature(assays[n], temp_c) for n in active_names]
        mu_cst = refutas_blend_viscosity(crude_viscosities, active_x) if all(v is not None for v in crude_viscosities) else None
        viscosity_basis = "Refutas screening estimate" if mu_cst is not None else "Unavailable: measured blend viscosity required"

    sulphur_values = [assays[n].get("sulphur_wt_pct") for n in CRUDE_NAMES]
    sulphur = None
    if all(sulphur_values[i] is not None for i in active_idx):
        sulphur = float(sum(mass_weights[i] * sulphur_values[i] for i in active_idx))

    sara = None
    cii = None
    sara_sets = [assays[n].get("sara_wt_pct") for n in CRUDE_NAMES]
    if all(sara_sets[i] is not None and all(sara_sets[i].get(k) is not None for k in ("saturates", "aromatics", "resins", "asphaltenes")) for i in active_idx):
        sara = {
            key: float(sum(mass_weights[i] * sara_sets[i][key] for i in active_idx))
            for key in ("saturates", "aromatics", "resins", "asphaltenes")
        }
        denominator = sara["aromatics"] + sara["resins"]
        cii = (sara["saturates"] + sara["asphaltenes"]) / denominator if denominator > 0 else None

    return {
        "api": api_mix,
        "sg": sg_mix,
        "rho_ref_kg_m3": rho_ref,
        "rho_temp_kg_m3": rho_temp,
        "viscosity_cst": mu_cst,
        "viscosity_basis": viscosity_basis,
        "sulphur_wt_pct": sulphur,
        "sara": sara,
        "cii": cii,
        "active_crudes": active_names,
    }


def coloured_tank_phase_figure(
    shell_height_m: float,
    diameter_m: float,
    free_water_m3: float,
    rag_layer_m3: float,
    oil_rich_m3: float,
    droplet_d_m: Optional[np.ndarray] = None,
    droplet_weights: Optional[np.ndarray] = None,
    droplet_velocities_m_s: Optional[np.ndarray] = None,
    elapsed_h: float = 0.0,
    title: str = "Tank phase profile",
) -> Tuple[go.Figure, Dict[str, float]]:
    """Render separate bottom-water, rag/emulsion and oil-rich layers.

    Layer elevations are calculated from entered volumes and a cylindrical
    cross-section. This is a visual inventory representation, not a radar,
    interface instrument, tank CFD solution or substitute for the tank table.
    """
    if shell_height_m <= 0 or diameter_m <= 0:
        raise ValueError("Tank shell height and diameter must be positive.")
    for value in (free_water_m3, rag_layer_m3, oil_rich_m3):
        if value < 0:
            raise ValueError("Tank phase volumes cannot be negative.")

    radius = diameter_m / 2.0
    area = math.pi * radius**2
    h_water = free_water_m3 / area
    h_rag = rag_layer_m3 / area
    h_oil = oil_rich_m3 / area
    z_water_top = h_water
    z_rag_top = h_water + h_rag
    z_liquid_top = z_rag_top + h_oil
    plot_top = max(shell_height_m, z_liquid_top, 0.5) * 1.08

    fig = go.Figure()
    theta = np.linspace(0.0, 2.0 * np.pi, 80)

    def add_phase(name: str, z0: float, z1: float, color: str, opacity: float):
        if z1 <= z0 + 1e-9:
            return
        theta_grid, z_grid = np.meshgrid(theta, np.array([z0, z1]))
        x_grid = radius * np.cos(theta_grid)
        y_grid = radius * np.sin(theta_grid)
        fig.add_trace(go.Surface(
            x=x_grid, y=y_grid, z=z_grid,
            surfacecolor=np.zeros_like(z_grid),
            colorscale=[[0.0, color], [1.0, color]],
            showscale=False, opacity=opacity, name=name,
            hovertemplate=f"{name}<br>Elevation: %{{z:.2f}} m<extra></extra>",
            showlegend=True,
        ))
        # Horizontal top surface makes the phase boundary visually explicit.
        radial = np.linspace(0.0, radius, 18)
        rr, tt = np.meshgrid(radial, theta)
        xx, yy = rr * np.cos(tt), rr * np.sin(tt)
        zz = np.full_like(xx, z1)
        fig.add_trace(go.Surface(
            x=xx, y=yy, z=zz,
            surfacecolor=np.zeros_like(zz),
            colorscale=[[0.0, color], [1.0, color]],
            showscale=False, opacity=min(opacity + 0.08, 0.9),
            name=f"{name} interface", showlegend=False,
            hovertemplate=f"{name} interface<br>%{{z:.2f}} m<extra></extra>",
        ))

    # Bottom-to-top order: free water, rag/emulsion, oil-rich crude.
    add_phase("Free water — bottom layer", 0.0, z_water_top, "#0877B9", 0.86)
    add_phase("Rag / water-rich emulsion", z_water_top, z_rag_top, "#B66B35", 0.88)
    add_phase("Oil-rich crude with dispersed water", z_rag_top, z_liquid_top, "#E3B84D", 0.48)

    # Shell rings and vertical shell lines. The shell top remains at its entered height.
    for z_level, label in ((0.0, "Tank bottom"), (shell_height_m, "Shell top / roof reference")):
        fig.add_trace(go.Scatter3d(
            x=radius * np.cos(theta), y=radius * np.sin(theta),
            z=np.full_like(theta, z_level), mode="lines", name=label,
            line=dict(color="#596B7A", width=5), showlegend=True,
        ))
    for angle in np.linspace(0, 2*np.pi, 12, endpoint=False):
        fig.add_trace(go.Scatter3d(
            x=[radius*np.cos(angle), radius*np.cos(angle)],
            y=[radius*np.sin(angle), radius*np.sin(angle)],
            z=[0, shell_height_m], mode="lines", showlegend=False,
            line=dict(color="#8B9AA6", width=2),
        ))

    # Suspended droplet markers remain above the rag layer; they are not
    # intended to represent the actual count or exact 3D spatial distribution.
    if droplet_d_m is not None and droplet_weights is not None and len(droplet_d_m) > 0 and z_liquid_top > z_rag_top + 0.05:
        rng = np.random.default_rng(2026)
        w = np.asarray(droplet_weights, dtype=float)
        w = np.maximum(w, 0.0)
        if w.sum() > 0:
            w = w / w.sum()
            count = 180
            idx = rng.choice(len(droplet_d_m), size=count, p=w)
            ds = np.asarray(droplet_d_m)[idx]
            r_points = radius * 0.82 * np.sqrt(rng.random(count))
            a_points = 2.0 * np.pi * rng.random(count)
            x_points = r_points * np.cos(a_points)
            y_points = r_points * np.sin(a_points)
            z0_points = rng.uniform(z_rag_top + 0.04, z_liquid_top, count)
            if droplet_velocities_m_s is not None:
                v = np.asarray(droplet_velocities_m_s)[idx]
                z_points = np.maximum(z_rag_top + 0.03, z0_points - v * max(elapsed_h, 0.0) * 3600.0)
            else:
                z_points = z0_points
            fig.add_trace(go.Scatter3d(
                x=x_points, y=y_points, z=z_points, mode="markers",
                name="Dispersed water droplets",
                marker=dict(
                    size=np.clip(ds * 1e6 / 35.0, 2.0, 8.0),
                    color=ds * 1e6, colorscale="Blues", opacity=0.85,
                    colorbar=dict(title="Droplet<br>diameter (µm)"),
                ),
            ))

    # Phase labels just outside the cylinder.
    label_x = radius * 1.18
    label_z = [max(h_water * 0.5, 0.05), z_water_top + h_rag * 0.5, z_rag_top + h_oil * 0.55]
    label_text = [
        f"FREE WATER<br>{free_water_m3:,.0f} m³",
        f"RAG / EMULSION<br>{rag_layer_m3:,.0f} m³",
        f"OIL-RICH PHASE<br>{oil_rich_m3:,.0f} m³",
    ]
    for z_label, text_label, color in zip(label_z, label_text, ["#0877B9", "#A85B2D", "#9D781D"]):
        if z_label <= z_liquid_top and z_label >= 0:
            fig.add_trace(go.Scatter3d(
                x=[label_x], y=[0], z=[z_label], mode="text", text=[text_label],
                textfont=dict(color=color, size=11), showlegend=False,
                hoverinfo="skip",
            ))

    overflow = z_liquid_top > shell_height_m + 1e-6
    fig.update_layout(
        title=title, height=560,
        margin=dict(l=0, r=0, t=45, b=0),
        legend=dict(orientation="h", yanchor="bottom", y=0.01, x=0.0),
        scene=dict(
            xaxis=dict(title="", visible=False, range=[-radius*1.45, radius*1.8]),
            yaxis=dict(title="", visible=False, range=[-radius*1.15, radius*1.15]),
            zaxis=dict(title="Elevation (m)", range=[0, plot_top]),
            aspectmode="manual",
            aspectratio=dict(x=1.0, y=1.0, z=max(0.35, min(1.8, plot_top / max(diameter_m, 1e-6)))),
            camera=dict(eye=dict(x=1.65, y=1.6, z=1.0)),
        ),
    )
    return fig, {
        "free_water_height_m": h_water,
        "rag_height_m": h_rag,
        "oil_rich_height_m": h_oil,
        "total_liquid_height_m": z_liquid_top,
        "overflow": float(overflow),
    }


# -----------------------------------------------------------------------------
# DROPLET SIZE DISTRIBUTION AND GRAVITY SETTLING
# -----------------------------------------------------------------------------

def parse_dsd_csv(uploaded_file) -> Tuple[np.ndarray, np.ndarray, str]:
    """CSV must contain diameter_um,volume_fraction. Fractions are normalised."""
    if uploaded_file is None:
        raise ValueError("No DSD file was selected.")
    text = uploaded_file.getvalue().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not {"diameter_um", "volume_fraction"}.issubset(set(reader.fieldnames)):
        raise ValueError("DSD CSV requires columns: diameter_um, volume_fraction.")
    diameters, fractions = [], []
    for row in reader:
        d = finite_float(row.get("diameter_um"), None)
        f = finite_float(row.get("volume_fraction"), None)
        if d is not None and f is not None and d > 0 and f >= 0:
            diameters.append(d)
            fractions.append(f)
    if len(diameters) < 3 or sum(fractions) <= 0:
        raise ValueError("At least three valid positive diameter classes are required.")
    order = np.argsort(diameters)
    d = np.asarray(diameters, dtype=float)[order] * 1e-6
    w = np.asarray(fractions, dtype=float)[order]
    w = w / w.sum()
    return d, w, "Measured CSV volume distribution"


def lognormal_volume_dsd(d10_um: float, d50_um: float, d90_um: float,
                         n_classes: int = 80) -> Tuple[np.ndarray, np.ndarray]:
    """Approximate a volume-based lognormal DSD from measured volume percentiles."""
    if not (0 < d10_um <= d50_um <= d90_um):
        raise ValueError("Require 0 < D10 <= D50 <= D90.")
    sigma = (math.log(d90_um) - math.log(d10_um)) / (2.0 * 1.281551565545)
    sigma = max(sigma, 0.04)
    dmin = max(d10_um / 5.0, 0.05)
    dmax = max(d90_um * 5.0, d50_um * 5.0)
    d_um = np.geomspace(dmin, dmax, n_classes)
    z = (np.log(d_um) - math.log(d50_um)) / sigma
    # Density per logarithmic diameter interval.
    weights = np.exp(-0.5 * z**2)
    weights = weights / weights.sum()
    return d_um * 1e-6, weights


def distribution_percentile(d_m: np.ndarray, volume_weights: np.ndarray, q: float) -> float:
    order = np.argsort(d_m)
    d = d_m[order]
    w = volume_weights[order] / volume_weights.sum()
    cumulative = np.cumsum(w)
    return float(np.interp(q, cumulative, d) * 1e6)


def distribution_metrics(d_m: np.ndarray, volume_weights: np.ndarray) -> Dict[str, float]:
    w = np.asarray(volume_weights, dtype=float)
    w = w / w.sum()
    d = np.asarray(d_m, dtype=float)
    # Convert volume weights to number weights for D32 and D43.
    v_drop = np.pi * d**3 / 6.0
    number_rel = w / v_drop
    d32 = float(np.sum(number_rel * d**3) / np.sum(number_rel * d**2)) * 1e6
    d43 = float(np.sum(number_rel * d**4) / np.sum(number_rel * d**3)) * 1e6
    return {
        "D10 (volume) µm": distribution_percentile(d, w, 0.10),
        "D50 (volume) µm": distribution_percentile(d, w, 0.50),
        "D90 (volume) µm": distribution_percentile(d, w, 0.90),
        "D32 µm": d32,
        "D43 µm": d43,
        "Volume fraction <20 µm": float(w[d * 1e6 < 20].sum()),
        "Volume fraction <50 µm": float(w[d * 1e6 < 50].sum()),
    }


def terminal_velocity_spherical_drag(d_m: np.ndarray, rho_o: float, rho_w: float,
                                     mu_pa_s: float) -> Tuple[np.ndarray, np.ndarray]:
    """Equivalent-sphere terminal velocity with Stokes/Schiller-Naumann drag.

    Deformable-droplet shape, surfactant immobilisation and non-Newtonian
    effects are not represented; verify against settling-column data.
    """
    d = np.asarray(d_m, dtype=float)
    delta_rho = rho_w - rho_o
    if delta_rho <= 0 or mu_pa_s <= 0 or rho_o <= 0:
        return np.zeros_like(d), np.zeros_like(d)
    v = delta_rho * G * d**2 / (18.0 * mu_pa_s)
    for _ in range(60):
        re = rho_o * v * d / mu_pa_s
        cd = np.where(
            re < 1000.0,
            np.where(re > 1e-12, 24.0 / np.maximum(re, 1e-12) * (1.0 + 0.15 * np.maximum(re, 1e-12)**0.687), 1e12),
            0.44,
        )
        v_new = np.sqrt(np.maximum(4.0 * d * delta_rho * G / (3.0 * cd * rho_o), 0.0))
        v = 0.5 * v + 0.5 * v_new
    re = rho_o * v * d / mu_pa_s
    # Strict Stokes correction in the very-low-Re range.
    stokes = delta_rho * G * d**2 / (18.0 * mu_pa_s)
    v = np.where(re < 0.1, stokes, v)
    re = rho_o * v * d / mu_pa_s
    return v, re


def settling_capture_fraction(time_h: float, d_m: np.ndarray, volume_weights: np.ndarray,
                              rho_o: float, rho_w: float, mu_pa_s: float,
                              water_cut_pct: float, height_m: float,
                              hindered_exponent: float = 3.5) -> Tuple[float, np.ndarray, np.ndarray]:
    """Volume capture for droplets initially uniform over the settling height.

    Hindered settling uses a user-calibrated exponent. This model excludes
    in-tank coalescence, local concentration stratification and CFD effects.
    """
    velocities, reynolds = terminal_velocity_spherical_drag(d_m, rho_o, rho_w, mu_pa_s)
    phi = min(max(water_cut_pct / 100.0, 0.0), 0.95)
    hindered = max(1.0 - phi, 0.01) ** max(hindered_exponent, 0.0)
    vh = velocities * hindered
    capture_by_class = np.clip(vh * time_h * 3600.0 / max(height_m, 1e-6), 0.0, 1.0)
    weights = volume_weights / volume_weights.sum()
    return float(np.dot(weights, capture_by_class)), vh, reynolds


def time_to_capture(target_fraction: float, d_m: np.ndarray, volume_weights: np.ndarray,
                    rho_o: float, rho_w: float, mu_pa_s: float,
                    water_cut_pct: float, height_m: float,
                    hindered_exponent: float = 3.5) -> Tuple[Optional[float], np.ndarray, np.ndarray]:
    if not 0 < target_fraction < 1:
        raise ValueError("Target capture fraction must be between 0 and 1.")
    _, vh, re = settling_capture_fraction(0.0, d_m, volume_weights, rho_o, rho_w, mu_pa_s, water_cut_pct, height_m, hindered_exponent)
    lo, hi = 0.0, 24.0 * 365.0
    captured_hi, _, _ = settling_capture_fraction(hi, d_m, volume_weights, rho_o, rho_w, mu_pa_s, water_cut_pct, height_m, hindered_exponent)
    if captured_hi < target_fraction:
        return None, vh, re
    for _ in range(75):
        mid = 0.5 * (lo + hi)
        captured, _, _ = settling_capture_fraction(mid, d_m, volume_weights, rho_o, rho_w, mu_pa_s, water_cut_pct, height_m, hindered_exponent)
        if captured >= target_fraction:
            hi = mid
        else:
            lo = mid
    return hi, vh, re


def tank_settling_prediction(tank: Dict[str, Any], assays: Dict[str, Any],
                             hindered_exponent: float = 3.5,
                             target_fraction: float = 0.90) -> Dict[str, Any]:
    crude_total = tank_crude_volume(tank)
    if crude_total <= 0:
        return {"available": False, "reason": "No crude inventory recorded."}
    fractions = tank_crude_fractions(tank)
    properties = blend_properties(
        fractions, assays, float(tank.get("temperature_c", 40.0)),
        measured_viscosity_cst=finite_float(tank.get("measured_blend_viscosity_cst"), None)
    )
    if properties["viscosity_cst"] is None:
        return {"available": False, "reason": "Blend viscosity unavailable. Enter a measured blend viscosity or complete the active crude assay."}
    dsd = tank.get("dsd", {})
    try:
        d_m, weights = lognormal_volume_dsd(float(dsd["d10_um"]), float(dsd["d50_um"]), float(dsd["d90_um"]))
    except (ValueError, KeyError, TypeError):
        return {"available": False, "reason": "Valid volume-based D10, D50 and D90 are required."}
    mu = properties["viscosity_cst"] * 1e-6 * properties["rho_temp_kg_m3"]
    water_cut = tank_water_cut_pct(tank)
    elapsed = parse_iso_elapsed_hours(tank.get("last_mix_at"))
    t_capture, vh, re = time_to_capture(
        target_fraction, d_m, weights,
        properties["rho_temp_kg_m3"], RHO_WATER_REFERENCE,
        mu, water_cut,
        float(tank.get("tank_height_m") or 15.0),
        hindered_exponent,
    )
    captured = None
    if elapsed is not None:
        captured, _, _ = settling_capture_fraction(
            elapsed, d_m, weights,
            properties["rho_temp_kg_m3"], RHO_WATER_REFERENCE,
            mu, water_cut, float(tank.get("tank_height_m") or 15.0),
            hindered_exponent,
        )
    return {
        "available": t_capture is not None,
        "reason": "" if t_capture is not None else "Target capture not reached within the model horizon.",
        "t_capture_h": t_capture,
        "elapsed_h": elapsed,
        "remaining_h": max(t_capture - elapsed, 0.0) if t_capture is not None and elapsed is not None else None,
        "captured_fraction_est": captured,
        "properties": properties,
        "d_m": d_m,
        "weights": weights,
        "vh": vh,
        "re": re,
        "mu_pa_s": mu,
        "water_cut_pct": water_cut,
    }


def interpolate_strapping(curve: Sequence[Dict[str, float]], level_mm: float) -> Optional[float]:
    points = sorted((float(x["level_mm"]), float(x["volume_m3"])) for x in curve)
    if len(points) < 2 or level_mm < points[0][0] or level_mm > points[-1][0]:
        return None
    for (h1, v1), (h2, v2) in zip(points[:-1], points[1:]):
        if h1 <= level_mm <= h2:
            if h2 == h1:
                return None
            f = (level_mm - h1) / (h2 - h1)
            return v1 + f * (v2 - v1)
    return points[-1][1]


def parse_strapping_csv(uploaded_file) -> List[Dict[str, float]]:
    if uploaded_file is None:
        raise ValueError("No tank strapping CSV selected.")
    text = uploaded_file.getvalue().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    required = {"level_mm", "volume_m3"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise ValueError("Strapping CSV must have columns level_mm,volume_m3.")
    points = []
    for row in reader:
        h = finite_float(row.get("level_mm"), None)
        v = finite_float(row.get("volume_m3"), None)
        if h is not None and v is not None and h >= 0 and v >= 0:
            points.append({"level_mm": h, "volume_m3": v})
    points.sort(key=lambda x: x["level_mm"])
    if len(points) < 2 or any(points[i]["volume_m3"] > points[i+1]["volume_m3"] for i in range(len(points)-1)):
        raise ValueError("Strapping table needs at least two increasing level/volume pairs.")
    return points


# -----------------------------------------------------------------------------
# CUSTODY, HYDRAULICS, AND STATIC SCREENING
# -----------------------------------------------------------------------------

def custody_volumes(tov_m3: float, free_water_m3: float,
                    vcf: float, bsw_pct: float, sediment_pct: float = 0.0) -> Dict[str, float]:
    if min(tov_m3, free_water_m3, bsw_pct, sediment_pct) < 0 or free_water_m3 > tov_m3:
        raise ValueError("Check TOV, free-water and percentage inputs.")
    if not 0 < vcf <= 1.2:
        raise ValueError("VCF is outside the broad input validation range.")
    gov = tov_m3 - free_water_m3
    gsv = gov * vcf
    nsv = gsv * max(0.0, 1.0 - (bsw_pct + sediment_pct) / 100.0)
    return {"GOV_m3": gov, "GSV_m3": gsv, "NSV_m3": nsv}


def line_hydraulics(flow_m3_h: float, id_mm: float, rho: float, mu_pa_s: float) -> Dict[str, float]:
    if flow_m3_h < 0 or id_mm <= 0 or rho <= 0 or mu_pa_s <= 0:
        raise ValueError("Flow, diameter, density and viscosity must be valid positive values.")
    q = flow_m3_h / 3600.0
    d = id_mm / 1000.0
    area = math.pi * d**2 / 4.0
    velocity = q / area
    re = rho * velocity * d / mu_pa_s
    return {"velocity_m_s": velocity, "reynolds": re, "area_m2": area}


def electric_relaxation_time_s(conductivity_ps_m: float, relative_permittivity: float) -> Optional[float]:
    if conductivity_ps_m <= 0 or relative_permittivity <= 0:
        return None
    return relative_permittivity * EPSILON_0 / (conductivity_ps_m * 1e-12)


# -----------------------------------------------------------------------------
# NINE-TANK INVENTORY TRANSACTIONS
# -----------------------------------------------------------------------------

def apply_opening_inventory(tank: Dict[str, Any], total_m3: float,
                            fractions_pct: Sequence[float], water_cut_pct: float,
                            free_water_m3: float, rag_m3: float) -> None:
    if total_m3 < 0 or free_water_m3 < 0 or rag_m3 < 0:
        raise ValueError("Inventory values cannot be negative.")
    if len(fractions_pct) != 3 or not math.isclose(sum(fractions_pct), 100.0, abs_tol=0.05):
        raise ValueError("Opening crude percentages must total 100%.")
    if not 0 <= water_cut_pct < 100:
        raise ValueError("Dispersed water cut must be between 0 and 100%.")
    emulsion_volume = total_m3 - free_water_m3 - rag_m3
    if emulsion_volume < 0:
        raise ValueError("Free water and rag volume exceed total inventory.")
    dispersed_water = emulsion_volume * water_cut_pct / 100.0
    crude_volume = emulsion_volume - dispersed_water
    tank["crude_m3"] = {name: crude_volume * fractions_pct[i] / 100.0 for i, name in enumerate(CRUDE_NAMES)}
    tank["dispersed_water_m3"] = dispersed_water
    tank["free_water_m3"] = free_water_m3
    tank["rag_layer_m3"] = rag_m3
    tank["free_water_confirmed"] = False
    tank["water_measurement_method"] = "Not confirmed after reconciliation"
    tank["water_level_mm"] = None
    tank["quality"]["released"] = False
    tank["role"] = "Quality hold" if total_m3 > 0 else "Available / idle"
    tank["last_mix_at"] = utc_now_iso() if total_m3 > 0 else None
    add_history(tank, "Opening inventory reconciliation", "Opening inventory entered; quality release reset.", total_m3)


def record_receipt(tank: Dict[str, Any], receipt_m3: float,
                   fractions_pct: Sequence[float], incoming_wc_pct: float,
                   receipt_temp_c: float, compatibility_approved: bool) -> None:
    if receipt_m3 <= 0:
        raise ValueError("Receipt volume must be greater than zero.")
    if len(fractions_pct) != 3 or not math.isclose(sum(fractions_pct), 100.0, abs_tol=0.05):
        raise ValueError("Incoming crude percentages must total 100%.")
    if not 0 <= incoming_wc_pct < 100:
        raise ValueError("Incoming dispersed water cut must be from 0 to below 100%.")
    if tank.get("role") in ("Offline / maintenance", "Water draw-off", "CDU charging", "CDU-ready"):
        raise ValueError(f"Receipt is not permitted while tank role is {tank.get('role')}.")
    old_active = {name for name, vol in tank["crude_m3"].items() if vol > 0.01}
    new_active = {CRUDE_NAMES[i] for i, pct in enumerate(fractions_pct) if pct > 0.01}
    if len(old_active.union(new_active)) > 1 and not compatibility_approved:
        raise ValueError("A multi-crude receipt / heel combination requires recorded compatibility approval.")
    limit = tank.get("working_capacity_m3")
    if limit is None or limit <= 0:
        raise ValueError("Set an approved working capacity before recording a receipt.")
    if tank_gross_volume(tank) + receipt_m3 > limit + 1e-6:
        raise ValueError("Receipt would exceed the configured working capacity.")
    incoming_water = receipt_m3 * incoming_wc_pct / 100.0
    incoming_crude = receipt_m3 - incoming_water
    for i, name in enumerate(CRUDE_NAMES):
        tank["crude_m3"][name] += incoming_crude * fractions_pct[i] / 100.0
    tank["dispersed_water_m3"] += incoming_water
    tank["temperature_c"] = receipt_temp_c
    tank["last_receipt_at"] = utc_now_iso()
    tank["last_mix_at"] = utc_now_iso()
    tank["free_water_confirmed"] = False
    tank["water_measurement_method"] = "Not confirmed after receipt"
    tank["water_level_mm"] = None
    tank["dsd"]["source"] = "Estimated — obtain post-receipt sample"
    invalidate_quality(tank, "new receipt / composition changed")
    tank["role"] = "Settling / conditioning"
    add_history(tank, "Receipt completed", f"{receipt_m3:.1f} m³; incoming water cut {incoming_wc_pct:.2f}%; recipe {dict(zip(CRUDE_NAMES, fractions_pct))}", receipt_m3)


def record_water_draw(tank: Dict[str, Any], draw_m3: float,
                      rate_m3_h: float, measurement_confirmed: bool,
                      destination_available: bool, line_up_verified: bool,
                      permit_confirmed: bool) -> float:
    if draw_m3 <= 0 or rate_m3_h <= 0:
        raise ValueError("Drain volume and approved rate must be positive.")
    if tank.get("role") != "Water draw-off":
        raise ValueError("Set the tank role to Water draw-off after confirming the free-water measurement.")
    if not measurement_confirmed or not tank.get("free_water_confirmed", False):
        raise ValueError("Confirmed free-water measurement is required before recording draw-off.")
    if not destination_available or not line_up_verified or not permit_confirmed:
        raise ValueError("Receiving-system availability, line-up and permit/authorisation checks are required.")
    if draw_m3 > tank["free_water_m3"] + 1e-6:
        raise ValueError("Requested draw exceeds confirmed free-water inventory. Rag is not included.")
    tank["free_water_m3"] -= draw_m3
    tank["free_water_confirmed"] = False
    tank["water_measurement_method"] = "Re-measure after draw-off"
    tank["water_level_mm"] = None
    tank["approved_drain_rate_m3_h"] = rate_m3_h
    tank["role"] = "Settling / conditioning" if tank["free_water_m3"] > 0.1 else "Quality hold"
    invalidate_quality(tank, "water draw-off changed tank condition")
    add_history(tank, "Free-water draw-off recorded", f"Actual free-water draw {draw_m3:.1f} m³ at {rate_m3_h:.1f} m³/h; calculated ideal duration {draw_m3/rate_m3_h:.2f} h. Rag layer excluded.", draw_m3)
    return draw_m3 / rate_m3_h


def record_quality_release(tank: Dict[str, Any], bsw_pct: float,
                           bsw_limit_pct: float, salt_mg_l: float,
                           salt_limit_mg_l: float,
                           compatibility_approved: bool,
                           bottom_water_checked: bool) -> None:
    if min(bsw_pct, bsw_limit_pct, salt_mg_l, salt_limit_mg_l) < 0:
        raise ValueError("Laboratory results and limits cannot be negative.")
    if not compatibility_approved:
        raise ValueError("Blend compatibility approval has not been recorded.")
    if not bottom_water_checked or not tank.get("free_water_confirmed", False):
        raise ValueError("A current bottom-water assessment is required.")
    if bsw_pct > bsw_limit_pct or salt_mg_l > salt_limit_mg_l:
        tank["quality"].update({
            "released": False, "bsw_pct": bsw_pct, "salt_mg_l": salt_mg_l,
            "bsw_limit_pct": bsw_limit_pct, "salt_limit_mg_l": salt_limit_mg_l,
            "compatibility_approved": compatibility_approved,
            "bottom_water_checked": bottom_water_checked,
            "sample_at": utc_now_iso(),
            "release_note": "HOLD: one or more entered laboratory results exceed the entered limits.",
        })
        tank["role"] = "Quality hold"
        raise ValueError("Tank remains on quality hold: laboratory result exceeds the entered limit.")
    tank["quality"].update({
        "released": True, "bsw_pct": bsw_pct, "salt_mg_l": salt_mg_l,
        "bsw_limit_pct": bsw_limit_pct, "salt_limit_mg_l": salt_limit_mg_l,
        "compatibility_approved": compatibility_approved,
        "bottom_water_checked": bottom_water_checked,
        "sample_at": utc_now_iso(),
        "release_note": "Manual laboratory release recorded against user-entered limits.",
    })
    tank["role"] = "CDU-ready"
    add_history(tank, "Quality release recorded", f"BS&W {bsw_pct:.4f}% (limit {bsw_limit_pct:.4f}%); salt {salt_mg_l:.2f} mg/L (limit {salt_limit_mg_l:.2f} mg/L).")


def record_cdu_withdrawal(tank: Dict[str, Any], volume_m3: float,
                          line_up_verified: bool) -> Dict[str, float]:
    if volume_m3 <= 0:
        raise ValueError("CDU withdrawal volume must be positive.")
    if not tank.get("quality", {}).get("released", False):
        raise ValueError("Tank does not have a current recorded quality release.")
    if tank.get("role") not in ("CDU-ready", "CDU charging"):
        raise ValueError("Set the tank role to CDU-ready or CDU charging before recording withdrawal.")
    if not line_up_verified:
        raise ValueError("CDU line-up verification is required.")
    available = tank_oil_rich_volume(tank)
    if volume_m3 > available + 1e-6:
        raise ValueError("Requested withdrawal exceeds oil-rich inventory; free water and rag are excluded.")
    if available <= 0:
        raise ValueError("No oil-rich inventory is available.")
    fraction = volume_m3 / available
    removed = {}
    for name in CRUDE_NAMES:
        amount = tank["crude_m3"][name] * fraction
        tank["crude_m3"][name] -= amount
        removed[name] = amount
    water_removed = tank["dispersed_water_m3"] * fraction
    tank["dispersed_water_m3"] -= water_removed
    removed["Dispersed water"] = water_removed
    invalidate_quality(tank, "partial withdrawal; re-sample residual tank before next release")
    tank["role"] = "Quality hold" if tank_oil_rich_volume(tank) > 0.1 else "Available / idle"
    add_history(tank, "CDU withdrawal recorded", f"{volume_m3:.1f} m³ oil-rich stream withdrawn proportionally; free water and rag were not included.", volume_m3)
    return removed


# -----------------------------------------------------------------------------
# SCENARIO LIBRARY CARRIED FORWARD FROM THE ORIGINAL SOURCE
# -----------------------------------------------------------------------------

SCENARIOS = {'1. Baseline: Optimal Kirkuk Settling': {'tab': 'Settling', 'context': 'A routine 500,000 bbl export tank operation in Ceyhan. Kirkuk crude arrives at 45°C. All systems nominal.', 'impact': 'Achieves 24-hour settling. Zero demurrage. Maximizes export margin.', 'ref': 'API MPMS Chapter 17.1', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 60, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, "2. The 'Rag Layer' Nightmare (Shell Martinez)": {'tab': 'Settling', 'context': 'Inspired by the 1998 Shell Martinez refinery upset. Heavy Basrah crude is stored at 25°C with an 18% water cut. The demulsifier injection pump fails.', 'impact': 'Massive stable emulsion layer blinds the radar gauges, leading to a 48-hour pump blockage and $2M in demurrage.', 'ref': 'SPE 36641 - Crude Oil Emulsion Stability', 'p': {'crude': 'Basrah Medium', 'temp': 25, 'wc': 18.0, 'dem': 10, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '3. Arctic Winter Viscosity Shock': {'tab': 'Settling', 'context': 'A sudden cold snap drops tank temperatures to 15°C. Basrah Medium viscosity skyrockets, bringing Stokes settling to a halt.', 'impact': 'Water droplets remain suspended. The desalter is flooded, leading to severe overhead corrosion in the CDU.', 'ref': 'GPSA Engineering Data Book, Section 7', 'p': {'crude': 'Basrah Medium', 'temp': 15, 'wc': 5.0, 'dem': 20, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '4. Desalter Over-Shearing (Valve Throttling)': {'tab': 'Settling', 'context': 'Operators throttle the inlet gate valve to control flow, creating immense shear forces that shatter water droplets into 20-micron mist.', 'impact': 'Physical settling becomes impossible. Chemical demulsifier usage triples, costing $50k/day.', 'ref': 'SPE 115658 - Droplet Breakup in Chokes', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 5.0, 'dem': 80, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '5. Thermal Expansion Overflow (API 2350)': {'tab': 'Custody', 'context': 'A tank is filled to 98% capacity at 15°C. The cargo is heated to 65°C for pumping. Thermal expansion pushes the liquid past the High-High alarm.', 'impact': 'Environmental spill and VOC release. Fines exceed $500,000 under MARPOL Annex I.', 'ref': 'API 2350 - Overfill Protection', 'p': {'crude': 'Kirkuk', 'temp': 65, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '6. Custody Transfer Dispute (ASTM Table 6A vs 6B)': {'tab': 'Custody', 'context': "Ship's Bill of Lading is 12,400m³. Shore tank shows 12,200m³. The ship used generalized tables (6A) instead of crude tables (6B).", 'impact': 'A 0.5% discrepancy on a VLCC cargo equates to $1.5 Million. Arbitration required.', 'ref': 'ASTM D1250 / API MPMS 11.1', 'p': {'crude': 'Kirkuk', 'temp': 55, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '7. High BS&W Carryover (Desalter Wash Water)': {'tab': 'Custody', 'context': 'Desalter wash water rate is cut to save energy. Free water (FW) in the export tank rises to 500m³.', 'impact': 'You are paying for water. Refinery gets fined for off-spec crude.', 'ref': 'API MPMS Chapter 10.4', 'p': {'crude': 'Basrah Medium', 'temp': 45, 'wc': 15.0, 'dem': 30, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '8. Asphaltene Dropout (Bahia Blanca Crisis)': {'tab': 'Blending', 'context': 'Operators blend 80% heavy Basrah Medium with 20% ultra-light condensate to increase API.', 'impact': 'The light condensate strips resins from asphaltenes. Millions of barrels turn into solid sludge (CII > 1.0).', 'ref': 'SPE 25189 - Asphaltene Flocculation', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 20}}, '9. Sour Crude Blending Limit (MARPOL)': {'tab': 'Blending', 'context': 'To meet contract volume, operators blend high-sulphur Basrah into low-sulphur Kirkuk.', 'impact': 'Sulphur exceeds 3.5%. The receiving refinery rejects the cargo, forcing a distressed sale at a $5M loss.', 'ref': 'ISO 8754 - Sulphur Content', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 40}}, '10. SPM Switch Loading (Static Discharge)': {'tab': 'SPM', 'context': 'Loading crude immediately after Gasoline. Line conductivity is 10 pS/m. The relaxation time is too long.', 'impact': 'A static spark ignites the vapor space, causing a catastrophic explosion (like the 2009 Jaigad SPM incident).', 'ref': 'API RP 2003 - Protection Against Ignitions', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 10, 'blend_k': 50}}, '11. SPM Line Velocity Overspeed': {'tab': 'SPM', 'context': 'To cut demurrage costs, operators pump at 3500 m³/h through a 24-inch line.', 'impact': 'Velocity > 3.5 m/s generates immense turbulence and static charge. Risk of hose rupture.', 'ref': 'OCIMF Guidelines for Ship/Shore Safety', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 50, 'vel': 3.5, 'cond': 50, 'blend_k': 50}}, '12. Demulsifier Overdose (Phase Flip)': {'tab': 'Settling', 'context': 'Chemical injection pump gets stuck on 100% output.', 'impact': 'The surfactant concentration flips the emulsion from Water-in-Oil to Oil-in-Water, creating a persistent chemical sludge.', 'ref': 'SPE 65035 - Demulsifier Overdosing', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 100, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '13. Desalter Wash Water Failure (Chloride Attack)': {'tab': 'Settling', 'context': 'Wash water rate drops to zero due to a pump failure. Salts remain in the crude.', 'impact': 'Hydrolysis of MgCl2 and CaCl2 creates HCl gas in the crude tower, causing rapid corrosion and a refinery shutdown.', 'ref': 'NACE SP0590 - Control of Corrosion', 'p': {'crude': 'Basrah Medium', 'temp': 45, 'wc': 8.0, 'dem': 40, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '14. Tank Overfill (Buncefield Incident)': {'tab': 'Custody', 'context': 'Gauge fails. Operator relies on a single level sensor. Tank fills to 100%.', 'impact': 'Vapor cloud explosion. Total loss of the terminal. (Inspired by the 2005 Buncefield disaster).', 'ref': 'HSE Buncefield Investigation Report', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '15. Vapor Recovery Unit (VRU) Failure': {'tab': 'SPM', 'context': 'Loading light crude at 60°C while the VRU is offline.', 'impact': 'Breathing losses spike by 300%. Toxic H2S and VOCs released. Environmental agency fines.', 'ref': 'API 2517 - Evaporative Loss', 'p': {'crude': 'Kirkuk', 'temp': 60, 'wc': 2.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '16. Slop Tank Contamination': {'tab': 'Blending', 'context': 'A valve lines up wrong. 1000 bbl of slop tank waste is pumped into a 500,000 bbl export tank.', 'impact': 'API drops, water cut spikes, and CII becomes unstable. The entire cargo is downgraded.', 'ref': 'API 2610 - Terminal Design', 'p': {'crude': 'Basrah Medium', 'temp': 45, 'wc': 10.0, 'dem': 50, 'vel': 2.0, 'cond': 50, 'blend_k': 20}}, '17. Wax Appearance (Cold Basrah)': {'tab': 'Settling', 'context': 'Tank temperature drops to 25°C. Wax crystals precipitate from the Basrah Medium.', 'impact': 'Wax acts as a solid emulsifier. The rag layer becomes rock-hard and cannot be broken chemically.', 'ref': 'SPE 164124 - Wax and Emulsion Interactions', 'p': {'crude': 'Basrah Medium', 'temp': 25, 'wc': 5.0, 'dem': 20, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '18. Chemical Carryover (Refinery Poisoning)': {'tab': 'Custody', 'context': "Over-dosed demulsifier carries over into the ship's cargo.", 'impact': 'The downstream refinery catalyst is poisoned. The refiner claims $3M in damages.', 'ref': 'SPE 115658 - Demulsifier Side Effects', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 2.0, 'dem': 100, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '19. High Shear via Pump Recirculation': {'tab': 'Settling', 'context': 'Operators run the main transfer pump to mix the tank, creating extreme shear.', 'impact': 'All 100-micron droplets are shattered into 20-micron mist. Settling time goes from 24 hours to 3 weeks.', 'ref': 'API 2610 - Tank Mixing Systems', 'p': {'crude': 'Kirkuk', 'temp': 45, 'wc': 5.0, 'dem': 30, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}, '20. The Perfect Optimization (Digital Twin)': {'tab': 'Settling', 'context': 'Basrah Medium at 60°C with optimal demulsifier and low inlet shear.', 'impact': 'Achieves settling in under 12 hours. Maximizes terminal throughput and eliminates demurrage.', 'ref': 'Industry Best Practice', 'p': {'crude': 'Basrah Medium', 'temp': 60, 'wc': 3.0, 'dem': 90, 'vel': 2.0, 'cond': 50, 'blend_k': 50}}}


# Guided operating casebook: realistic training exercises, not claims that each
# scenario is a documented historical incident. Values are case inputs; model
# outputs are generated by the live application or stated in the user guide.
GUIDED_CASES = [
    {"id":"D1-01", "day":"Day 1 — Crude & emulsion physics", "title":"Fine-droplet Kirkuk emulsion", "story":"A Kirkuk stream reaches storage with a fine water-droplet population.", "inputs":["Crude: Kirkuk; temperature: 45°C; dispersed water cut: 5%.","Volume D10/D50/D90: 2/8/25 µm; settling height: 15 m; hindered exponent: 3.5.","Set target capture to 50% to examine the central part of the distribution."], "expected":["The model predicts approximately 1,307 h to 50% volume capture under its reduced-order assumptions.","The 90% target is not reached within the model's one-year search horizon for this input."], "lesson":"The fine tail dominates separation time. A single average diameter would hide the distribution effect."},
    {"id":"D1-02", "day":"Day 1 — Crude & emulsion physics", "title":"Coarser Kirkuk droplets", "story":"A second sample has a substantially coarser measured distribution at the same bulk conditions.", "inputs":["Crude: Kirkuk; 45°C; water cut: 5%; height: 15 m.","Volume D10/D50/D90: 25/80/200 µm; hindered exponent: 3.5.","Set target capture to 50%."], "expected":["Predicted 50% capture is approximately 13.3 h.","Some upper size classes are outside strict Stokes conditions; read the Reynolds-number warning and use the drag treatment shown by the app."], "lesson":"A shift in the measured DSD can materially change settling performance. Confirm the DSD method and representativeness."},
    {"id":"D1-03", "day":"Day 1 — Crude & emulsion physics", "title":"Basrah Medium winter temperature penalty", "story":"Compare the same Basrah Medium emulsion at a cold and a warmer tank temperature.", "inputs":["Basrah Medium; water cut: 10%; D10/D50/D90: 15/60/180 µm; height: 15 m.","Run once at 25°C and again at 45°C; use the entered assay viscosity interpolation.","Set target capture to 50%."], "expected":["At 25°C the estimated 50% capture time is approximately 200 h.","At 45°C the estimate falls to approximately 86.8 h, mainly because the entered viscosity is lower."], "lesson":"Separate viscosity-driven improvement from any measured change in droplet diameter. Heating is not automatically proof of coalescence."},
    {"id":"D1-04", "day":"Day 1 — Crude & emulsion physics", "title":"Hindered settling at higher water cut", "story":"The same Kirkuk emulsion is tested at two dispersed-water concentrations.", "inputs":["Kirkuk at 45°C; D10/D50/D90: 10/60/200 µm; height: 15 m.","Compare water cuts of 5% and 20%; retain hindered exponent 3.5.","Set target capture to 50%."], "expected":["At 5% water cut, predicted 50% capture is approximately 23.3 h.","At 20% water cut, predicted 50% capture is approximately 42.5 h."], "lesson":"Higher dispersed-phase concentration reduces the modelled settling velocity. The exponent must be calibrated against the actual crude emulsion."},
    {"id":"D1-05", "day":"Day 1 — Crude & emulsion physics", "title":"Measured post-treatment DSD comparison", "story":"A laboratory trial reports a coarser distribution after a treatment programme.", "inputs":["Kirkuk at 45°C; water cut: 5%; height: 15 m.","Pre-treatment D10/D50/D90: 5/20/60 µm.","Post-treatment measured D10/D50/D90: 15/60/180 µm; compare at 50% capture."], "expected":["The modelled 50% capture time changes from approximately 209 h to 23.2 h when the measured post-treatment DSD is entered."], "lesson":"The simulator compares measured before/after distributions; it does not infer that a particular chemical dosage caused the change."},
    {"id":"D2-06", "day":"Day 2 — Tanks & facilities", "title":"High-level approach on a 100,000 m³ tank", "story":"A tank is approaching its approved working limit during receipt.", "inputs":["Tank nominal capacity: 100,000 m³; approved working capacity: 90,000 m³.","Enter gross inventory: 88,000 m³; high level: 85,000 m³; high-high: 89,000 m³.","Complete independent protection and receipt-supervision checks only when verified from site records."], "expected":["Remaining working ullage: 2,000 m³.","The entered high-level setpoint is exceeded; high-high is not yet exceeded. The page displays a high-level warning."], "lesson":"Nominal capacity is not the working limit. The simulator display is not an overfill alarm or a substitute for the independent protection system."},
    {"id":"D2-07", "day":"Day 2 — Tanks & facilities", "title":"Separate free water from rag layer", "story":"A bottom survey identifies both a confirmed free-water layer and a separate rag band.", "inputs":["Use a training tank geometry: diameter 90 m and shell height 15 m.","Enter free water 350 m³, rag layer 90 m³, and oil-rich inventory 50,000 m³.","Set a valid measurement method and confirm the free-water assessment. Use a real tank strapping curve for site data."], "expected":["The coloured visual shows blue free water at the bottom, amber/brown rag above it and gold oil-rich crude above the rag.","The phase volumes remain separate in the tank inventory."], "lesson":"Do not count rag as pure free water or drain it using a free-water draw-off procedure."},
    {"id":"D2-08", "day":"Day 2 — Tanks & facilities", "title":"Water draw-off duration versus settling time", "story":"A tank has finished settling and a confirmed free-water inventory is available for controlled draw-off.", "inputs":["Set tank role to Water draw-off.","Confirmed free water: 600 m³; rag layer: 250 m³; approved planning draw rate: 50 m³/h.","Confirm current free-water measurement, destination capacity, line-up and permit/authorisation."], "expected":["Ideal hydraulic duration is 600/50 = 12 h.","The 250 m³ rag volume is excluded from the draw quantity."], "lesson":"Settling duration and drainage duration are different quantities. The actual stopping point is governed by the approved interface procedure."},
    {"id":"D2-09", "day":"Day 2 — Tanks & facilities", "title":"Receipt into a tank with a different crude heel", "story":"A Basrah Medium receipt is proposed into a tank containing a Kirkuk heel.", "inputs":["Opening inventory: 20,000 m³ Kirkuk; working capacity: 90,000 m³.","Record receipt: 15,000 m³; incoming recipe 100% Basrah Medium; incoming dispersed water cut 1%; receipt temperature 40°C.","First leave compatibility approval unchecked; then repeat with the documented approval and verified line-up."], "expected":["Without compatibility approval, the receipt transaction is rejected.","With approval and line-up, the tank records 20,000 m³ Kirkuk, 14,850 m³ Basrah Medium and 150 m³ dispersed water; total gross inventory becomes 35,000 m³."], "lesson":"The final tank blend includes the heel. A new receipt invalidates quality release and resets the settling clock."},
    {"id":"D2-10", "day":"Day 2 — Tanks & facilities", "title":"External floating-roof inspection hold point", "story":"A tank is scheduled for receipt but the external floating-roof drain and seal inspection is incomplete.", "inputs":["Open Day 2 for the selected tank.","Review roof drain/hose/valve, seals, legs/travel, roof position, ponding and shell/nozzle items.","Leave one inspection item incomplete and save the roof inspection record."], "expected":["The saved inspection record shows an incomplete checklist count.","The record does not certify tank integrity or replace the formal inspection programme."], "lesson":"Roof condition, product level and internal water-interface measurement are separate inspection and measurement tasks."},
    {"id":"D3-11", "day":"Day 3 — Blending & custody", "title":"50/50 Kirkuk and Basrah Medium blend", "story":"A terminal evaluates an equal-volume blend at 40°C.", "inputs":["Kirkuk 50%; Basrah Medium 50%; Turkish crude 0%; blend temperature 40°C."], "expected":["Calculated blend API is approximately 31.14°.","Refutas screening viscosity is approximately 7.64 cSt at 40°C.","Sulphur is approximately 2.90 wt%; CII is approximately 1.274 using the entered legacy assays."], "lesson":"API is blended through specific gravity, not direct arithmetic averaging. CII is only a screening indicator; carry out compatibility testing."},
    {"id":"D3-12", "day":"Day 3 — Blending & custody", "title":"Kirkuk-rich blend and screening CII", "story":"A proposed 80/20 Kirkuk/Basrah Medium blend is evaluated for feed planning.", "inputs":["Kirkuk 80%; Basrah Medium 20%; Turkish crude 0%; temperature 40°C."], "expected":["Calculated blend API approximately 32.96°.","Refutas screening viscosity approximately 5.90 cSt; sulphur approximately 2.51 wt%; CII approximately 1.327 using current entered assay values."], "lesson":"A lower blend sulphur does not prove compatibility. CII thresholds are not a universal pass/fail certificate."},
    {"id":"D3-13", "day":"Day 3 — Blending & custody", "title":"Heavy Turkish crude assay gap", "story":"A blend contains 15° API Turkish crude, but only its API value is known.", "inputs":["Kirkuk 20%; Basrah Medium 30%; Turkish crude 50%; temperature 40°C.","Leave Turkish viscosity, sulphur and SARA fields blank in the assay editor."], "expected":["Blend API can still be estimated at approximately 22.38° from the supplied API gravities.","Blend viscosity, sulphur and CII are unavailable because the Turkish assay is incomplete."], "lesson":"API gravity alone cannot establish viscosity, blend compatibility or settling performance. Enter a laboratory assay or measured blend viscosity."},
    {"id":"D3-14", "day":"Day 3 — Blending & custody", "title":"Custody-transfer water and correction reconciliation", "story":"A shore tank measurement is reconciled against a ship quantity.", "inputs":["TOV 12,400 m³; free water 150 m³; approved VCF 0.995; remaining BS&W 0.5%; sediment 0%."], "expected":["GOV = 12,250 m³; GSV = 12,188.75 m³; NSV = approximately 12,127.81 m³."], "lesson":"The VCF must come from the applicable approved standard/calculation system. This screen performs the arithmetic after VCF entry; it does not generate official petroleum tables."},
    {"id":"D3-15", "day":"Day 3 — Blending & custody", "title":"Invalid three-component recipe", "story":"An operator enters a blend recipe that totals more than 100%.", "inputs":["Enter Kirkuk 40%; Basrah Medium 40%; Turkish crude 30%."], "expected":["The blend percentages total 110%; the interface raises a validation error and does not calculate a blend."], "lesson":"A component balance must close before any blend property or inventory result is accepted."},
    {"id":"D4-16", "day":"Day 4 — Transfer & marine", "title":"High-flow transfer through a 600 mm line", "story":"A transfer rate is increased to reduce turnaround time.", "inputs":["Flow 3,500 m³/h; internal diameter 600 mm; density 900 kg/m³; dynamic viscosity 20 mPa·s.","Enter a site-approved velocity limit of 3.0 m/s for this training case."], "expected":["Mean velocity approximately 3.439 m/s; Reynolds number approximately 92,840.","The screen warns because velocity exceeds the entered 3.0 m/s site limit."], "lesson":"Use the actual design-basis limit. The simulator does not impose a universal velocity limit."},
    {"id":"D4-17", "day":"Day 4 — Transfer & marine", "title":"Transfer hydraulics before and after a flow change", "story":"The shift team wants to compare two flow rates using the same line.", "inputs":["Line ID 600 mm; density 900 kg/m³; viscosity 20 mPa·s.","Run once at 1,500 m³/h and again at 3,000 m³/h."], "expected":["The higher flow produces twice the mean velocity and approximately twice the Reynolds number for the same fluid and line.","The current calculator reports mean velocity and Reynolds number; it does not calculate valve-local shear or droplet breakage."], "lesson":"Measure DSD across the suspected equipment if droplet breakage is being investigated."},
    {"id":"D4-18", "day":"Day 4 — Transfer & marine", "title":"Low-conductivity liquid relaxation calculation", "story":"An operator evaluates the dielectric relaxation time of a low-conductivity hydrocarbon.", "inputs":["Conductivity 10 pS/m; relative permittivity 2.2."], "expected":["Calculated electrical relaxation time is approximately 1.95 s."], "lesson":"This is a material-property calculation only. It is not a safe waiting time for dipping, sampling or switching; follow the site-adopted static-electricity procedure."},
    {"id":"D4-19", "day":"Day 4 — Transfer & marine", "title":"Unknown Turkish crude viscosity in transfer planning", "story":"A 15° API Turkish crude is to be transferred, but its viscosity assay is incomplete.", "inputs":["Use Day 4 line hydraulics with flow 1,000 m³/h, line ID 600 mm, density 950 kg/m³ and measured dynamic viscosity 100 mPa·s.","Compare with a second run at 20 mPa·s."], "expected":["Mean velocity remains approximately 0.983 m/s for both runs because flow and diameter are unchanged.","Reynolds number changes with viscosity; approximately 5,600 at 100 mPa·s versus 28,000 at 20 mPa·s."], "lesson":"Hydraulics needs measured density and viscosity. API gravity alone is insufficient."},
    {"id":"D4-20", "day":"Day 4 — Transfer & marine", "title":"Ship/shore checklist with one outstanding item", "story":"A loading operation has been prepared but the emergency shutdown confirmation is still outstanding.", "inputs":["Complete seven of the eight Ship/Shore readiness checklist items; leave emergency shutdown arrangements unconfirmed."], "expected":["The interface reports 7 of 8 items complete and retains a warning."], "lesson":"A checklist is a readiness record. It does not prove the functional integrity of ESD, mooring or pollution-prevention systems."},
    {"id":"D5-21", "day":"Day 5 — Nine-tank farm", "title":"Receipt into a Kirkuk heel from Basrah Medium", "story":"TK-01 contains a Kirkuk heel and receives a Basrah Medium parcel.", "inputs":["Set TK-01 working capacity 90,000 m³; opening inventory 20,000 m³ Kirkuk, no water or rag.","Record a 15,000 m³ receipt at 1% incoming dispersed water, 40°C, 100% Basrah Medium.","Record compatibility approval and verified line-up."], "expected":["Final gross inventory: 35,000 m³; crude components: 20,000 m³ Kirkuk and 14,850 m³ Basrah Medium; dispersed water: 150 m³.","Receipt resets settling history and invalidates prior quality release."], "lesson":"The received recipe is not the final tank recipe; the heel must be included in the material balance."},
    {"id":"D5-22", "day":"Day 5 — Nine-tank farm", "title":"Mixed tank containing 15° API Turkish crude", "story":"TK-05 contains a mixture of Kirkuk, Basrah Medium and Turkish crude.", "inputs":["Opening inventory 40,000 m³: 20% Kirkuk, 30% Basrah Medium, 50% Turkish crude; temperature 40°C.","Enter Turkish API 15°, but leave viscosity and SARA blank; enter a planning DSD."], "expected":["Blend API is approximately 22.38°.","Settling prediction is unavailable until measured blend viscosity or complete active-crude viscosity assay data are entered; CII is unavailable without SARA."], "lesson":"Do not assign a generic settling time to every tank. Heavy-crude assay gaps must be resolved."},
    {"id":"D5-23", "day":"Day 5 — Nine-tank farm", "title":"Confirmed bottom-water draw-off", "story":"TK-06 has a confirmed free-water inventory and a separate rag layer.", "inputs":["Set TK-06 role to Water draw-off; free water 500 m³; rag 200 m³; approved draw rate 250 m³/h.","Confirm water measurement, destination capacity, drain line-up and required authorisation. Record an actual completed draw of 450 m³."], "expected":["Ideal duration for 450 m³ at 250 m³/h is 1.8 h; residual free water is 50 m³.","The 200 m³ rag layer is unchanged and excluded from draw-off."], "lesson":"Only measured free water is entered as the actual draw. Re-measure after drainage and repeat quality checks."},
    {"id":"D5-24", "day":"Day 5 — Nine-tank farm", "title":"Quality release and subsequent CDU withdrawal", "story":"A tank passes its entered laboratory release limits and is assigned to CDU charging.", "inputs":["Enter current bottom-water confirmation and compatibility approval.","Laboratory BS&W 0.35%, site limit 0.50%; salt 12 mg/L, site limit 20 mg/L.","Record quality release, then record a 5,000 m³ CDU withdrawal with verified line-up."], "expected":["The tank becomes CDU-ready after the entered checks pass.","After withdrawal, the existing code invalidates the prior quality release and requires reassessment of the residual inventory."], "lesson":"Predicted settling time never grants release; post-withdrawal residual inventory must be re-sampled as required."},
    {"id":"D5-25", "day":"Day 5 — Nine-tank farm", "title":"72-hour CDU inventory coverage", "story":"The shift team evaluates whether quality-released tanks can cover the next 72 hours of CDU demand.", "inputs":["Set planning horizon 72 h and CDU demand 900 m³/h.","Configure three quality-released tanks with 25,000 m³ oil-rich volume each; leave a fourth 20,000 m³ tank on quality hold."], "expected":["72-hour CDU requirement is 64,800 m³.","Quality-released inventory is 75,000 m³, giving a nominal buffer of 10,200 m³; the 20,000 m³ hold tank is excluded."], "lesson":"The farm board distinguishes total inventory from quality-released CDU-available inventory. The recommendation board is rule-based, not a mixed-integer optimiser."},
]


# -----------------------------------------------------------------------------
# SESSION INITIALISATION AND ASSAY EDITOR
# -----------------------------------------------------------------------------

if "assays_v1" not in st.session_state:
    st.session_state["assays_v1"] = copy.deepcopy(DEFAULT_ASSAYS)
if "scenario_selection_v1" not in st.session_state:
    st.session_state["scenario_selection_v1"] = list(SCENARIOS.keys())[0]

tanks = get_tanks()
assays = st.session_state["assays_v1"]


def render_assay_editor() -> None:
    st.subheader("Crude assay database")
    st.caption("Kirkuk and Basrah values are retained from the supplied code. Turkish crude API is set to 15°; unprovided properties remain blank until entered.")
    for crude_name in CRUDE_NAMES:
        assay = assays[crude_name]
        with st.expander(f"{crude_name} assay", expanded=(crude_name == "Turkish crude")):
            c1, c2, c3 = st.columns(3)
            with c1:
                api = st.number_input(f"{crude_name}: API gravity", min_value=5.0, max_value=60.0, value=float(assay["api"]), step=0.1, key=f"assay_{crude_name}_api")
                sulphur_default = float(assay["sulphur_wt_pct"] or 0.0)
                sulphur = st.number_input(f"{crude_name}: Sulphur wt% (0 = unknown)", min_value=0.0, max_value=10.0, value=sulphur_default, step=0.01, key=f"assay_{crude_name}_sulphur")
            with c2:
                viscosity = {}
                for temp in (20.0, 40.0, 50.0):
                    current = assay.get("viscosity_cst", {}).get(temp)
                    value = st.number_input(f"Viscosity at {temp:.0f}°C (cSt; 0 = unknown)", min_value=0.0, max_value=20000.0, value=float(current or 0.0), step=0.1, key=f"assay_{crude_name}_v{int(temp)}")
                    if value > 0:
                        viscosity[temp] = value
            with c3:
                old_sara = assay.get("sara_wt_pct") or {}
                sara_values = {}
                for key, label in (("saturates", "Saturates"), ("aromatics", "Aromatics"), ("resins", "Resins"), ("asphaltenes", "Asphaltenes")):
                    value = st.number_input(f"{label} wt% (0 = unknown)", min_value=0.0, max_value=100.0, value=float(old_sara.get(key) or 0.0), step=0.1, key=f"assay_{crude_name}_{key}")
                    sara_values[key] = value if value > 0 else None
            assay["api"] = api
            assay["sulphur_wt_pct"] = sulphur if sulphur > 0 else None
            assay["viscosity_cst"] = viscosity
            assay["sara_wt_pct"] = sara_values if all(v is not None for v in sara_values.values()) else None
    st.session_state["assays_v1"] = assays


# -----------------------------------------------------------------------------
# PAGE HEADER AND SIDEBAR SCENARIO SELECTOR
# -----------------------------------------------------------------------------

st.markdown("""
<div style="padding:18px 22px;border-radius:12px;background:#102438;border:1px solid #2d668d;">
  <h1 style="margin:0;color:#eef6ff;">🛢️ Advanced Terminal Digital Twin</h1>
  <h3 style="margin:5px 0 0;color:#c7d8e8;font-weight:500;">Five-day engineering simulator · Crude movement · Storage · Blending · Marine transfer · Nine-tank farm</h3>
  <p style="margin:8px 0 0;color:#adc0d0;">Designed by <b>Dr. Amjad Shah, BSc, MSc, MPhil, PhD, FHEA, SPE, MEI, CEng</b></p>
  <p style="margin:4px 0 0;color:#adc0d0;">Single-file Streamlit application · Version {}</p>
</div>
""".format(APP_VERSION), unsafe_allow_html=True)

with st.sidebar:
    st.header("Training scenario library")
    scenario_name = st.selectbox("Select a scenario", list(SCENARIOS.keys()), key="scenario_picker")
    scenario = SCENARIOS[scenario_name]
    st.markdown(f"**Context**\n\n{scenario['context']}")
    st.markdown(f"**Potential impact**\n\n{scenario['impact']}")
    st.caption(f"Reference stated in original scenario: {scenario['ref']}")
    st.warning("The original 20 incident-style narratives are retained as legacy training material. Their historical attributions and numerical impacts should be independently verified before being presented as documented incidents.")
    with st.expander("Guided five-day casebook — 25 practical exercises", expanded=False):
        case_labels = [f"{c['id']} · {c['title']}" for c in GUIDED_CASES]
        selected_case_label = st.selectbox("Select guided exercise", case_labels, key="guided_case_selector")
        selected_case = GUIDED_CASES[case_labels.index(selected_case_label)]
        st.caption(selected_case["day"])
        st.write(selected_case["story"])
        st.markdown("**Inputs to enter**")
        for item in selected_case["inputs"]:
            st.markdown(f"- {item}")
        st.markdown("**Expected model response**")
        for item in selected_case["expected"]:
            st.markdown(f"- {item}")
        st.markdown("**Engineering lesson**")
        st.info(selected_case["lesson"])
        st.caption("Training exercise: enter the values in the indicated day/module. Expected outputs describe this simulator's reduced-order calculations, not guaranteed plant performance.")
    st.divider()
    with st.expander("Crude assay database", expanded=False):
        render_assay_editor()
    st.caption("Tank records are held in the current Streamlit session. Export a JSON snapshot before closing or refreshing the application.")


# -----------------------------------------------------------------------------
# FIVE-DAY NAVIGATION
# -----------------------------------------------------------------------------

day1, day2, day3, day4, day5 = st.tabs([
    "DAY 1 · Crude & Emulsion Physics",
    "DAY 2 · Tanks & Facilities",
    "DAY 3 · Blending & Custody",
    "DAY 4 · Transfer & Marine",
    "DAY 5 · Nine-Tank Farm Digital Twin",
])


# =============================================================================
# DAY 1 — CRUDE OIL, EMULSIONS, DSD AND SETTLING
# =============================================================================
with day1:
    st.header("Crude properties, droplet distributions and gravity settling")
    st.write("The settling calculation uses a volume-based droplet-size distribution rather than assuming that every water droplet has one diameter.")
    st.info("The distribution-percentile model is a screening representation. Where available, upload a measured DSD histogram using a CSV with columns diameter_um and volume_fraction.")

    assay_choice = st.selectbox("Single crude for screening", CRUDE_NAMES, index=0, key="d1_crude")
    temp_c = st.slider("Crude temperature (°C)", 15.0, 80.0, 45.0, 1.0, key="d1_temp")
    wc_pct = st.slider("Dispersed water cut in oil-rich emulsion (%)", 0.1, 40.0, 5.0, 0.1, key="d1_wc")
    measured_mu = st.number_input("Measured blend viscosity at this temperature (cSt; 0 = use assay interpolation)", min_value=0.0, max_value=20000.0, value=0.0, step=0.5, key="d1_measured_mu")
    rho_o = density_from_api(float(assays[assay_choice]["api"]), temp_c)
    mu_cst = measured_mu if measured_mu > 0 else viscosity_at_temperature(assays[assay_choice], temp_c)
    mu_pa_s = (mu_cst * 1e-6 * rho_o) if mu_cst is not None else None
    if mu_cst is None:
        st.warning("Viscosity is not available at the selected temperature from the entered assay points. Enter a measured viscosity; the model will not extrapolate.")
    else:
        st.metric("Estimated oil density", f"{rho_o:.1f} kg/m³")
        st.metric("Dynamic viscosity", f"{mu_cst * 1e-6 * rho_o:.5f} Pa·s")

    st.subheader("Initial droplet-size distribution")
    dsd_mode = st.radio("DSD input method", ["Volume percentiles (D10/D50/D90)", "Measured CSV volume distribution"], key="d1_dsd_mode")
    dsd_upload = None
    d_m = None
    volume_weights = None
    t_target = None
    if dsd_mode.startswith("Volume"):
        dcol1, dcol2, dcol3 = st.columns(3)
        with dcol1:
            d10 = st.number_input("Volume D10 (µm)", 0.1, 2000.0, 5.0, 0.5, key="d1_d10")
        with dcol2:
            d50 = st.number_input("Volume D50 (µm)", 0.1, 2000.0, 30.0, 1.0, key="d1_d50")
        with dcol3:
            d90 = st.number_input("Volume D90 (µm)", 0.1, 5000.0, 100.0, 1.0, key="d1_d90")
        try:
            d_m, volume_weights = lognormal_volume_dsd(d10, d50, d90)
        except ValueError as exc:
            st.error(str(exc))
    else:
        dsd_upload = st.file_uploader("Upload measured DSD CSV", type=["csv"], key="d1_dsd_upload")
        if dsd_upload is not None:
            try:
                d_m, volume_weights, dsd_label = parse_dsd_csv(dsd_upload)
                st.success(dsd_label)
            except ValueError as exc:
                st.error(str(exc))

    height_m = st.number_input("Effective vertical settling distance (m)", min_value=0.1, max_value=50.0, value=15.0, step=0.5, key="d1_height")
    hindered_n = st.number_input("Hindered-settling exponent (calibrate to settling-column tests)", min_value=0.5, max_value=8.0, value=3.5, step=0.1, key="d1_hindered_n")
    target_capture = st.slider("Target water-volume capture (%)", 50.0, 99.0, 90.0, 1.0, key="d1_target_capture") / 100.0

    if d_m is not None and volume_weights is not None and mu_cst is not None:
        mu_pa_s = mu_cst * 1e-6 * rho_o
        t_target, velocities, re_values = time_to_capture(
            target_capture, d_m, volume_weights, rho_o, RHO_WATER_REFERENCE,
            mu_pa_s, wc_pct, height_m, hindered_n
        )
        metrics = distribution_metrics(d_m, volume_weights)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Volume D50", f"{metrics['D50 (volume) µm']:.1f} µm")
        m2.metric("D32", f"{metrics['D32 µm']:.1f} µm")
        m3.metric("D43", f"{metrics['D43 µm']:.1f} µm")
        m4.metric(f"Time to {target_capture*100:.0f}% capture", f"{t_target:.1f} h" if t_target is not None else ">365 days / not reached")

        fig_dsd = go.Figure()
        fig_dsd.add_trace(go.Scatter(x=d_m * 1e6, y=volume_weights, mode="lines", name="Water-volume fraction", line=dict(width=3)))
        fig_dsd.update_xaxes(type="log", title="Droplet diameter (µm)")
        fig_dsd.update_yaxes(title="Relative water-volume fraction")
        fig_dsd.update_layout(height=330, margin=dict(l=15, r=15, t=30, b=20))
        st.plotly_chart(fig_dsd, use_container_width=True)

        settling_times = np.geomspace(0.05, max(24.0, (t_target or 24.0) * 1.5), 70)
        captures = [settling_capture_fraction(t, d_m, volume_weights, rho_o, RHO_WATER_REFERENCE, mu_pa_s, wc_pct, height_m, hindered_n)[0] * 100 for t in settling_times]
        fig_curve = go.Figure(go.Scatter(x=settling_times, y=captures, mode="lines", name="Predicted water-volume capture"))
        fig_curve.add_hline(y=target_capture * 100, line_dash="dash", annotation_text="Target")
        fig_curve.update_xaxes(type="log", title="Settling time (h)")
        fig_curve.update_yaxes(title="Water-volume capture (%)", range=[0, 100])
        fig_curve.update_layout(height=330, margin=dict(l=15, r=15, t=30, b=20))
        st.plotly_chart(fig_curve, use_container_width=True)

        st.subheader("Interactive 3D tank: coloured oil, rag and free-water layers")
        sim_col1, sim_col2, sim_col3, sim_col4 = st.columns(4)
        with sim_col1:
            sim_hours = st.slider("Illustrative time-lapse (hours)", min_value=0.0, max_value=72.0, value=0.0, step=1.0, key="d1_3d_time")
        with sim_col2:
            visual_fill_pct = st.slider("Illustrative liquid fill (%)", 30.0, 98.0, 85.0, 1.0, key="d1_viz_fill")
        with sim_col3:
            visual_fw_pct = st.slider("Bottom free-water layer (% of liquid height)", 0.0, 30.0, 5.0, 1.0, key="d1_viz_fw")
        with sim_col4:
            visual_rag_pct = st.slider("Rag/emulsion layer (% of liquid height)", 0.0, 30.0, 8.0, 1.0, key="d1_viz_rag")
        if visual_fw_pct + visual_rag_pct >= visual_fill_pct:
            st.error("Free-water and rag-layer percentages must leave a positive oil-rich layer.")
        else:
            visual_diameter_m = 90.0  # schematic diameter only; replace with tank geometry for site visualisation
            visual_fill_h = height_m * visual_fill_pct / 100.0
            visual_fw_h = visual_fill_h * visual_fw_pct / 100.0
            visual_rag_h = visual_fill_h * visual_rag_pct / 100.0
            visual_area = math.pi * (visual_diameter_m / 2.0) ** 2
            visual_fw_m3 = visual_fw_h * visual_area
            visual_rag_m3 = visual_rag_h * visual_area
            visual_oil_m3 = max(visual_fill_h - visual_fw_h - visual_rag_h, 0.0) * visual_area
            particle_v, _ = terminal_velocity_spherical_drag(d_m, rho_o, RHO_WATER_REFERENCE, mu_pa_s)
            phi_visual = min(max(wc_pct / 100.0, 0.0), 0.95)
            particle_v = particle_v * max(1.0 - phi_visual, 0.01) ** hindered_n
            fig3, layer_heights = coloured_tank_phase_figure(
                height_m, visual_diameter_m, visual_fw_m3, visual_rag_m3,
                visual_oil_m3, d_m, volume_weights, particle_v, sim_hours,
                title="Illustrative tank phase profile — not an instrument reading"
            )
            st.plotly_chart(fig3, use_container_width=True)
            st.caption("Blue = settled free water; amber/brown = rag or water-rich emulsion; gold = oil-rich crude containing suspended water droplets. The layer percentages and 90 m diameter are illustrative inputs for this teaching view, not measured tank data.")

        if float(np.max(re_values)) > 0.1:
            st.warning("Some classes exceed the strict Stokes regime. The calculation uses an equivalent-sphere drag approximation; validate deformable-droplet behaviour experimentally.")
        else:
            st.caption("All represented classes are in or near the low-Reynolds-number region for the current screening model.")
    else:
        st.warning("Complete valid DSD and viscosity inputs to calculate settling.")

    st.divider()
    st.subheader("Combined treatment scenario controls")
    tcol1, tcol2 = st.columns(2)
    with tcol1:
        chemical_enabled = st.checkbox("Chemical demulsifier applied", value=False, key="d1_chemical_on")
        chemical_ppm = st.number_input("Demulsifier dosage (ppm active/product basis to be specified)", min_value=0.0, max_value=500.0, value=0.0, step=5.0, key="d1_chemical_ppm")
        thermal_enabled = st.checkbox("Thermal conditioning applied", value=False, key="d1_thermal_on")
        treatment_temp = st.number_input("Treatment temperature (°C)", min_value=10.0, max_value=120.0, value=float(temp_c), step=1.0, key="d1_treatment_temp")
    with tcol2:
        electric_enabled = st.checkbox("Electrostatic coalescence applied", value=False, key="d1_electric_on")
        electric_field = st.number_input("Electric field intensity (kV/cm; test-cell value)", min_value=0.0, max_value=20.0, value=0.0, step=0.1, key="d1_field")
        electric_frequency = st.number_input("AC frequency (Hz)", min_value=0.0, max_value=10000.0, value=100.0, step=10.0, key="d1_frequency")
        low_shear = st.checkbox("Low-shear transfer arrangement confirmed", value=False, key="d1_low_shear")
    treatment_plan = []
    if chemical_enabled:
        treatment_plan.append(f"chemical demulsifier {chemical_ppm:.1f} ppm")
    if thermal_enabled:
        treatment_plan.append(f"thermal conditioning to {treatment_temp:.1f}°C")
    if electric_enabled:
        treatment_plan.append(f"electrostatic exposure {electric_field:.2f} kV/cm at {electric_frequency:.0f} Hz")
    if low_shear:
        treatment_plan.append("low-shear transfer marked confirmed")
    st.write("**Selected treatment scenario:** " + ("; ".join(treatment_plan) if treatment_plan else "untreated / baseline"))
    st.caption("The controls document a treatment scenario. They do not automatically enlarge droplets. Enter a measured post-treatment DSD below or use calibrated treatment correlations after laboratory validation.")
    post_measured = st.checkbox("I have measured the post-treatment DSD", value=False, key="d1_post_measured")
    if post_measured:
        pc1, pc2, pc3 = st.columns(3)
        with pc1:
            post_d10 = st.number_input("Post-treatment volume D10 (µm)", 0.1, 2000.0, 10.0, 0.5, key="d1_post_d10")
        with pc2:
            post_d50 = st.number_input("Post-treatment volume D50 (µm)", 0.1, 2000.0, 50.0, 1.0, key="d1_post_d50")
        with pc3:
            post_d90 = st.number_input("Post-treatment volume D90 (µm)", 0.1, 5000.0, 150.0, 1.0, key="d1_post_d90")
        if mu_cst is not None and 0 < post_d10 <= post_d50 <= post_d90:
            post_d, post_w = lognormal_volume_dsd(post_d10, post_d50, post_d90)
            post_t, _, _ = time_to_capture(target_capture, post_d, post_w, rho_o, RHO_WATER_REFERENCE, mu_pa_s, wc_pct, height_m, hindered_n)
            before_text = f"{t_target:.1f} h" if t_target is not None else "not reached"
            after_text = f"{post_t:.1f} h" if post_t is not None else "not reached"
            st.success(f"Measured-DSD comparison: before treatment {before_text}; after treatment {after_text} to target capture.")
            st.write("Post-treatment DSD metrics", distribution_metrics(post_d, post_w))
        else:
            st.error("Post-treatment DSD percentiles or viscosity are invalid/incomplete.")

    st.subheader("Required DSD target for a selected settling time")
    target_time_h = st.number_input("Desired time to target water-volume capture (hours)", min_value=0.5, max_value=8760.0, value=24.0, step=1.0, key="d1_target_time")
    if d_m is not None and volume_weights is not None and mu_cst is not None:
        if t_target is not None and t_target <= target_time_h:
            st.success("Current DSD already meets the requested settling-time target under the reduced-order assumptions.")
        else:
            lo_scale, hi_scale = 1.0, 2.0
            def _target_time_for_scale(scale_value):
                trial_d = d_m * scale_value
                trial_t, _, _ = time_to_capture(target_capture, trial_d, volume_weights, rho_o, RHO_WATER_REFERENCE, mu_pa_s, wc_pct, height_m, hindered_n)
                return trial_t
            while hi_scale < 128.0:
                trial = _target_time_for_scale(hi_scale)
                if trial is not None and trial <= target_time_h:
                    break
                hi_scale *= 2.0
            trial = _target_time_for_scale(hi_scale)
            if trial is None or trial > target_time_h:
                st.warning("Target time cannot be achieved within the tested diameter-scaling range. Review temperature, viscosity, separation height, water concentration and model assumptions.")
            else:
                for _ in range(55):
                    mid_scale = 0.5 * (lo_scale + hi_scale)
                    mt = _target_time_for_scale(mid_scale)
                    if mt is not None and mt <= target_time_h:
                        hi_scale = mid_scale
                    else:
                        lo_scale = mid_scale
                st.metric("Indicative DSD diameter scale required", f"{hi_scale:.2f} ×")
                st.write(f"Indicative target volume D50: {distribution_metrics(d_m, volume_weights)['D50 (volume) µm'] * hi_scale:.1f} µm")
                st.caption("This is a required DSD target, not a prediction of demulsifier dosage, electric-field strength or achievable treatment. Establish the treatment-to-DSD relationship experimentally.")

    st.divider()
    st.subheader("Engineering interpretation")
    st.markdown("""
- Larger droplets generally settle faster under otherwise comparable conditions, but a DSD must be considered rather than a single mean.
- High water concentration can cause hindered settling; the exponent must be fitted to the actual emulsion.
- Heating affects viscosity and may affect coalescence kinetics. Do not attribute all improvement to droplet growth.
- Chemical and electrostatic settings require crude-specific test data.
- Pump, valve and recirculation shear can break droplets after treatment.
- This settling model assumes an initially uniform vertical distribution and does not model in-tank coalescence or a rag-layer population balance.
""")


# =============================================================================
# DAY 2 — TANKS, GAUGING, EXTERNAL FLOATING ROOFS AND OVERFILL
# =============================================================================
with day2:
    st.header("Tank facilities, gauging, external floating roofs and water inventory")
    st.warning("The simulator is not an independent overfill-protection system. Actual tank limits, ATG alarms, independent high-high protection and emergency actions must come from approved site engineering documents.")
    selected_tank_day2 = st.selectbox("Tank for facility configuration / measurement", TANK_IDS, key="d2_tank")
    tank = tanks[selected_tank_day2]

    c1, c2, c3 = st.columns(3)
    with c1:
        nominal = st.number_input("Nominal tank capacity (m³)", min_value=1000.0, max_value=200000.0, value=float(tank["nominal_capacity_m3"]), step=1000.0, key=f"d2_nominal_{selected_tank_day2}")
        working = st.number_input("Approved working capacity (m³; 0 = not entered)", min_value=0.0, max_value=float(nominal), value=float(tank["working_capacity_m3"] or 0.0), step=500.0, key=f"d2_working_{selected_tank_day2}")
    with c2:
        tank_height = st.number_input("Tank shell / effective height (m)", min_value=1.0, max_value=40.0, value=float(tank["tank_height_m"] or 15.0), step=0.5, key=f"d2_height_{selected_tank_day2}")
        tank_diameter = st.number_input("Tank diameter (m)", min_value=1.0, max_value=150.0, value=float(tank["tank_diameter_m"] or 90.0), step=1.0, key=f"d2_diameter_{selected_tank_day2}")
    with c3:
        high_level = st.number_input("Approved high-level setpoint volume (m³; 0 = not entered)", min_value=0.0, max_value=float(nominal), value=float(tank["high_level_m3"] or 0.0), step=500.0, key=f"d2_hl_{selected_tank_day2}")
        high_high = st.number_input("Approved high-high setpoint volume (m³; 0 = not entered)", min_value=0.0, max_value=float(nominal), value=float(tank["high_high_level_m3"] or 0.0), step=500.0, key=f"d2_hh_{selected_tank_day2}")
    extra1, extra2 = st.columns(2)
    with extra1:
        approved_drain_rate = st.number_input("Approved water draw-off planning rate (m³/h; 0 = not entered)", min_value=0.0, max_value=10000.0, value=float(tank["approved_drain_rate_m3_h"] or 0.0), step=1.0, key=f"d2_drain_rate_{selected_tank_day2}")
    with extra2:
        measured_blend_visc = st.number_input("Measured current tank-blend viscosity (cSt; 0 = use assay estimate)", min_value=0.0, max_value=20000.0, value=float(tank["measured_blend_viscosity_cst"] or 0.0), step=0.5, key=f"d2_blend_visc_{selected_tank_day2}")
    if st.button("Save tank engineering data", key=f"d2_save_engineering_{selected_tank_day2}"):
        if (working <= 0 or high_level < 0 or high_high < 0
                or (high_level > 0 and high_level > working)
                or (high_high > 0 and high_high > working)
                or (high_level > 0 and high_high > 0 and high_high < high_level)):
            st.error("Enter an approved working capacity. High-level and high-high setpoints must be within that limit, and high-high must not be below high-level.")
        else:
            tank.update({"nominal_capacity_m3": nominal, "working_capacity_m3": working if working > 0 else None, "tank_height_m": tank_height, "tank_diameter_m": tank_diameter, "high_level_m3": high_level if high_level > 0 else None, "high_high_level_m3": high_high if high_high > 0 else None, "approved_drain_rate_m3_h": approved_drain_rate if approved_drain_rate > 0 else None, "measured_blend_viscosity_cst": measured_blend_visc if measured_blend_visc > 0 else None})
            add_history(tank, "Tank engineering data updated", "Capacity and level setpoints updated from user-entered site values.")
            st.success("Tank engineering data saved in this session.")

    st.markdown("### Tank calibration / strapping table")
    st.write("Upload the approved tank-specific CSV. Required columns: `level_mm,volume_m3`. The level must use the same datum and calibration basis as the site's tank table.")
    strap_file = st.file_uploader("Upload tank strapping CSV", type=["csv"], key=f"d2_strap_upload_{selected_tank_day2}")
    if st.button("Import strapping table", key=f"d2_import_strap_{selected_tank_day2}"):
        try:
            curve = parse_strapping_csv(strap_file)
            tank["strapping_curve"] = curve
            add_history(tank, "Strapping table imported", f"{len(curve)} level-volume points imported.")
            st.success(f"Imported {len(curve)} calibration points.")
        except ValueError as exc:
            st.error(str(exc))
    if tank.get("strapping_curve"):
        st.success(f"Tank-specific calibration table loaded ({len(tank['strapping_curve'])} points).")
    else:
        st.info("No strapping table loaded. Use a verified manual free-water volume entry; do not infer custody volume from tank diameter alone.")

    st.markdown("### Free-water interface and rag-layer assessment")
    w1, w2, w3 = st.columns(3)
    with w1:
        water_method = st.selectbox("Measurement method", ["Not confirmed", "Manual water-finding / closed gauging", "Validated fixed interface instrument", "Other approved site method"], key=f"d2_water_method_{selected_tank_day2}")
        water_level_mm = st.number_input("Measured water interface level from calibrated datum (mm)", min_value=0.0, max_value=50000.0, value=float(tank["water_level_mm"] or 0.0), step=1.0, key=f"d2_water_level_{selected_tank_day2}")
    with w2:
        direct_free_water = st.number_input("Confirmed free-water volume (m³; used if no table or entered as reconciliation)", min_value=0.0, max_value=float(nominal), value=float(tank["free_water_m3"]), step=1.0, key=f"d2_free_water_{selected_tank_day2}")
        rag_volume = st.number_input("Measured / assessed rag-layer volume (m³)", min_value=0.0, max_value=float(nominal), value=float(tank["rag_layer_m3"]), step=1.0, key=f"d2_rag_{selected_tank_day2}")
    with w3:
        measured_wc = st.number_input("Measured dispersed water cut in oil-rich phase (%)", min_value=0.0, max_value=50.0, value=float(tank_water_cut_pct(tank)), step=0.1, key=f"d2_wc_{selected_tank_day2}")
        tank_temp = st.number_input("Current tank temperature (°C)", min_value=0.0, max_value=120.0, value=float(tank["temperature_c"]), step=1.0, key=f"d2_tank_temp_{selected_tank_day2}")
    d1, d2, d3, d4 = st.columns(4)
    with d1:
        tank_d10 = st.number_input("Tank volume D10 (µm)", min_value=0.1, max_value=2000.0, value=float(tank["dsd"]["d10_um"]), step=0.5, key=f"d2_d10_{selected_tank_day2}")
    with d2:
        tank_d50 = st.number_input("Tank volume D50 (µm)", min_value=0.1, max_value=2000.0, value=float(tank["dsd"]["d50_um"]), step=1.0, key=f"d2_d50_{selected_tank_day2}")
    with d3:
        tank_d90 = st.number_input("Tank volume D90 (µm)", min_value=0.1, max_value=5000.0, value=float(tank["dsd"]["d90_um"]), step=1.0, key=f"d2_d90_{selected_tank_day2}")
    with d4:
        dsd_source = st.selectbox("DSD data basis", ["Planning estimate", "Recent measured sample"], index=1 if tank["dsd"].get("source", "").startswith("Measured") else 0, key=f"d2_dsd_source_{selected_tank_day2}")
    water_confirm = st.checkbox("Free-water measurement completed and confirmed", value=bool(tank["free_water_confirmed"]), key=f"d2_water_confirm_{selected_tank_day2}")
    if st.button("Save water and interface assessment", key=f"d2_save_water_{selected_tank_day2}"):
        calibrated_volume = interpolate_strapping(tank.get("strapping_curve", []), water_level_mm) if tank.get("strapping_curve") and water_level_mm > 0 else None
        use_volume = calibrated_volume if calibrated_volume is not None else direct_free_water
        if water_method == "Not confirmed" and water_confirm:
            st.error("Select an actual measurement method before confirming free water.")
        elif use_volume + rag_volume > tank_gross_volume(tank) + 1e-6 and tank_gross_volume(tank) > 0:
            st.error("Entered free-water plus rag volume exceeds current tank inventory. Reconcile the measurements.")
        else:
            crude_vol = tank_crude_volume(tank)
            if measured_wc >= 100 or not (0 < tank_d10 <= tank_d50 <= tank_d90):
                st.error("Dispersed water cut or DSD percentile inputs are invalid.")
            else:
                tank["temperature_c"] = tank_temp
                tank["dsd"] = {"d10_um": tank_d10, "d50_um": tank_d50, "d90_um": tank_d90, "source": "Measured" if dsd_source == "Recent measured sample" else "Planning estimate", "basis": "Volume-based"}
                tank["free_water_m3"] = use_volume
                tank["rag_layer_m3"] = rag_volume
                tank["water_level_mm"] = water_level_mm if water_level_mm > 0 else None
                tank["water_measurement_method"] = water_method
                tank["free_water_confirmed"] = bool(water_confirm and water_method != "Not confirmed")
                tank["rag_layer_confirmed"] = rag_volume >= 0
                # Reconcile dispersed water to measured water cut while preserving crude hydrocarbon volume.
                tank["dispersed_water_m3"] = crude_vol * measured_wc / max(100.0 - measured_wc, 1e-9)
                invalidate_quality(tank, "water/interface assessment updated")
                add_history(tank, "Water/interface assessment updated", f"Free water {use_volume:.1f} m³; rag {rag_volume:.1f} m³; method {water_method}.")
                st.success(f"Saved. Free-water volume basis: {'tank strapping table' if calibrated_volume is not None else 'direct volume entry'}.")

    st.markdown("### External floating-roof inspection record")
    roof_items = ["Roof drain / hose / valve condition verified", "Roof seals and rim space inspected", "Roof legs and travel clearances checked", "Roof position and level checked", "No abnormal roof ponding or damage observed", "Tank shell, nozzles and attachments checked under site procedure"]
    roof_values = []
    roof_cols = st.columns(2)
    for idx, item in enumerate(roof_items):
        with roof_cols[idx % 2]:
            roof_values.append(st.checkbox(item, value=bool(tank.get("roof_checks", {}).get(item, False)), key=f"d2_roof_{selected_tank_day2}_{idx}"))
    if st.button("Save roof inspection record", key=f"d2_save_roof_{selected_tank_day2}"):
        tank["roof_checks"] = {item: roof_values[i] for i, item in enumerate(roof_items)}
        add_history(tank, "Roof inspection record", f"{sum(roof_values)}/{len(roof_items)} checks marked complete.")
        st.success("Inspection record saved. This does not replace the site's formal inspection record or statutory inspection regime.")

    gross_now = tank_gross_volume(tank)
    st.markdown("### Capacity and independent-protection review")
    st.metric("Current calculated gross inventory", f"{gross_now:,.1f} m³")
    if tank.get("working_capacity_m3"):
        remaining = tank["working_capacity_m3"] - gross_now
        st.metric("Remaining to configured working capacity", f"{remaining:,.1f} m³")
        if remaining < 0:
            st.error("Inventory exceeds configured working capacity.")
        elif tank.get("high_high_level_m3") and gross_now >= tank["high_high_level_m3"]:
            st.error("Entered high-high setpoint reached or exceeded. Follow site emergency procedure; do not rely on this display as an alarm system.")
        elif tank.get("high_level_m3") and gross_now >= tank["high_level_m3"]:
            st.warning("Entered high-level setpoint reached or exceeded. Follow site operating procedure.")
    else:
        st.warning("Approved working capacity is not configured for this tank.")
    overfill_checks = st.columns(3)
    independent_atg = overfill_checks[0].checkbox("Independent level/overfill protection status checked", key=f"d2_ind_atg_{selected_tank_day2}")
    alarm_test = overfill_checks[1].checkbox("Alarm / trip proof-test status checked", key=f"d2_alarm_{selected_tank_day2}")
    receipt_watch = overfill_checks[2].checkbox("Receipt supervision and communications confirmed", key=f"d2_watch_{selected_tank_day2}")
    if independent_atg and alarm_test and receipt_watch:
        st.success("The three user checks are marked complete. This is a checklist record, not a SIL verification or overfill-system proof test.")


# =============================================================================
# DAY 3 — MULTI-CRUDE BLENDING, COMPATIBILITY AND CUSTODY
# =============================================================================
with day3:
    st.header("Three-crude blending, compatibility screening and custody transfer")
    st.caption("Crude assay values are editable in the sidebar assay database. Missing Turkish assay values are intentionally not inferred from API gravity.")
    st.divider()
    st.subheader("Three-component blend calculator")
    bc1, bc2, bc3 = st.columns(3)
    with bc1:
        blend_k = st.number_input("Kirkuk volume fraction (%)", 0.0, 100.0, 40.0, 1.0, key="d3_blend_k")
    with bc2:
        blend_b = st.number_input("Basrah Medium volume fraction (%)", 0.0, 100.0, 40.0, 1.0, key="d3_blend_b")
    with bc3:
        blend_t = st.number_input("Turkish crude volume fraction (%)", 0.0, 100.0, 20.0, 1.0, key="d3_blend_t")
    blend_temp = st.number_input("Blend evaluation temperature (°C)", 10.0, 120.0, 45.0, 1.0, key="d3_blend_temp")
    mix_total = blend_k + blend_b + blend_t
    if not math.isclose(mix_total, 100.0, abs_tol=0.05):
        st.error(f"Blend percentages total {mix_total:.1f}%. They must equal 100%.")
    else:
        props = blend_properties([blend_k/100.0, blend_b/100.0, blend_t/100.0], assays, blend_temp)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Blend API", f"{props['api']:.2f}°")
        c2.metric("Density at entered temperature", f"{props['rho_temp_kg_m3']:.1f} kg/m³")
        c3.metric("Blend viscosity", f"{props['viscosity_cst']:.2f} cSt" if props["viscosity_cst"] is not None else "Assay required")
        c4.metric("Blend sulphur", f"{props['sulphur_wt_pct']:.2f} wt%" if props["sulphur_wt_pct"] is not None else "Assay required")
        if props["sara"] and props["cii"] is not None:
            st.metric("CII screening index", f"{props['cii']:.3f}")
            st.warning("CII is a screening metric only. It is not proof of blend compatibility; perform bottle compatibility / precipitation testing at the intended ratio and temperature.")
        else:
            st.warning("SARA data are incomplete for one or more active crudes. CII is not calculated.")
        if props["viscosity_cst"] is None:
            st.info("Enter measured blend viscosity or complete assay viscosity points for every active crude. No missing Turkish viscosity is invented.")

    st.divider()
    st.subheader("Custody-transfer volume calculation")
    st.caption("Enter the VCF obtained from the applicable approved API MPMS / ASTM D1250 procedure or verified custody system. This screen does not recreate the full standard tables.")
    cc1, cc2 = st.columns(2)
    with cc1:
        tov = st.number_input("Total observed volume (m³)", min_value=0.0, value=12400.0, step=10.0, key="d3_tov")
        fw = st.number_input("Free water at observed conditions (m³)", min_value=0.0, value=0.0, step=1.0, key="d3_fw")
        vcf = st.number_input("Approved volume correction factor (VCF)", min_value=0.5, max_value=1.5, value=1.0, format="%.6f", key="d3_vcf")
    with cc2:
        bsw = st.number_input("Remaining sediment and water in crude after free-water deduction (%)", min_value=0.0, max_value=100.0, value=0.5, step=0.01, key="d3_bsw")
        ship_nsv = st.number_input("Ship / counterparty NSV (m³)", min_value=0.0, value=12400.0, step=10.0, key="d3_ship_nsv")
    try:
        cv = custody_volumes(tov, fw, vcf, bsw)
        diff = cv["NSV_m3"] - ship_nsv
        diff_pct = 100.0 * diff / ship_nsv if ship_nsv > 0 else None
        k1, k2, k3 = st.columns(3)
        k1.metric("GOV", f"{cv['GOV_m3']:,.2f} m³")
        k2.metric("GSV", f"{cv['GSV_m3']:,.2f} m³")
        k3.metric("NSV", f"{cv['NSV_m3']:,.2f} m³")
        if diff_pct is not None:
            st.metric("Shore - ship NSV difference", f"{diff:,.2f} m³ ({diff_pct:.3f}%)")
    except ValueError as exc:
        st.error(str(exc))


# =============================================================================
# DAY 4 — TRANSFER HYDRAULICS, STATIC AND MARINE OPERATIONS
# =============================================================================
with day4:
    st.header("Transfer hydraulics, shear screening and marine operations")
    st.subheader("Pipeline flow and velocity")
    h1, h2, h3 = st.columns(3)
    with h1:
        flow = st.number_input("Transfer flow rate (m³/h)", min_value=0.0, max_value=50000.0, value=1000.0, step=50.0, key="d4_flow")
        line_id = st.number_input("Pipeline internal diameter (mm)", min_value=10.0, max_value=3000.0, value=600.0, step=10.0, key="d4_id")
    with h2:
        rho_line = st.number_input("Fluid density (kg/m³)", min_value=500.0, max_value=1500.0, value=900.0, step=5.0, key="d4_rho")
        mu_line = st.number_input("Dynamic viscosity (mPa·s)", min_value=0.1, max_value=10000.0, value=20.0, step=0.5, key="d4_mu")
    with h3:
        site_velocity_limit = st.number_input("Site-approved velocity limit (m/s; enter from design basis)", min_value=0.0, max_value=20.0, value=0.0, step=0.1, key="d4_velocity_limit")
        site_max_flow = st.number_input("Site-approved maximum flow (m³/h; 0 = not entered)", min_value=0.0, max_value=100000.0, value=0.0, step=50.0, key="d4_max_flow")
    try:
        hyd = line_hydraulics(flow, line_id, rho_line, mu_line * 1e-3)
        q1, q2, q3 = st.columns(3)
        q1.metric("Mean line velocity", f"{hyd['velocity_m_s']:.3f} m/s")
        q2.metric("Reynolds number", f"{hyd['reynolds']:,.0f}")
        q3.metric("Pipe flow area", f"{hyd['area_m2']:.3f} m²")
        if site_velocity_limit > 0 and hyd["velocity_m_s"] > site_velocity_limit:
            st.error("Calculated velocity exceeds the user-entered site design limit. Review the approved hydraulic operating envelope.")
        elif site_velocity_limit > 0:
            st.success("Calculated velocity is below the entered site limit. This does not independently verify pump, line, hose or static safety.")
        else:
            st.info("No site-approved velocity limit entered. The simulator will not apply a generic universal velocity threshold.")
        if site_max_flow > 0 and flow > site_max_flow:
            st.error("Entered flow exceeds the user-entered site maximum flow.")
    except ValueError as exc:
        st.error(str(exc))

    st.divider()
    st.subheader("Electrostatic relaxation screening")
    e1, e2, e3 = st.columns(3)
    with e1:
        conductivity = st.number_input("Liquid conductivity (pS/m)", min_value=0.0, max_value=1000000.0, value=50.0, step=1.0, key="d4_conductivity")
    with e2:
        eps_r = st.number_input("Relative permittivity (entered / validated)", min_value=1.0, max_value=20.0, value=2.2, step=0.1, key="d4_eps")
    with e3:
        tau = electric_relaxation_time_s(conductivity, eps_r)
        st.metric("Electrical relaxation time", f"{tau:.3g} s" if tau is not None else "Not available")
    st.warning("Electrical relaxation time is a material-property calculation, not a stand-alone safe waiting time for sampling, dipping or switching operations. Follow the current site-adopted static-electricity standard and approved procedure.")

    st.divider()
    st.subheader("Ship / shore and transfer readiness checklist")
    marine_checks = [
        "Approved ship/shore safety checklist completed",
        "Communications channel and emergency signals tested",
        "Mooring and hose / loading-arm condition verified",
        "Ship and shore tank capacities and rates agreed",
        "Emergency shutdown arrangements confirmed",
        "Pollution-prevention and spill-response arrangements ready",
        "Cargo compatibility and previous-cargo line displacement checked",
        "Vapour management / venting requirements confirmed",
    ]
    checks = [st.checkbox(item, key=f"d4_marine_{i}") for i, item in enumerate(marine_checks)]
    if all(checks):
        st.success("All checklist boxes are marked complete. Authorised personnel must still verify the vessel/terminal procedure and actual conditions.")
    else:
        st.warning(f"{sum(checks)} of {len(checks)} checklist items marked complete.")


# =============================================================================
# DAY 5 — NINE-TANK FARM DIGITAL TWIN
# =============================================================================
with day5:
    st.header("Nine-tank farm operating board")
    st.write("The farm model tracks hydrocarbon components, dispersed water, free water and rag separately. Each receipt, drain and CDU withdrawal is recorded as a transaction in the current session.")
    st.info("For safe use: configure each tank's approved working capacity, measurement method, DSD basis and quality limits before relying on its planning outputs.")

    # Snapshot export / import. This is explicit user-managed persistence.
    with st.expander("Tank-farm data backup and restore", expanded=False):
        snapshot = {"app_version": APP_VERSION, "exported_utc": utc_now_iso(), "assays": assays, "tanks": tanks}
        snapshot_json = json.dumps(snapshot, indent=2, ensure_ascii=False)
        st.download_button("Download nine-tank JSON snapshot", data=snapshot_json, file_name="tank_farm_snapshot.json", mime="application/json", key="d5_export_json")
        import_file = st.file_uploader("Import a previous tank-farm JSON snapshot", type=["json"], key="d5_import_json")
        if st.button("Restore imported snapshot", key="d5_restore_json"):
            try:
                payload = json.loads(import_file.getvalue().decode("utf-8")) if import_file else None
                if not payload or not isinstance(payload.get("tanks"), dict):
                    raise ValueError("Snapshot does not contain a tanks dictionary.")
                restored = {tid: payload["tanks"].get(tid, new_tank_record(tid)) for tid in TANK_IDS}
                # Validate core inventory fields before accepting the imported state.
                for tid, rec in restored.items():
                    if not isinstance(rec.get("crude_m3"), dict):
                        raise ValueError(f"Invalid crude inventory for {tid}.")
                    for crude in CRUDE_NAMES:
                        rec["crude_m3"].setdefault(crude, 0.0)
                    if min(tank_gross_volume(rec), 0.0) < 0:
                        raise ValueError(f"Invalid inventory for {tid}.")
                st.session_state["tank_farm_v1"] = restored
                if isinstance(payload.get("assays"), dict):
                    st.session_state["assays_v1"] = payload["assays"]
                st.success("Tank-farm snapshot restored into this session. Review all tank data before use.")
                rerun_fn = getattr(st, "rerun", None) or getattr(st, "experimental_rerun", None)
                if rerun_fn is not None:
                    rerun_fn()
            except Exception as exc:
                st.error(f"Snapshot import failed: {exc}")

    allocation_mode = st.radio(
        "Tank allocation philosophy",
        ["Three segregated crude campaigns", "Flexible shared tank allocation"],
        key="d5_allocation_mode"
    )
    if allocation_mode == "Three segregated crude campaigns":
        st.info("Planning convention: TK-01/02/03 Kirkuk campaign; TK-04/05/06 Basrah Medium campaign; TK-07/08/09 Turkish campaign. This is not a permanent assignment; verify heel composition, compatibility, working capacity and line-up before each use.")
    else:
        st.info("Flexible allocation selected. Check each tank heel, crude compatibility, working capacity, line-up and current status before assigning a new crude.")

    # Global operating settings
    p1, p2, p3, p4 = st.columns(4)
    with p1:
        planning_horizon = st.selectbox("Planning horizon", [24, 48, 72], index=2, format_func=lambda x: f"{x} hours", key="d5_horizon")
    with p2:
        cdu_demand = st.number_input("Expected CDU crude demand (m³/h)", min_value=0.0, max_value=50000.0, value=1000.0, step=50.0, key="d5_cdu_demand")
    with p3:
        max_receipts = st.number_input("Site-approved simultaneous receipt connections", min_value=1, max_value=9, value=2, step=1, key="d5_max_receipts")
    with p4:
        max_cdu_sources = st.number_input("Site-approved simultaneous CDU source tanks", min_value=1, max_value=9, value=3, step=1, key="d5_max_cdu_sources")

    # Tank summary / predictions
    summary_rows = []
    predictions = {}
    for tid in TANK_IDS:
        t = tanks[tid]
        prediction = tank_settling_prediction(t, assays)
        predictions[tid] = prediction
        gross = tank_gross_volume(t)
        available = max(tank_oil_rich_volume(t), 0.0) if t["quality"].get("released") else 0.0
        remaining_cap = (t["working_capacity_m3"] - gross) if t.get("working_capacity_m3") else None
        elapsed = parse_iso_elapsed_hours(t.get("last_mix_at"))
        remaining_settle = prediction.get("remaining_h")
        drain_rate = t.get("approved_drain_rate_m3_h")
        drain_h = t["free_water_m3"] / drain_rate if drain_rate and drain_rate > 0 else None
        summary_rows.append({
            "Tank": tid,
            "Role": t["role"],
            "Gross m³": round(gross, 1),
            "Working limit m³": round(t["working_capacity_m3"], 1) if t.get("working_capacity_m3") else "NOT SET",
            "Ullage m³": round(remaining_cap, 1) if remaining_cap is not None else "NOT SET",
            "Crude fractions": ", ".join(f"{n}: {100*f:.1f}%" for n, f in zip(CRUDE_NAMES, tank_crude_fractions(t)) if f > 0.001) or "Empty",
            "Free water m³": round(t["free_water_m3"], 1),
            "Rag m³": round(t["rag_layer_m3"], 1),
            "Water cut %": round(tank_water_cut_pct(t), 2),
            "T90 h": round(prediction["t_capture_h"], 1) if prediction.get("t_capture_h") is not None else "N/A",
            "Remaining settle h": round(remaining_settle, 1) if remaining_settle is not None else "N/A",
            "Ideal drain h": round(drain_h, 2) if drain_h is not None else "N/A",
            "QC released": bool(t["quality"].get("released")),
            "CDU available m³": round(available, 1),
        })
    st.dataframe(summary_rows, use_container_width=True)

    total_gross = sum(tank_gross_volume(t) for t in tanks.values())
    total_free_water = sum(t["free_water_m3"] for t in tanks.values())
    total_rag = sum(t["rag_layer_m3"] for t in tanks.values())
    total_qc_available = sum(tank_oil_rich_volume(t) for t in tanks.values() if t["quality"].get("released"))
    total_demand = cdu_demand * planning_horizon
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total farm gross inventory", f"{total_gross:,.0f} m³")
    k2.metric("Recorded free water", f"{total_free_water:,.0f} m³")
    k3.metric("Recorded rag layer", f"{total_rag:,.0f} m³")
    k4.metric("Current QC-released oil-rich volume", f"{total_qc_available:,.0f} m³")
    st.metric(f"CDU requirement over {planning_horizon} h", f"{total_demand:,.0f} m³", delta=f"{total_qc_available-total_demand:,.0f} m³ versus currently released inventory")

    # Rule-based next-action board, not an automated scheduler.
    st.subheader("Rule-based 24–72-hour planning recommendations")
    st.caption("These are prompts for the shift plan, not an optimisation solver or operating authority.")
    recs = []
    for tid in TANK_IDS:
        t = tanks[tid]
        pred = predictions[tid]
        if t["role"] == "Offline / maintenance":
            action = "Remain offline; maintenance clearance required."
        elif tank_gross_volume(t) <= 0.01:
            action = "Available: consider receipt after working-capacity and line-up checks."
        elif pred.get("remaining_h") is not None and pred["remaining_h"] > 0:
            action = f"Continue settling; estimated remaining {pred['remaining_h']:.1f} h."
        elif t["free_water_m3"] > 0.1 and not t.get("free_water_confirmed"):
            action = "Measure/confirm free-water interface before planning draw-off."
        elif t["free_water_m3"] > 0.1:
            action = "Assess controlled free-water draw-off; keep rag layer separate."
        elif t["quality"].get("released"):
            action = "CDU candidate; confirm current blend demand and line-up."
        else:
            action = "Obtain representative sample, laboratory results and authorised quality release."
        recs.append({"Tank": tid, "Current role": t["role"], "Suggested next review": action})
    st.dataframe(recs, use_container_width=True)

    if sum(1 for t in tanks.values() if t["role"] == "Receiving") > max_receipts:
        st.error("Current tank role assignments exceed the entered simultaneous receipt connection limit.")
    if sum(1 for t in tanks.values() if t["role"] == "CDU charging") > max_cdu_sources:
        st.error("Current tank role assignments exceed the entered simultaneous CDU source limit.")

    st.divider()
    st.subheader("Tank transaction and operating record")
    chosen_tank = st.selectbox("Select tank to update", TANK_IDS, key="d5_action_tank")
    t = tanks[chosen_tank]
    current_gross = tank_gross_volume(t)
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Selected tank gross", f"{current_gross:,.1f} m³")
    a2.metric("Oil-rich volume", f"{tank_oil_rich_volume(t):,.1f} m³")
    a3.metric("Free water", f"{t['free_water_m3']:,.1f} m³")
    a4.metric("Rag layer", f"{t['rag_layer_m3']:,.1f} m³")

    st.subheader("Selected tank — coloured phase inventory")
    if t.get("tank_height_m") and t.get("tank_diameter_m"):
        tank_prediction_for_viz = predictions.get(chosen_tank, {})
        fig_tank_layers, layer_info = coloured_tank_phase_figure(
            float(t["tank_height_m"]), float(t["tank_diameter_m"]),
            float(t["free_water_m3"]), float(t["rag_layer_m3"]),
            float(tank_oil_rich_volume(t)),
            tank_prediction_for_viz.get("d_m"),
            tank_prediction_for_viz.get("weights"),
            tank_prediction_for_viz.get("vh"),
            float(tank_prediction_for_viz.get("elapsed_h") or 0.0),
            title=f"{chosen_tank} — inventory-based phase representation"
        )
        st.plotly_chart(fig_tank_layers, use_container_width=True)
        if layer_info["overflow"]:
            st.error("Entered phase volumes exceed the configured cylindrical shell height. Check tank dimensions and inventory reconciliation.")
        if not t.get("free_water_confirmed"):
            st.warning("The blue layer reflects the entered free-water volume, but its measurement is not currently confirmed.")
        st.caption("Layer heights are calculated from entered phase volumes and the entered cylindrical geometry. The visual does not locate the true interface; use the approved tank measurement method and strapping table.")
    else:
        st.info("Enter and save the selected tank's height and diameter under Day 2 to display its inventory-based coloured layers.")

    role_col1, role_col2 = st.columns([2, 1])
    with role_col1:
        planned_role = st.selectbox("Current / planned operating role", TANK_ROLES, index=TANK_ROLES.index(t["role"]) if t["role"] in TANK_ROLES else 0, key=f"d5_role_choice_{chosen_tank}")
    with role_col2:
        if st.button("Save tank role", key=f"d5_role_save_{chosen_tank}"):
            if planned_role == "CDU-ready" and not t["quality"].get("released", False):
                st.error("A tank cannot be marked CDU-ready without a current recorded quality release.")
            elif planned_role == "Water draw-off" and (t["free_water_m3"] <= 0 or not t.get("free_water_confirmed", False)):
                st.error("Confirm a positive free-water volume before assigning water draw-off.")
            elif planned_role == "CDU charging" and not t["quality"].get("released", False):
                st.error("A current quality release is required before assigning CDU charging.")
            elif planned_role == "Receiving" and (t.get("working_capacity_m3") is None or t.get("working_capacity_m3") <= 0):
                st.error("Set an approved working capacity before assigning receipt.")
            else:
                t["role"] = planned_role
                add_history(t, "Tank role changed", f"Role set to {planned_role}.")
                st.success(f"{chosen_tank} role updated to {planned_role}.")

    action_tabs = st.tabs(["Opening inventory", "Receipt", "Water draw-off", "Quality release", "CDU withdrawal", "Mixing / recirculation"])

    # Opening inventory / reconciliation
    with action_tabs[0]:
        st.write("Use this once to enter a verified opening inventory or after an approved full inventory reconciliation.")
        with st.form(f"d5_opening_form_{chosen_tank}"):
            o1, o2, o3 = st.columns(3)
            with o1:
                opening_total = st.number_input("Verified total gross inventory (m³)", min_value=0.0, max_value=200000.0, value=float(current_gross), step=100.0, key=f"open_total_{chosen_tank}")
                opening_wc = st.number_input("Dispersed water cut in oil-rich phase (%)", min_value=0.0, max_value=80.0, value=float(tank_water_cut_pct(t)), step=0.1, key=f"open_wc_{chosen_tank}")
            with o2:
                open_fw = st.number_input("Confirmed free-water volume (m³)", min_value=0.0, max_value=100000.0, value=float(t["free_water_m3"]), step=10.0, key=f"open_fw_{chosen_tank}")
                open_rag = st.number_input("Assessed rag-layer volume (m³)", min_value=0.0, max_value=100000.0, value=float(t["rag_layer_m3"]), step=10.0, key=f"open_rag_{chosen_tank}")
            with o3:
                open_k = st.number_input("Kirkuk %", 0.0, 100.0, float(100*tank_crude_fractions(t)[0]), 1.0, key=f"open_k_{chosen_tank}")
                open_b = st.number_input("Basrah Medium %", 0.0, 100.0, float(100*tank_crude_fractions(t)[1]), 1.0, key=f"open_b_{chosen_tank}")
                open_t = st.number_input("Turkish crude %", 0.0, 100.0, float(100*tank_crude_fractions(t)[2]), 1.0, key=f"open_t_{chosen_tank}")
            confirm_opening = st.checkbox("I have reconciled this opening inventory against approved tank measurement records", key=f"open_confirm_{chosen_tank}")
            submit_opening = st.form_submit_button("Save opening inventory")
        if submit_opening:
            if not confirm_opening:
                st.error("Confirm the reconciliation basis before recording opening inventory.")
            else:
                try:
                    apply_opening_inventory(t, opening_total, [open_k, open_b, open_t], opening_wc, open_fw, open_rag)
                    st.success("Opening inventory recorded. Settling clock started and prior quality release cleared.")
                except ValueError as exc:
                    st.error(str(exc))

    # Receipt
    with action_tabs[1]:
        st.write("Record a completed receipt. The model adds measured crude and incoming dispersed-water volumes to the existing heel.")
        with st.form(f"d5_receipt_form_{chosen_tank}"):
            r1, r2 = st.columns(2)
            with r1:
                receipt_vol = st.number_input("Total receipt volume (m³)", min_value=0.0, max_value=100000.0, value=10000.0, step=100.0, key=f"receipt_vol_{chosen_tank}")
                receipt_wc = st.number_input("Incoming dispersed water cut (%)", min_value=0.0, max_value=50.0, value=1.0, step=0.1, key=f"receipt_wc_{chosen_tank}")
                receipt_temp = st.number_input("Receipt temperature (°C)", min_value=0.0, max_value=120.0, value=40.0, step=1.0, key=f"receipt_temp_{chosen_tank}")
            with r2:
                r_k = st.number_input("Kirkuk fraction (%)", 0.0, 100.0, 100.0, 1.0, key=f"receipt_k_{chosen_tank}")
                r_b = st.number_input("Basrah Medium fraction (%)", 0.0, 100.0, 0.0, 1.0, key=f"receipt_b_{chosen_tank}")
                r_t = st.number_input("Turkish crude fraction (%)", 0.0, 100.0, 0.0, 1.0, key=f"receipt_t_{chosen_tank}")
            receipt_compat = st.checkbox("Compatibility approval recorded for this receipt / heel combination", key=f"receipt_compat_{chosen_tank}")
            receipt_lineup = st.checkbox("Receipt line-up independently verified and receipt completed", key=f"receipt_lineup_{chosen_tank}")
            submit_receipt = st.form_submit_button("Record completed receipt and reset settling clock")
        if submit_receipt:
            if not receipt_lineup:
                st.error("Confirm the completed receipt and verified line-up.")
            else:
                try:
                    record_receipt(t, receipt_vol, [r_k, r_b, r_t], receipt_wc, receipt_temp, receipt_compat)
                    st.success("Receipt recorded. Tank quality release cleared and settling clock reset.")
                except ValueError as exc:
                    st.error(str(exc))

    # Water draw-off
    with action_tabs[2]:
        st.write("This records actual free-water removal only. The rag layer and dispersed water are not included in the draw quantity.")
        st.metric("Confirmed free-water inventory", f"{t['free_water_m3']:,.1f} m³")
        with st.form(f"d5_drain_form_{chosen_tank}"):
            drain_vol = st.number_input("Actual free-water draw volume (m³)", min_value=0.0, max_value=max(float(t["free_water_m3"]), 1.0), value=0.0, step=1.0, key=f"drain_vol_{chosen_tank}")
            drain_rate = st.number_input("Approved draw-off rate (m³/h)", min_value=0.0, max_value=10000.0, value=float(t["approved_drain_rate_m3_h"] or 0.0), step=1.0, key=f"drain_rate_{chosen_tank}")
            measured_drain = st.checkbox("Current free-water measurement confirmed", value=bool(t["free_water_confirmed"]), key=f"drain_measured_{chosen_tank}")
            destination = st.checkbox("Receiving oily-water / slop system capacity confirmed", key=f"drain_destination_{chosen_tank}")
            drain_lineup = st.checkbox("Drain routing and line-up independently verified", key=f"drain_lineup_{chosen_tank}")
            permit = st.checkbox("Required permit / operator authorisation confirmed", key=f"drain_permit_{chosen_tank}")
            submit_drain = st.form_submit_button("Record actual completed free-water draw")
        if submit_drain:
            try:
                duration = record_water_draw(t, drain_vol, drain_rate, measured_drain, destination, drain_lineup, permit)
                st.success(f"Recorded {drain_vol:.1f} m³ free-water draw. Ideal hydraulic duration: {duration:.2f} h; actual elapsed time should be recorded separately.")
            except ValueError as exc:
                st.error(str(exc))

    # Quality release
    with action_tabs[3]:
        st.write("Release is based on manually entered laboratory results and user-entered limits. The application does not create a refinery specification.")
        with st.form(f"d5_qc_form_{chosen_tank}"):
            q1, q2 = st.columns(2)
            with q1:
                lab_bsw = st.number_input("Laboratory BS&W (%)", min_value=0.0, max_value=100.0, value=0.2, step=0.01, key=f"qc_bsw_{chosen_tank}")
                bsw_limit = st.number_input("Approved maximum BS&W (%)", min_value=0.0, max_value=100.0, value=0.5, step=0.01, key=f"qc_bswlim_{chosen_tank}")
            with q2:
                lab_salt = st.number_input("Laboratory salt (mg/L; enter method's reporting basis)", min_value=0.0, max_value=100000.0, value=10.0, step=1.0, key=f"qc_salt_{chosen_tank}")
                salt_limit = st.number_input("Approved maximum salt (mg/L)", min_value=0.0, max_value=100000.0, value=20.0, step=1.0, key=f"qc_saltlim_{chosen_tank}")
            qc_compat = st.checkbox("Crude blend compatibility approved", key=f"qc_compat_{chosen_tank}")
            qc_bottom = st.checkbox("Current bottom-water measurement completed and reviewed", value=bool(t["free_water_confirmed"]), key=f"qc_bottom_{chosen_tank}")
            submit_qc = st.form_submit_button("Record laboratory quality release")
        if submit_qc:
            try:
                record_quality_release(t, lab_bsw, bsw_limit, lab_salt, salt_limit, qc_compat, qc_bottom)
                st.success("Quality release recorded. Any subsequent receipt, mixing, water draw or withdrawal invalidates the release.")
            except ValueError as exc:
                st.error(str(exc))

    # CDU withdrawal
    with action_tabs[4]:
        st.metric("Oil-rich inventory eligible for potential CDU withdrawal", f"{tank_oil_rich_volume(t):,.1f} m³")
        st.write("The model removes crude components and dispersed water proportionally from the oil-rich inventory. It does not withdraw the bottom free-water layer or rag layer.")
        with st.form(f"d5_cdu_form_{chosen_tank}"):
            charge_volume = st.number_input("CDU withdrawal volume (m³)", min_value=0.0, max_value=max(tank_oil_rich_volume(t), 0.0), value=0.0, step=100.0, key=f"cdu_vol_{chosen_tank}")
            cdu_lineup = st.checkbox("CDU source line-up, flow path and destination confirmed", key=f"cdu_lineup_{chosen_tank}")
            submit_charge = st.form_submit_button("Record completed CDU withdrawal")
        if submit_charge:
            try:
                removed = record_cdu_withdrawal(t, charge_volume, cdu_lineup)
                st.success(f"Recorded CDU withdrawal {charge_volume:.1f} m³. Removed components: {removed}. Residual tank requires reassessment before further release.")
            except ValueError as exc:
                st.error(str(exc))

    # Mixing / recirculation event
    with action_tabs[5]:
        st.write("A receipt, recirculation, mixing or significant disturbance resets the settling estimate. Record the event rather than retaining the previous elapsed time.")
        with st.form(f"d5_mix_form_{chosen_tank}"):
            event_type = st.selectbox("Event type", ["Recirculation", "Additional mixing", "Transfer disturbance", "Other significant agitation"], key=f"mix_type_{chosen_tank}")
            event_note = st.text_area("Event details / operating reference", key=f"mix_note_{chosen_tank}")
            submit_mix = st.form_submit_button("Record event and reset settling clock")
        if submit_mix:
            t["last_mix_at"] = utc_now_iso()
            t["role"] = "Settling / conditioning"
            t["dsd"]["source"] = "Re-sample required after disturbance"
            invalidate_quality(t, f"{event_type} occurred")
            add_history(t, event_type, event_note or "Settling clock reset after significant disturbance.")
            st.success("Settling clock reset. Re-sampling and quality review required as appropriate.")

    st.divider()
    st.subheader("Tank history")
    history = t.get("history", [])
    if history:
        st.dataframe(list(reversed(history[-30:])), use_container_width=True)
    else:
        st.caption("No transactions have been recorded for this tank in the current session.")

    # Transaction export for spreadsheet review without adding a dependency.
    all_history = []
    for tid, tank_record in tanks.items():
        for entry in tank_record.get("history", []):
            all_history.append({"tank_id": tid, **entry})
    if all_history:
        output = io.StringIO()
        fieldnames = ["tank_id", "timestamp_utc", "action", "detail", "volume_m3"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_history)
        st.download_button("Download tank transaction history CSV", data=output.getvalue(), file_name="tank_farm_history.csv", mime="text/csv", key="d5_history_csv")

    st.divider()
    st.subheader("Operating safeguards and model limitations")
    st.markdown("""
1. The 100,000 m³ figure is nominal capacity, not permission to fill to 100,000 m³. Each tank needs an approved working capacity and level setpoints.
2. Product level, free-water interface, rag-layer boundary and dispersed water are separate quantities.
3. A strapping table is tank-specific. A generic cylindrical formula is not an acceptable substitute for custody or operational inventory reconciliation.
4. A receipt into an existing heel changes composition and resets the settling clock. Mixed-crude receipts require recorded compatibility approval.
5. The 90% capture time is a reduced-order settling estimate from volume-based DSD percentiles. It excludes in-tank population-balance coalescence, local water concentration gradients, inlet hydraulics and detailed rag-layer physics.
6. Free-water drainage duration is an ideal volume/rate calculation. The operator must stop on the approved interface / quality criteria; do not drain rag as if it were pure water.
7. CDU-ready status requires recorded laboratory release and site checks. A predicted settling time never grants automatic release.
8. Session-state data is not multi-user persistent storage. Export/import JSON snapshots or implement a properly governed shared database in a later, separately authorised architecture change.
9. This simulator must not write to PLCs, SIS, ATGs, valves or pump controls. It is decision-support only.
""")

st.caption(f"{APP_VERSION} · Single application file · Uses Streamlit, NumPy and Plotly already imported by the supplied application.")
