import streamlit as st
import math
import pandas as pd
import numpy as np
import plotly.graph_objects as go

# ==========================================
# PAGE CONFIG & HEADER
# ==========================================
st.set_page_config(page_title="Dr. Amjad Shah - Terminal Simulator", layout="wide")

st.markdown("""
    <h1 style='text-align: center; color: #1f77b4;'>🛢️ Advanced Terminal Digital Twin</h1>
    <h4 style='text-align: center;'>Created by Dr. Amjad Shah, BSc, MSc, MPhil, PhD, FHEA, SPE, MEI, CEng.</h4>
    <hr>
""", unsafe_allow_html=True)

# ==========================================
# SIDEBAR: CONTACT & SCENARIOS
# ==========================================
with st.sidebar:
    with st.expander("📬 Contact & Training Information"):
        st.info("**Email:** petromentor1@gmail.com")
        st.success("All corporate trainings and bookings must be processed via the host.")
        
    st.markdown("---")
    st.header("🎯 Real-Life Case Scenarios")
    scenario = st.selectbox("Load Incident Scenario", [
        "Normal Operations (Base Case)",
        "Case 1: The 'Rag Layer' Nightmare",
        "Case 2: Custody Transfer Dispute (Shore vs. Ship)",
        "Case 3: Asphaltene Dropout (Incompatible Blend)",
        "Case 4: SPM Static Discharge (Switch Loading)"
    ])

# ==========================================
# CRUDE DATA & PHYSICS
# ==========================================
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007, "sulphur": 2.24, "asphaltenes": 2.7, "saturates": 55.0, "aromatics": 30.0, "resins": 12.3},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239, "sulphur": 3.54, "asphaltenes": 3.4, "saturates": 51.0, "aromatics": 36.6, "resins": 9.0}
}

def get_density(api, temp_c=15.0):
    sg = 141.5 / (131.5 + api)
    beta = 0.00065 # Thermal expansion
    return (sg * 999.0) * (1 - beta * (temp_c - 15.0))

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

def calc_settling(crude, temp, d_um, demulsifier_pct, water_cut_pct):
    rho_o = get_density(CRUDES[crude]["api"], temp)
    rho_w = 998.0
    visc_cst = get_viscosity(crude, temp)
    visc_pas = (visc_cst * 1e-6) * rho_o 
    d_m = d_um * 1e-6
    g = 9.81
    
    # Stokes Law
    v_stokes = ((rho_w - rho_o) * g * (d_m**2)) / (18 * visc_pas)
    
    # Hindered Settling
    phi = water_cut_pct / 100.0
    v_hindered = v_stokes * ((1 - phi) ** 4.65)
    
    # Demulsifier acceleration
    v_final = v_hindered * (1 + (demulsifier_pct / 100.0) * 2.5)
    
    # Time to settle 15 meters (hours)
    time_h = (15 / v_final) / 3600 if v_final > 0 else 999
    
    return time_h, v_final, rho_o, visc_pas

# ==========================================
# TABS
# ==========================================
tab1, tab2, tab3, tab4 = st.tabs([
    "🌡️ 3D Settling Simulation", 
    "📏 Custody Gauging (ASTM D1250)", 
    "🧪 Blending & CII Compatibility",
    "🚢 SPM & Static Dynamics"
])

