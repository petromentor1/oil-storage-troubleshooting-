import streamlit as st
import math
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px

st.set_page_config(page_title="Advanced Terminal Operations", layout="wide")

st.title("🛢️ Advanced Terminal Digital Twin & Troubleshooting")
st.markdown("Complete physics-based simulation for Storage Tank Operations, Custody Transfer, Blending & Logistics.")

# --- DATA ---
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007, "sulphur": 2.24, "asphaltenes": 2.7, "saturates": 55.0, "aromatics": 30.0, "resins": 12.3},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239, "sulphur": 3.54, "asphaltenes": 3.4, "saturates": 51.0, "aromatics": 36.6, "resins": 9.0}
}

# --- PHYSICS FUNCTIONS ---
def get_density(api, temp_c=15.0):
    sg = 141.5 / (131.5 + api)
    # Linear thermal expansion approx
    beta = 0.00065
    rho_15 = sg * 999.0
    return rho_15 * (1 - beta * (temp_c - 15.0))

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

def calc_settling_v(crude, temp, d_um):
    rho_o = get_density(CRUDES[crude]["api"], temp)
    rho_w = 998.0
    visc_cst = get_viscosity(crude, temp)
    visc_pas = (visc_cst * 1e-6) * rho_o # Correct conversion to Pa.s
    d_m = d_um * 1e-6
    g = 9.81
    v_stokes = ((rho_w - rho_o) * g * (d_m**2)) / (18 * visc_pas)
    return v_stokes, rho_o, visc_pas

# --- SIDEBAR: CASE SCENARIOS ---
st.sidebar.header("🎯 Real-Life Case Scenarios")
scenario = st.sidebar.selectbox("Load Scenario", [
    "Normal Operations",
    "Case 1: High BS&W in Basrah Medium",
    "Case 2: Custody Transfer Dispute (Shore vs Ship)",
    "Case 3: Asphaltene Dropout (Blending)",
    "Case 4: Static Discharge Risk (Switch Loading)"
])

# ==========================================
# TABS
# ==========================================
tab1, tab2, tab3, tab4 = st.tabs([
    "🛢️ 3D Settling & Optimization", 
    "📏 Custody Gauging (Day 2)", 
    "🧪 Blending & CII (Day 3)",
    "🚢 SPM Marine Loading"
])

# ==========================================
# TAB 1: 3D SETTLING & OPTIMIZATION
# ==========================================
with tab1:
    col_ctrl, col_3d = st.columns([1, 2])
    
    with col_ctrl:
        st.subheader("Tank & Fluid Parameters")
        crude = st.selectbox("Crude Type", list(CRUDES.keys()))
        temp_c = st.slider("Tank Temp (°C)", 20, 80, 45)
        water_cut = st.slider("Water Cut (%)", 0.1, 20.0, 2.0)
        droplet = st.slider("Initial Droplet (µm)", 20, 500, 150)
        
        st.subheader("Optimization Levers")
        demulsifier = st.slider("Demulsifier Effectiveness (%)", 0, 95, 50)
        shear = st.radio("Inlet Shear", ["Low (Diffuser)", "High (Free-fall)"])
        
        shear_mult = 1.5 if shear == "Low (Diffuser)" else 0.6
        eff_droplet = droplet * shear_mult
        
        # Calculations
        v_s, rho_o, visc = calc_settling_v(crude, temp_c, eff_droplet)
        v_hindered = v_s * ((1 - (water_cut/100))**4.65)
        v_final = v_hindered * (1 + (demulsifier/100)*2)
        time_hours = (15 / v_final) / 3600
        
        if scenario == "Case 1: High BS&W in Basrah Medium":
            st.error("⚠️ Scenario Active: Heavy crude with tight emulsion. Demulsifier required.")
            time_hours *= 1.5 # Penalty

        st.metric("Settling Time to 15m", f"{time_hours:.1f} hrs")
        st.metric("Dynamic Viscosity", f"{visc*1000:.1f} cP")
        
        # Gauges
        fig_gauge = go.Figure(go.Indicator(
            mode = "gauge+number", value = time_hours,
            title = {'text': "Settling Time (Hrs)"},
            gauge = {'axis': {'range': [0, 100]},
                     'bar': {'color': "darkblue"},
                     'steps': [
                         {'range': [0, 24], 'color': "lightgreen"},
                         {'range': [24, 48], 'color': "yellow"},
                         {'range': [48, 100], 'color': "red"}]}
        ))
        fig_gauge.update_layout(height=200, margin=dict(l=10, r=10, t=30, b=10))
        st.plotly_chart(fig_gauge, use_container_width=True)

    with col_3d:
        st.subheader("3D Tank Visualization (Settling Gradient)")
        
        # Generate 3D Tank
        z = np.linspace(0, 15, 50)
        theta = np.linspace(0, 2*np.pi, 50)
        theta_grid, z_grid = np.meshgrid(theta, z)
        x_grid = 10 * np.cos(theta_grid)
        y_grid = 10 * np.sin(theta_grid)

        fig = go.Figure()

        # Water Layer (0 to water_height)
        water_height = 15 * (water_cut / 100)
        z_water = np.where(z_grid <= water_height, z_grid, np.nan)
        
        fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_water, colorscale='Blues', showscale=False, opacity=0.9, name='Water'))
        
        # Oil Layer (water_height to 15)
        z_oil = np.where(z_grid > water_height, z_grid, np.nan)
        fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_oil, colorscale='YlOrBr', showscale=False, opacity=0.4, name='Oil'))

        # Emulsion/Rag Layer
        z_rag = np.where((z_grid > water_height) & (z_grid <= water_height + 1), z_grid, np.nan)
        fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_rag, colorscale='Reds', showscale=False, opacity=0.8, name='Rag Layer'))

        # Droplets
        np.random.seed(42)
        num_drops = 100
        drop_x = 8 * np.random.randn(num_drops)
        drop_y = 8 * np.random.randn(num_drops)
        drop_z = np.random.uniform(water_height, 15, num_drops)
        
        fig.add_trace(go.Scatter3d(
            x=drop_x, y=drop_y, z=drop_z,
            mode='markers',
            marker=dict(size=3, color='rgba(0, 150, 255, 0.8)', symbol='circle'),
            name='Water Droplets'
        ))

        fig.update_layout(
            scene=dict(
                xaxis_title='X (m)', yaxis_title='Y (m)', zaxis_title='Height (m)',
                zaxis=dict(range=[0, 16]),
                camera=dict(eye=dict(x=1.5, y=1.5, z=1.2))
            ),
            margin=dict(l=0, r=0, b=0, t=0),
            height=600,
            showlegend=False
        )
        st.plotly_chart(fig, use_container_width=True)

