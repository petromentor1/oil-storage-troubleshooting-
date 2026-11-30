import streamlit as st
import math
import pandas as pd
import numpy as np

st.set_page_config(page_title="Oil Storage & Troubleshooting", layout="wide")

st.title("🛢️ Oil Terminal & Storage Management")
st.markdown("Comprehensive toolkit covering settling optimization, tank gauging, blending, and pipeline troubleshooting.")

# --- CRUDE DATA ---
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007, "sulphur": 2.24, "asphaltenes": 2.7},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239, "sulphur": 3.54, "asphaltenes": 3.4}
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

# ==========================================
# TABS
# ==========================================
tab1, tab2, tab3, tab4 = st.tabs([
    "🌡️ Day 1-2: Settling & Optimization", 
    "📏 Day 2: Gauging & Static", 
    "🧪 Day 3: Blending & Compatibility",
    "🚰 Day 4-5: Pipeline & Spills"
])

# ==========================================
# TAB 1: SETTLING & OPTIMIZATION
# ==========================================
with tab1:
    st.header("Water-in-Oil Settling Optimization")
    st.markdown("Optimize settling times by adjusting temperature, demulsifier, and inlet shear.")
    
    col_ctrl, col_res = st.columns([1, 2])
    
    with col_ctrl:
        crude = st.selectbox("Select Crude", list(CRUDES.keys()))
        temp_c = st.slider("Operating Temperature (°C)", 20, 80, 40, step=5)
        tank_h = st.number_input("Tank Settling Height (m)", 2.0, 25.0, 12.0)
        
        st.subheader("Emulsion Variables")
        water_cut = st.slider("Water Cut (%)", 0.0, 30.0, 2.0, step=0.5)
        droplet = st.slider("Initial Droplet Size (µm)", 20, 500, 100, step=10)
        
        st.subheader("Optimization Levers")
        demulsifier = st.slider("Demulsifier Effectiveness (%)", 0, 90, 50, help="Reduces settling time by breaking interfacial films")
        inlet_shear = st.select_slider("Inlet Shear Level", options=["Low (Diffuser)", "Medium", "High (Free-fall)"])
        
        # Shear modifies droplet size
        shear_mult = {"Low (Diffuser)": 1.5, "Medium": 1.0, "High (Free-fall)": 0.5}[inlet_shear]
        effective_droplet = droplet * shear_mult

    with col_res:
        # Physics Calculation
        rho_oil = get_density(CRUDES[crude]["api"])
        rho_water = 998.0
        visc_cst = get_viscosity(crude, temp_c)
        visc_pas = (visc_cst * 1e-6) * rho_oil # Corrected unit conversion!
        
        d_m = effective_droplet * 1e-6
        g = 9.81
        
        # Stokes Law
        v_stokes = ((rho_water - rho_oil) * g * (d_m**2)) / (18 * visc_pas)
        
        # Hindered settling (Richardson-Zaki)
        phi_water = water_cut / 100.0
        v_hindered = v_stokes * ((1 - phi_water) ** 4.65)
        
        # Demulsifier effect (empirical acceleration)
        v_final = v_hindered * (1 + (demulsifier / 100.0) * 2)
        
        time_hours = (tank_h / v_final) / 3600
        
        st.subheader("Results")
        st.metric(label=f"Settling Time for {crude}", value=f"{time_hours:.1f} hours")
        
        if time_hours > 48:
            st.error("🔴 Settling time is too long (> 48h). Increase temperature, add demulsifier, or fix inlet shear.")
        elif time_hours > 24:
            st.warning("🟡 Settling time is borderline (24-48h).")
        else:
            st.success("🟢 Settling time is optimal (< 24h).")
            
        st.info(f"**Effective Droplet Size:** {effective_droplet:.1f} µm (after shear & demulsifier)  \n**Dynamic Viscosity:** {visc_pas*1000:.2f} cP")

# ==========================================
# TAB 2: GAUGING & STATIC
# ==========================================
with tab2:
    st.header("Tank Gauging & Static Electricity")
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Custody Transfer Gauging")
        tov = st.number_input("Total Observed Volume (m³)", 0.0, 100000.0, 5000.0)
        fw = st.number_input("Free Water (m³)", 0.0, 10000.0, 100.0)
        sed = st.number_input("Sediment (m³)", 0.0, 1000.0, 2.0)
        tank_temp = st.number_input("Tank Temp (°C)", 15.0, 80.0, 40.0)
        
        # Simplified VCF (ASTM D1250)
        alpha = 0.00065
        vcf = math.exp(-alpha * (tank_temp - 15) - 0.8 * (alpha**2) * ((tank_temp - 15)**2))
        
        gov = tov - fw
        gsv = gov * vcf
        nsv = gsv - sed
        
        st.write(f"**VCF:** {vcf:.4f}")
        st.write(f"**GOV (Gross Observed Vol):** {gov:,.1f} m³")
        st.write(f"**GSV (Gross Standard Vol):** {gsv:,.1f} m³")
        st.metric("NSV (Net Standard Volume)", f"{nsv:,.1f} m³")
        
    with col2:
        st.subheader("Static Electricity Relaxation")
        st.markdown("Time required for static charge to dissipate before tank dipping.")
        cond = st.number_input("Product Conductivity (pS/m)", 1.0, 1000.0, 50.0)
        
        eps_0 = 8.854e-12
        eps_r = 2.2 # Crude oil relative permittivity
        tau = (eps_r * eps_0) / (cond * 1e-12)
        
        st.metric("Relaxation Time (τ)", f"{tau:.1f} seconds")
        st.write(f"**Safe Wait Time (5τ):** {tau*5:.1f} seconds (approx {tau*5/60:.1f} minutes)")
        if tau > 30:
            st.warning("Low conductivity. Long relaxation time required. Avoid splash filling!")