# ==========================================
# TAB 1: 3D ANIMATION & SETTLING
# ==========================================
with tab1:
    st.subheader("Scenario: " + scenario)
    
    # Apply Scenario Logic
    if scenario == "Case 1: The 'Rag Layer' Nightmare":
        st.error("🚨 **INCIDENT REPORT:** High water cut (18%) and severe emulsification. Demulsifier injection failed. You must manually optimize temperature and chemical dosage to break the rag layer.")
        default_crude, default_temp, default_wc, default_dem = "Basrah Medium", 25, 18.0, 10
    elif scenario == "Normal Operations (Base Case)":
        default_crude, default_temp, default_wc, default_dem = "Kirkuk", 45, 2.0, 60
    else:
        default_crude, default_temp, default_wc, default_dem = "Kirkuk", 45, 2.0, 60

    # Top Section: Controls and Huge Gauge
    col_ctrl, col_gauge = st.columns([1, 2])
    
    with col_ctrl:
        crude = st.selectbox("Crude Type", list(CRUDES.keys()), index=0 if default_crude=="Kirkuk" else 1)
        temp_c = st.slider("Tank Temp (°C)", 20, 80, default_temp)
        water_cut = st.slider("Water Cut (%)", 0.1, 25.0, default_wc)
        droplet = st.slider("Initial Droplet Size (µm)", 20, 500, 150)
        demulsifier = st.slider("Demulsifier Dosage (%)", 0, 100, default_dem)

    # Physics execution
    time_hours, v_final, rho_oil, visc = calc_settling(crude, temp_c, droplet, demulsifier, water_cut)

    with col_gauge:
        # Huge Gauge for Settling Time
        fig_gauge = go.Figure(go.Indicator(
            mode = "gauge+number+delta",
            value = time_hours,
            title = {'text': "Total Settling Time (Hours)", 'font': {'size': 24}},
            delta = {'reference': 24, 'increasing': {'color': "red"}, 'decreasing': {'color': "green"}},
            gauge = {
                'axis': {'range': [0, 72], 'tickwidth': 1, 'tickcolor': "darkblue"},
                'bar': {'color': "#1f77b4", 'thickness': 0.3},
                'bgcolor': "white",
                'borderwidth': 2,
                'bordercolor': "gray",
                'steps': [
                    {'range': [0, 24], 'color': 'rgba(0, 255, 0, 0.3)'},
                    {'range': [24, 48], 'color': 'rgba(255, 255, 0, 0.3)'},
                    {'range': [48, 72], 'color': 'rgba(255, 0, 0, 0.3)'}
                ],
                'threshold': {
                    'line': {'color': "red", 'width': 4},
                    'thickness': 0.75,
                    'value': 24
                }
            }
        ))
        fig_gauge.update_layout(height=250, margin=dict(l=20, r=20, t=50, b=20))
        st.plotly_chart(fig_gauge, use_container_width=True)

    st.markdown("---")
    st.subheader("🎥 Interactive 3D Animation: Droplet Kinematics")
    st.write("Drag the slider below to simulate time progression. Watch the emulsion (rag layer) break and water drop out.")
    
    sim_time = st.slider("Simulation Time-Lapse (Hours)", 0.0, max(72.0, time_hours + 10), 0.0, step=1.0)

    # 3D Animation Logic
    water_height_base = 15 * (water_cut / 100)
    
    # Calculate settling fraction
    if time_hours == 0:
        settled_frac = 1.0
    else:
        settled_frac = min(1.0, sim_time / time_hours)
    
    rag_height = max(0.2, 3.0 * (1 - settled_frac)) # Rag layer shrinks from 3m to 0.2m
    current_water_height = water_height_base + (3.0 - rag_height)
    
    # Generate 3D Plot
    fig = go.Figure()

    # Tank outline (Cylinder)
    z = np.linspace(0, 15, 50)
    theta = np.linspace(0, 2*np.pi, 50)
    theta_grid, z_grid = np.meshgrid(theta, z)
    x_grid = 10 * np.cos(theta_grid)
    y_grid = 10 * np.sin(theta_grid)
    
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_grid, opacity=0.05, showscale=False, colorscale='Greys', name='Tank Wall'))

    # Water Layer
    z_w = np.where(z_grid <= current_water_height, z_grid, np.nan)
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_w, colorscale=[[0, 'darkblue'], [1, 'cyan']], showscale=False, opacity=0.9, name='Water'))

    # Rag Layer (Emulsion)
    z_rag = np.where((z_grid > current_water_height) & (z_grid <= current_water_height + rag_height), z_grid, np.nan)
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_rag, colorscale=[[0, 'darkred'], [1, 'orange']], showscale=False, opacity=0.8, name='Rag Layer'))

    # Droplets (Animated by math)
    np.random.seed(42) # Fixed seed so we can track them
    num_drops = 300
    drop_x = 8 * np.random.randn(num_drops)
    drop_y = 8 * np.random.randn(num_drops)
    
    # Initial positions (distributed from top to water height)
    drop_z_initial = np.random.uniform(current_water_height + rag_height, 15, num_drops)
    
    # Calculate fall distance based on physics
    fall_distance = v_final * sim_time * 3600
    drop_z_current = np.maximum(current_water_height, drop_z_initial - fall_distance)

    fig.add_trace(go.Scatter3d(
        x=drop_x, y=drop_y, z=drop_z_current,
        mode='markers',
        marker=dict(size=4, color='cyan', symbol='circle', opacity=0.8),
        name='Water Droplets'
    ))

    fig.update_layout(
        scene=dict(
            xaxis=dict(title='X (m)', showbackground=False),
            yaxis=dict(title='Y (m)', showbackground=False),
            zaxis=dict(title='Height (m)', range=[0, 16]),
            camera=dict(eye=dict(x=1.5, y=1.5, z=1.0))
        ),
        margin=dict(l=0, r=0, b=0, t=0),
        height=600,
        showlegend=True
    )
    st.plotly_chart(fig, use_container_width=True)