# ==========================================
# TAB 2: CUSTODY GAUGING (Day 2)
# ==========================================
with tab2:
    st.header("Custody Transfer Gauging & Discrepancies")
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Tank Gauging (Shore)")
        tov = st.number_input("TOV (m³)", 1000.0, 50000.0, 12000.0)
        fw = st.number_input("Free Water (m³)", 0.0, 1000.0, 120.0)
        sed = st.number_input("Sediment (m³)", 0.0, 100.0, 2.0)
        tank_temp = st.number_input("Tank Temp (°C)", 15.0, 80.0, 45.0)
        
        # ASTM D1250 VCF (Crude)
        alpha = 0.00065
        vcf = math.exp(-alpha * (tank_temp - 15) - 0.8 * (alpha**2) * ((tank_temp - 15)**2))
        
        gov = tov - fw
        gsv = gov * vcf
        nsv = gsv - sed
        
        st.write(f"**VCF:** {vcf:.5f}")
        st.write(f"**GOV:** {gov:,.2f} m³")
        st.write(f"**GSV:** {gsv:,.2f} m³")
        st.metric("Shore NSV", f"{nsv:,.2f} m³")
        
    with col2:
        st.subheader("Ship Bill of Lading (B/L)")
        ship_nsv = st.number_input("Ship NSV (m³)", 1000.0, 50000.0, 11980.0)
        
        diff = nsv - ship_nsv
        pct_diff = (diff / ship_nsv) * 100
        
        st.metric("Difference (Shore - Ship)", f"{diff:.2f} m³")
        st.metric("Difference (%)", f"{pct_diff:.3f}%")
        
        if abs(pct_diff) > 0.5:
            st.error("🚨 Discrepancy Exceeds 0.5% Tolerance! Investigate Immediately.")
            st.write("**Checklist:** Check VCF (ASTM 6B vs 6A), Verify ROB, check line displacement, verify meter factor.")
        else:
            st.success("✅ Within acceptable 0.5% tolerance.")
            
        if scenario == "Case 2: Custody Transfer Dispute (Shore vs Ship)":
            st.warning("⚠️ Case 2 Active: Discrepancy is high. Check if the ship used the wrong temperature (e.g., 15°C vs actual).")