# ==========================================
# TAB 3: BLENDING & COMPATIBILITY
# ==========================================
with tab3:
    st.header("Blending & Compatibility (Day 3)")
    st.markdown("Blend Kirkuk and Basrah Medium. Check Asphaltene stability.")
    
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        k_vol = st.slider("Kirkuk Volume (%)", 0, 100, 50)
        b_vol = 100 - k_vol
        st.write(f"Basrah Medium Volume: **{b_vol}%**")
        
        # Blend API (Volume-weighted SG)
        sg_k = 141.5 / (131.5 + CRUDES["Kirkuk"]["api"])
        sg_b = 141.5 / (131.5 + CRUDES["Basrah Medium"]["api"])
        sg_mix = (k_vol/100)*sg_k + (b_vol/100)*sg_b
        api_mix = 141.5 / sg_mix - 131.5
        
        # Blend Sulphur (Mass weighted)
        density_k = sg_k * 999
        density_b = sg_b * 999
        mass_k = (k_vol/100) * density_k
        mass_b = (b_vol/100) * density_b
        total_mass = mass_k + mass_b
        sulphur_mix = ((mass_k * CRUDES["Kirkuk"]["sulphur"]) + (mass_b * CRUDES["Basrah Medium"]["sulphur"])) / total_mass
        
        st.subheader("Blend Properties")
        st.metric("Blend API", f"{api_mix:.1f}")
        st.metric("Blend Sulphur (%wt)", f"{sulphur_mix:.2f}%")

    with col_b2:
        st.subheader("Compatibility (CII Index)")
        # Simplified Colloidal Instability Index (CII)
        # CII = (Saturates + Asphaltenes) / (Aromatics + Resins)
        # We approximate Saturates/Aromatics based on crude type for this model.
        st.write("CII < 0.7 = Stable | CII 0.7-0.9 = Moderate | CII > 0.9 = Unstable")
        
        # Dummy values for demonstration
        sat_mix = 55.0 - (b_vol * 0.05)
        asph_mix = 2.7 + (b_vol * 0.01)
        arom_mix = 30.0 + (b_vol * 0.02)
        res_mix = 12.3 + (b_vol * 0.02)
        
        cii = (sat_mix + asph_mix) / (arom_mix + res_mix)
        
        if cii < 0.7:
            st.success(f"CII = {cii:.2f} (Stable)")
        elif cii < 0.9:
            st.warning(f"CII = {cii:.2f} (Moderate Risk - Monitor Rag Layer)")
        else:
            st.error(f"CII = {cii:.2f} (Unstable - Do Not Blend!)")

# ==========================================
# TAB 4: PIPELINE & SPILLS
# ==========================================
with tab4:
    st.header("Pipeline Pigging & Spill Response")
    col_p1, col_p2 = st.columns(2)
    
    with col_p1:
        st.subheader("Pigging Frequency")
        pipe_len = st.number_input("Pipeline Length (km)", 1.0, 500.0, 50.0)
        pipe_id = st.number_input("Pipe ID (inches)", 6.0, 48.0, 16.0)
        holdup = st.slider("Liquid Holdup Fraction", 0.01, 0.30, 0.10)
        
        # Volume
        id_m = pipe_id * 0.0254
        area = math.pi * (id_m/2)**2
        volume_holdup = area * (pipe_len * 1000) * holdup
        
        st.write(f"**Liquid Holdup Volume:** {volume_holdup:.1f} m³")
        st.write(f"**Recommended Pigging:** Every {max(1, int(volume_holdup / 10))} days")
        
    with col_p2:
        st.subheader("Spill Evaporation")
        spill_vol = st.number_input("Spill Volume (m³)", 1.0, 1000.0, 10.0)
        spill_area = spill_vol / 0.001 # assuming 1mm thickness
        
        st.write(f"**Estimated Spread Area:** {spill_area:,.0f} m²")
        st.write(f"**Radius:** {math.sqrt(spill_area/math.pi):.1f} m")