# ==========================================
# TAB 2: CUSTODY GAUGING
# ==========================================
with tab2:
    st.header("Custody Transfer & Discrepancy Investigation")
    
    if scenario == "Case 2: Custody Transfer Dispute (Shore vs. Ship)":
        st.error("🚨 **INCIDENT REPORT:** The ship's Bill of Lading (B/L) shows 12,400 m³, but your shore tank shows 12,200 m³. The discrepancy is > 0.5%. Investigate the VCF or temperature.")
        default_tov, default_fw, default_temp, default_ship = 12400.0, 150.0, 55.0, 12400.0
    else:
        default_tov, default_fw, default_temp, default_ship = 12000.0, 100.0, 45.0, 11900.0

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Shore Tank Measurement")
        tov = st.number_input("Total Observed Volume (TOV) [m³]", value=default_tov)
        fw = st.number_input("Free Water (FW) [m³]", value=default_fw)
        tank_temp = st.number_input("Cargo Temperature [°C]", value=default_temp)
        
        # Correct ASTM D1250 VCF calculation
        api = CRUDES["Kirkuk"]["api"]
        alpha = 0.00065
        vcf = math.exp(-alpha * (tank_temp - 15) - 0.8 * (alpha**2) * ((tank_temp - 15)**2))
        
        gov = tov - fw
        gsv = gov * vcf
        nsv = gsv - 2.0 # Assuming 2m3 sediment
        
        st.markdown(f"**VCF (Volume Correction Factor):** `{vcf:.5f}`")
        st.markdown(f"**GOV:** `{gov:,.2f} m³`")
        st.markdown(f"**GSV:** `{gsv:,.2f} m³`")
        st.metric("Shore Net Standard Volume (NSV)", f"{nsv:,.2f} m³")
        
    with col2:
        st.subheader("Ship B/L Measurement")
        ship_nsv = st.number_input("Ship NSV [m³]", value=default_ship)
        
        diff = nsv - ship_nsv
        pct_diff = (diff / ship_nsv) * 100
        
        st.metric("Difference (Shore - Ship)", f"{diff:.2f} m³")
        st.metric("Difference (%)", f"{pct_diff:.3f}%")
        
        if abs(pct_diff) > 0.3:
            st.error("🚨 **ALERT:** Discrepancy > 0.3% tolerance! \n\n**Action:** Check if the ship used ASTM Table 6A (Generalized) instead of 6B (Crude). Check if the ship's temperature probe is calibrated. Verify ROB (Remaining On Board).")
        else:
            st.success("✅ Within acceptable operational tolerance.")