# ==========================================
# TAB 3: BLENDING & COMPATIBILITY (Day 3)
# ==========================================
with tab3:
    st.header("Blending & Asphaltene Stability")
    
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        k_vol = st.slider("Kirkuk Volume (%)", 0, 100, 50)
        b_vol = 100 - k_vol
        st.write(f"Basrah Medium Volume: **{b_vol}%**")
        
        sg_k = 141.5 / (131.5 + CRUDES["Kirkuk"]["api"])
        sg_b = 141.5 / (131.5 + CRUDES["Basrah Medium"]["api"])
        sg_mix = (k_vol/100)*sg_k + (b_vol/100)*sg_b
        api_mix = 141.5 / sg_mix - 131.5
        
        density_k = sg_k * 999
        density_b = sg_b * 999
        mass_k = (k_vol/100) * density_k
        mass_b = (b_vol/100) * density_b
        total_mass = mass_k + mass_b
        sulphur_mix = ((mass_k * CRUDES["Kirkuk"]["sulphur"]) + (mass_b * CRUDES["Basrah Medium"]["sulphur"])) / total_mass
        
        st.metric("Blend API", f"{api_mix:.2f}°")
        st.metric("Blend Sulphur", f"{sulphur_mix:.2f} wt%")

    with col_b2:
        st.subheader("Colloidal Instability Index (CII)")
        # Blend SARA
        sat_mix = (k_vol/100)*CRUDES["Kirkuk"]["saturates"] + (b_vol/100)*CRUDES["Basrah Medium"]["saturates"]
        asp_mix = (k_vol/100)*CRUDES["Kirkuk"]["asphaltenes"] + (b_vol/100)*CRUDES["Basrah Medium"]["asphaltenes"]
        aro_mix = (k_vol/100)*CRUDES["Kirkuk"]["aromatics"] + (b_vol/100)*CRUDES["Basrah Medium"]["aromatics"]
        res_mix = (k_vol/100)*CRUDES["Kirkuk"]["resins"] + (b_vol/100)*CRUDES["Basrah Medium"]["resins"]
        
        cii = (sat_mix + asp_mix) / (aro_mix + res_mix)
        
        fig_cii = go.Figure(go.Indicator(
            mode = "gauge+number", value = cii,
            title = {'text': "CII Index"},
            gauge = {'axis': {'range': [0, 1.5]},
                     'bar': {'color': "black"},
                     'steps': [
                         {'range': [0, 0.7], 'color': "lightgreen"},
                         {'range': [0.7, 0.9], 'color': "yellow"},
                         {'range': [0.9, 1.5], 'color': "red"}]}
        ))
        st.plotly_chart(fig_cii, use_container_width=True)
        
        if cii > 0.9:
            st.error("🚨 Unstable Blend! High risk of asphaltene flocculation and rag layer formation.")
            if scenario == "Case 3: Asphaltene Dropout (Blending)":
                st.warning("⚠️ Case 3 Active: Do not proceed with this blend. Add aromatic solvents or segregate tanks.")
        elif cii > 0.7:
            st.warning("⚠️ Moderate risk. Monitor for sludge.")
        else:
            st.success("✅ Stable blend.")

# ==========================================
# TAB 4: SPM MARINE LOADING
# ==========================================
with tab4:
    st.header("Marine Loading & Static Electricity (SPM)")
    
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        st.subheader("Static Relaxation")
        cond = st.number_input("Product Conductivity (pS/m)", 1.0, 1000.0, 50.0)
        
        eps_0 = 8.854e-12
        eps_r = 2.2
        tau = (eps_r * eps_0) / (cond * 1e-12)
        
        st.write(f"**Relaxation Time (τ):** {tau:.1f} s")
        st.write(f"**Safe Wait Time (5τ):** {tau*5:.1f} s")
        
        if scenario == "Case 4: Static Discharge Risk (Switch Loading)":
            st.error("⚠️ Case 4 Active: Switch loading from Gasoline to Crude. Static generation is highly probable. Ensure bonding is intact and wait 5τ before dipping.")
            
    with col_s2:
        st.subheader("SPM Loading Rate")
        line_size = st.number_input("Line Size (inches)", 8.0, 36.0, 24.0)
        pump_rate = st.number_input("Pump Rate (m³/h)", 500.0, 5000.0, 2000.0)
        
        # Velocity check
        area = math.pi * ((line_size * 0.0254)/2)**2
        velocity = (pump_rate / 3600) / area
        
        st.metric("Line Velocity (m/s)", f"{velocity:.2f} m/s")
        
        if velocity > 3.0:
            st.warning("Velocity > 3 m/s. High risk of turbulence and static generation during initial loading.")
        else:
            st.success("Velocity within safe limits.")
