import streamlit as st
import math
import pandas as pd

# Set page configuration
st.set_page_config(page_title="Oil Storage Calculator", layout="wide")

st.title("🛢️ Oil Storage & Troubleshooting Calculator")
st.markdown("This app calculates **water-in-oil settling times** using Stokes' Law, based on the provided Kirkuk and Basrah Medium crude assays.")

# --- 1. CRUDE DATA ---
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239}
}

def get_density(api):
    sg = 141.5 / (131.5 + api)
    return sg * 999.0

def get_viscosity(crude_name, temp_c):
    data = CRUDES[crude_name]
    if temp_c <= 20: return data["visc_20"]
    if temp_c >= 50: return data["visc_50"]
    
    if temp_c <= 40:
        fraction = (temp_c - 20) / (40 - 20)
        return data["visc_20"] - fraction * (data["visc_20"] - data["visc_40"])
    else:
        fraction = (temp_c - 40) / (50 - 40)
        return data["visc_40"] - fraction * (data["visc_40"] - data["visc_50"])

def calculate_settling_time(crude_name, temp_c, tank_height_m, droplet_microns):
    rho_oil = get_density(CRUDES[crude_name]["api"])
    rho_water = 998.0
    
    visc_cst = get_viscosity(crude_name, temp_c)
    visc_pas = visc_cst * rho_oil / 1000.0
    
    d_m = droplet_microns * 1e-6
    g = 9.81
    
    v = ((rho_water - rho_oil) * g * (d_m**2)) / (18 * visc_pas)
    time_hours = (tank_height_m / v) / 3600
    return time_hours

# --- UI CONTROLS ---
st.sidebar.header("Tank & Fluid Parameters")
tank_h = st.sidebar.number_input("Tank Settling Height (m)", min_value=1.0, max_value=30.0, value=12.0, step=0.5)
droplet = st.sidebar.number_input("Water Droplet Diameter (µm)", min_value=10, max_value=500, value=100, step=10)
temp_c = st.sidebar.slider("Operating Temperature (°C)", min_value=20, max_value=60, value=40, step=1)

st.write(f"### Settling Results at {temp_c}°C")
st.write(f"Calculating time for water droplets to settle through **{tank_h} meters** of oil.")

# --- CALCULATIONS & DISPLAY ---
col1, col2 = st.columns(2)

with col1:
    st.subheader("Kirkuk")
    k_time = calculate_settling_time("Kirkuk", temp_c, tank_h, droplet)
    k_visc = get_viscosity("Kirkuk", temp_c)
    st.metric(label="Settling Time", value=f"{k_time:.1f} hours")
    st.text(f"Viscosity: {k_visc:.2f} cSt")

with col2:
    st.subheader("Basrah Medium")
    b_time = calculate_settling_time("Basrah Medium", temp_c, tank_h, droplet)
    b_visc = get_viscosity("Basrah Medium", temp_c)
    st.metric(label="Settling Time", value=f"{b_time:.1f} hours")
    st.text(f"Viscosity: {b_visc:.2f} cSt")

st.markdown("---")
st.subheader("Comparison Table (20°C to 50°C)")
    
temps = [20, 30, 40, 50]
data = []
for t in temps:
    k_t = calculate_settling_time("Kirkuk", t, tank_h, droplet)
    b_t = calculate_settling_time("Basrah Medium", t, tank_h, droplet)
    data.append({
        "Temperature (°C)": t, 
        "Kirkuk (Hours)": round(k_t, 1), 
        "Basrah Medium (Hours)": round(b_t, 1)
    })
    
df = pd.DataFrame(data)
st.dataframe(df, use_container_width=True)

st.info("Note: Stokes' Law assumes dilute, non-interacting droplets. Real-world settling times may be longer due to hindered settling, asphaltene films, and rag layers.")