# ==========================================
# TAB 3: BLENDING & COMPATIBILITY
# ==========================================
with tab3:
    st.header("Blending & Asphaltene Stability (CII Index)")
    
    if scenario == "Case 3: Asphaltene Dropout (Incompatible Blend)":
        st.error("🚨 **INCIDENT REPORT:** Tank farm mixed 80% Basrah Medium with 20% Light Condensate (Kirkuk). Massive black sludge is forming. Adjust the blend ratio immediately.")
        default_k = 20
    else:
        default_k = 50

    col_b1, col_b2 = st.columns(2)
    with col_b1:
        k_vol = st.slider("Kirkuk Volume (%)", 0, 100, default_k)
        b_vol = 100 - k_vol
        st.write(f"Basrah Medium Volume: **{b_vol}%**")
        
        # Blend API
        sg_k = 141.5 / (131.5 + CRUDES["Kirkuk"]["api"])
        sg_b = 141.5 / (131.5 + CRUDES["Basrah Medium"]["api"])
        sg_mix = (k_vol/100)*sg_k + (b_vol/100)*sg_b
        api_mix = 141.5 / sg_mix - 131.5
        
        # Blend Sulphur
        sulphur_mix = (k_vol/100)*CRUDES["Kirkuk"]["sulphur"] + (b_vol/100)*CRUDES["Basrah Medium"]["sulphur"]
        
        st.metric("Blend API", f"{api_mix:.2f}°")
        st.metric("Blend Sulphur", f"{sulphur_mix:.2f} wt%")

    with col_b2:
        st.subheader("Colloidal Instability Index (CII)")
        # Calculate SARA
        sat_mix = (k_vol/100)*CRUDES["Kirkuk"]["saturates"] + (b_vol/100)*CRUDES["Basrah Medium"]["saturates"]
        asp_mix = (k_vol/100)*CRUDES["Kirkuk"]["asphaltenes"] + (b_vol/100)*CRUDES["Basrah Medium"]["asphaltenes"]
        aro_mix = (k_vol/100)*CRUDES["Kirkuk"]["aromatics"] + (b_vol/100)*CRUDES["Basrah Medium"]["aromatics"]
        res_mix = (k_vol/100)*CRUDES["Kirkuk"]["resins"] + (b_vol/100)*CRUDES["Basrah Medium"]["resins"]
        
        cii = (sat_mix + asp_mix) / (aro_mix + res_mix)
        
        fig_cii = go.Figure(go.Indicator(
            mode = "gauge+number", value = cii,
            title = {'text': "CII Index (Stability)"},
            gauge = {'axis': {'range': [0.4, 1.5]},
                     'bar': {'color': "black"},
                     'steps': [
                         {'range': [0.4, 0.7], 'color': "lightgreen"},
                         {'range': [0.7, 0.9], 'color': "yellow"},
                         {'range': [0.9, 1.5], 'color': "red"}]}
        ))
        fig_cii.update_layout(height=250, margin=dict(l=20, r=20, t=50, b=20))
        st.plotly_chart(fig_cii, use_container_width=True)
        
        if cii > 0.9:
            st.error("🚨 **CRITICAL:** CII > 0.9. Asphaltenes will flocculate and drop out of suspension. Do not pump this blend. Add aromatic solvent (xylene) immediately.")
        elif cii > 0.7:
            st.warning("⚠️ **WARNING:** CII between 0.7 and 0.9. Marginal stability. Monitor closely for sludge formation in the bottom of the tank.")
        else:
            st.success("✅ **STABLE:** Asphaltenes are well-peptized. Safe to blend.")

# ==========================================
# TAB 4: SPM & STATIC DYNAMICS
# ==========================================
with tab4:
    st.header("SPM Loading & Static Electricity")
    
    if scenario == "Case 4: SPM Static Discharge (Switch Loading)":
        st.error("🚨 **INCIDENT REPORT:** You are switching from loading Gasoline (high static) to Crude Oil. The line conductivity is extremely low. An explosion risk exists. Adjust the flow rate.")
        default_cond, default_vel = 10.0, 3.5
    else:
        default_cond, default_vel = 50.0, 2.0

    col_s1, col_s2 = st.columns(2)
    with col_s1:
        st.subheader("Static Relaxation Time")
        cond = st.number_input("Product Conductivity (pS/m)", value=default_cond)
        
        eps_0 = 8.854e-12
        eps_r = 2.2
        tau = (eps_r * eps_0) / (cond * 1e-12)
        
        st.markdown(f"**Relaxation Time (τ):** `{tau:.1f} seconds`")
        st.markdown(f"**Safe Wait Time (5τ):** `{tau*5:.1f} seconds`")
        
        if tau > 30:
            st.error("🚨 **DANGER:** Static charge is dissipating too slowly. You MUST wait at least 5τ before dipping the tank or disconnecting the loading arm.")
            
    with col_s2:
        st.subheader("Loading Velocity")
        velocity = st.number_input("Line Velocity (m/s)", value=default_vel)
        
        if velocity > 3.0:
            st.error("🚨 **HIGH RISK:** Velocity > 3 m/s generates immense static charge and turbulence. Reduce flow rate immediately to prevent spark ignition.")
        else:
            st.success("✅ Velocity within safe API RP 2003 limits.")
