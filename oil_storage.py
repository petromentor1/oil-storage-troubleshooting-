import streamlit as st
import math
import numpy as np
import plotly.graph_objects as go

# ==========================================
# PAGE CONFIG & HEADER
# ==========================================
st.set_page_config(page_title="Dr. Amjad Shah - Terminal Simulator", layout="wide")

st.markdown("""
    <div style='text-align: center; background-color: #0e1117; padding: 20px; border-radius: 10px; border: 1px solid #1f77b4;'>
        <h1 style='color: #1f77b4; margin-bottom: 0;'>🛢️ Advanced Terminal Digital Twin</h1>
        <h3 style='color: white; margin-top: 5px;'>Engineering Diagnostics & Incident Simulation</h3>
        <p style='color: #a0a0a0; font-size: 18px;'>Designed by <b>Dr. Amjad Shah, BSc, MSc, MPhil, PhD, FHEA, SPE, MEI, CEng</b></p>
    </div>
    <br>
""", unsafe_allow_html=True)

# ==========================================
# CRUDE DATA
# ==========================================
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007, "sulphur": 2.24, "asphaltenes": 2.7, "saturates": 55.0, "aromatics": 30.0, "resins": 12.3},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239, "sulphur": 3.54, "asphaltenes": 3.4, "saturates": 51.0, "aromatics": 36.6, "resins": 9.0}
}

# ==========================================
# 20 CASE SCENARIOS LIBRARY (Real-World Context)
# ==========================================
SCENARIOS = {
    "1. Baseline: Optimal Kirkuk Settling": {
        "tab": "Settling",
        "context": "A routine 500,000 bbl export tank operation in Ceyhan. Kirkuk crude arrives at 45°C. All systems nominal.",
        "impact": "Achieves 24-hour settling. Zero demurrage. Maximizes export margin.",
        "ref": "API MPMS Chapter 17.1",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 60, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "2. The 'Rag Layer' Nightmare (Shell Martinez)": {
        "tab": "Settling",
        "context": "Inspired by the 1998 Shell Martinez refinery upset. Heavy Basrah crude is stored at 25°C with an 18% water cut. The demulsifier injection pump fails.",
        "impact": "Massive stable emulsion layer blinds the radar gauges, leading to a 48-hour pump blockage and $2M in demurrage.",
        "ref": "SPE 36641 - Crude Oil Emulsion Stability",
        "p": {"crude": "Basrah Medium", "temp": 25, "wc": 18.0, "dem": 10, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "3. Arctic Winter Viscosity Shock": {
        "tab": "Settling",
        "context": "A sudden cold snap drops tank temperatures to 15°C. Basrah Medium viscosity skyrockets, bringing Stokes settling to a halt.",
        "impact": "Water droplets remain suspended. The desalter is flooded, leading to severe overhead corrosion in the CDU.",
        "ref": "GPSA Engineering Data Book, Section 7",
        "p": {"crude": "Basrah Medium", "temp": 15, "wc": 5.0, "dem": 20, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "4. Desalter Over-Shearing (Valve Throttling)": {
        "tab": "Settling",
        "context": "Operators throttle the inlet gate valve to control flow, creating immense shear forces that shatter water droplets into 20-micron mist.",
        "impact": "Physical settling becomes impossible. Chemical demulsifier usage triples, costing $50k/day.",
        "ref": "SPE 115658 - Droplet Breakup in Chokes",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 5.0, "dem": 80, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "5. Thermal Expansion Overflow (API 2350)": {
        "tab": "Custody",
        "context": "A tank is filled to 98% capacity at 15°C. The cargo is heated to 65°C for pumping. Thermal expansion pushes the liquid past the High-High alarm.",
        "impact": "Environmental spill and VOC release. Fines exceed $500,000 under MARPOL Annex I.",
        "ref": "API 2350 - Overfill Protection",
        "p": {"crude": "Kirkuk", "temp": 65, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "6. Custody Transfer Dispute (ASTM Table 6A vs 6B)": {
        "tab": "Custody",
        "context": "Ship's Bill of Lading is 12,400m³. Shore tank shows 12,200m³. The ship used generalized tables (6A) instead of crude tables (6B).",
        "impact": "A 0.5% discrepancy on a VLCC cargo equates to $1.5 Million. Arbitration required.",
        "ref": "ASTM D1250 / API MPMS 11.1",
        "p": {"crude": "Kirkuk", "temp": 55, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "7. High BS&W Carryover (Desalter Wash Water)": {
        "tab": "Custody",
        "context": "Desalter wash water rate is cut to save energy. Free water (FW) in the export tank rises to 500m³.",
        "impact": "You are paying for water. Refinery gets fined for off-spec crude.",
        "ref": "API MPMS Chapter 10.4",
        "p": {"crude": "Basrah Medium", "temp": 45, "wc": 15.0, "dem": 30, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "8. Asphaltene Dropout (Bahia Blanca Crisis)": {
        "tab": "Blending",
        "context": "Operators blend 80% heavy Basrah Medium with 20% ultra-light condensate to increase API.",
        "impact": "The light condensate strips resins from asphaltenes. Millions of barrels turn into solid sludge (CII > 1.0).",
        "ref": "SPE 25189 - Asphaltene Flocculation",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 20}
    },
    "9. Sour Crude Blending Limit (MARPOL)": {
        "tab": "Blending",
        "context": "To meet contract volume, operators blend high-sulphur Basrah into low-sulphur Kirkuk.",
        "impact": "Sulphur exceeds 3.5%. The receiving refinery rejects the cargo, forcing a distressed sale at a $5M loss.",
        "ref": "ISO 8754 - Sulphur Content",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 40}
    },
    "10. SPM Switch Loading (Static Discharge)": {
        "tab": "SPM",
        "context": "Loading crude immediately after Gasoline. Line conductivity is 10 pS/m. The relaxation time is too long.",
        "impact": "A static spark ignites the vapor space, causing a catastrophic explosion (like the 2009 Jaigad SPM incident).",
        "ref": "API RP 2003 - Protection Against Ignitions",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 10, "blend_k": 50}
    },
    "11. SPM Line Velocity Overspeed": {
        "tab": "SPM",
        "context": "To cut demurrage costs, operators pump at 3500 m³/h through a 24-inch line.",
        "impact": "Velocity > 3.5 m/s generates immense turbulence and static charge. Risk of hose rupture.",
        "ref": "OCIMF Guidelines for Ship/Shore Safety",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 50, "vel": 3.5, "cond": 50, "blend_k": 50}
    },
    "12. Demulsifier Overdose (Phase Flip)": {
        "tab": "Settling",
        "context": "Chemical injection pump gets stuck on 100% output.",
        "impact": "The surfactant concentration flips the emulsion from Water-in-Oil to Oil-in-Water, creating a persistent chemical sludge.",
        "ref": "SPE 65035 - Demulsifier Overdosing",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 100, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "13. Desalter Wash Water Failure (Chloride Attack)": {
        "tab": "Settling",
        "context": "Wash water rate drops to zero due to a pump failure. Salts remain in the crude.",
        "impact": "Hydrolysis of MgCl2 and CaCl2 creates HCl gas in the crude tower, causing rapid corrosion and a refinery shutdown.",
        "ref": "NACE SP0590 - Control of Corrosion",
        "p": {"crude": "Basrah Medium", "temp": 45, "wc": 8.0, "dem": 40, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "14. Tank Overfill (Buncefield Incident)": {
        "tab": "Custody",
        "context": "Gauge fails. Operator relies on a single level sensor. Tank fills to 100%.",
        "impact": "Vapor cloud explosion. Total loss of the terminal. (Inspired by the 2005 Buncefield disaster).",
        "ref": "HSE Buncefield Investigation Report",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "15. Vapor Recovery Unit (VRU) Failure": {
        "tab": "SPM",
        "context": "Loading light crude at 60°C while the VRU is offline.",
        "impact": "Breathing losses spike by 300%. Toxic H2S and VOCs released. Environmental agency fines.",
        "ref": "API 2517 - Evaporative Loss",
        "p": {"crude": "Kirkuk", "temp": 60, "wc": 2.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "16. Slop Tank Contamination": {
        "tab": "Blending",
        "context": "A valve lines up wrong. 1000 bbl of slop tank waste is pumped into a 500,000 bbl export tank.",
        "impact": "API drops, water cut spikes, and CII becomes unstable. The entire cargo is downgraded.",
        "ref": "API 2610 - Terminal Design",
        "p": {"crude": "Basrah Medium", "temp": 45, "wc": 10.0, "dem": 50, "vel": 2.0, "cond": 50, "blend_k": 20}
    },
    "17. Wax Appearance (Cold Basrah)": {
        "tab": "Settling",
        "context": "Tank temperature drops to 25°C. Wax crystals precipitate from the Basrah Medium.",
        "impact": "Wax acts as a solid emulsifier. The rag layer becomes rock-hard and cannot be broken chemically.",
        "ref": "SPE 164124 - Wax and Emulsion Interactions",
        "p": {"crude": "Basrah Medium", "temp": 25, "wc": 5.0, "dem": 20, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "18. Chemical Carryover (Refinery Poisoning)": {
        "tab": "Custody",
        "context": "Over-dosed demulsifier carries over into the ship's cargo.",
        "impact": "The downstream refinery catalyst is poisoned. The refiner claims $3M in damages.",
        "ref": "SPE 115658 - Demulsifier Side Effects",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 2.0, "dem": 100, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "19. High Shear via Pump Recirculation": {
        "tab": "Settling",
        "context": "Operators run the main transfer pump to mix the tank, creating extreme shear.",
        "impact": "All 100-micron droplets are shattered into 20-micron mist. Settling time goes from 24 hours to 3 weeks.",
        "ref": "API 2610 - Tank Mixing Systems",
        "p": {"crude": "Kirkuk", "temp": 45, "wc": 5.0, "dem": 30, "vel": 2.0, "cond": 50, "blend_k": 50}
    },
    "20. The Perfect Optimization (Digital Twin)": {
        "tab": "Settling",
        "context": "Basrah Medium at 60°C with optimal demulsifier and low inlet shear.",
        "impact": "Achieves settling in under 12 hours. Maximizes terminal throughput and eliminates demurrage.",
        "ref": "Industry Best Practice",
        "p": {"crude": "Basrah Medium", "temp": 60, "wc": 3.0, "dem": 90, "vel": 2.0, "cond": 50, "blend_k": 50}
    }
}

# ==========================================
# SIDEBAR: CONTACT & SCENARIOS
# ==========================================
with st.sidebar:
    with st.expander("📬 Contact & Training Information"):
        st.info("**Email:** petromentor1@gmail.com")
        st.success("All corporate trainings and bookings must be processed via the host.")
        
    st.markdown("---")
    st.header("🎯 Case Scenario Library")
    scenario_name = st.selectbox("Select Real-World Incident", list(SCENARIOS.keys()))
    
    scen = SCENARIOS[scenario_name]
    
    st.markdown(f"### {scenario_name}")
    st.info(f"**📖 Case Context:** {scen['context']}")
    st.error(f"**💸 Operational Impact:** {scen['impact']}")
    st.warning(f"**📚 Reference:** {scen['ref']}")

# ==========================================
# PHYSICS FUNCTIONS
# ==========================================
def get_density(api, temp_c=15.0):
    sg = 141.5 / (131.5 + api)
    beta = 0.00065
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
    
    v_stokes = ((rho_w - rho_o) * g * (d_m**2)) / (18 * visc_pas)
    phi = water_cut_pct / 100.0
    v_hindered = v_stokes * ((1 - phi) ** 4.65)
    v_final = v_hindered * (1 + (demulsifier_pct / 100.0) * 2.5)
    time_h = (15 / v_final) / 3600 if v_final > 0 else 999
    return time_h, v_final, rho_o, visc_pas

# ==========================================
# TABS
# ==========================================
tab1, tab2, tab3, tab4 = st.tabs([
    "🌡️ 3D Settling Simulation", 
    "📏 Custody Gauging (Day 2)", 
    "🧪 Blending & CII (Day 3)",
    "🚢 SPM & Static Dynamics"
])

# --- TAB 1: SETTLING ---
with tab1:
    col_ctrl, col_gauge = st.columns([1, 2])
    with col_ctrl:
        crude = st.selectbox("Crude Type", list(CRUDES.keys()), index=0 if scen["p"]["crude"]=="Kirkuk" else 1, key=f"c_{scenario_name}")
        temp_c = st.slider("Tank Temp (°C)", 15, 80, scen["p"]["temp"], key=f"t_{scenario_name}")
        water_cut = st.slider("Water Cut (%)", 0.1, 25.0, scen["p"]["wc"], key=f"w_{scenario_name}")
        droplet = st.slider("Initial Droplet Size (µm)", 20, 500, 150, key=f"d_{scenario_name}")
        demulsifier = st.slider("Demulsifier Dosage (%)", 0, 100, scen["p"]["dem"], key=f"dem_{scenario_name}")

    time_hours, v_final, rho_oil, visc = calc_settling(crude, temp_c, droplet, demulsifier, water_cut)

    with col_gauge:
        fig_gauge = go.Figure(go.Indicator(
            mode = "gauge+number+delta", value = time_hours,
            title = {'text': "Total Settling Time (Hours)", 'font': {'size': 24}},
            delta = {'reference': 24, 'increasing': {'color': "red"}, 'decreasing': {'color': "green"}},
            gauge = {
                'axis': {'range': [0, 72]}, 'bar': {'color': "#1f77b4", 'thickness': 0.3},
                'steps': [
                    {'range': [0, 24], 'color': 'rgba(0, 255, 0, 0.3)'},
                    {'range': [24, 48], 'color': 'rgba(255, 255, 0, 0.3)'},
                    {'range': [48, 72], 'color': 'rgba(255, 0, 0, 0.3)'}],
                'threshold': {'line': {'color': "red", 'width': 4}, 'thickness': 0.75, 'value': 24}
            }
        ))
        fig_gauge.update_layout(height=250, margin=dict(l=20, r=20, t=50, b=20))
        st.plotly_chart(fig_gauge, use_container_width=True)

    st.markdown("---")
    st.subheader("🎥 Interactive 3D Animation: Droplet Kinematics")
    st.write("Drag the slider below to simulate time progression. Watch the layers form and droplets fall.")
    
    sim_time = st.slider("Simulation Time-Lapse (Hours)", 0.0, max(72.0, time_hours + 10), 0.0, step=1.0, key=f"sim_{scenario_name}")

    water_height_base = 15 * (water_cut / 100)
    settled_frac = min(1.0, sim_time / time_hours) if time_hours > 0 else 1.0
    
    rag_height = max(0.2, 4.0 * (1 - settled_frac)) 
    current_water_height = water_height_base + (4.0 - rag_height)
    
    # 3D Plot
    fig = go.Figure()
    z = np.linspace(0, 15, 50)
    theta = np.linspace(0, 2*np.pi, 50)
    theta_grid, z_grid = np.meshgrid(theta, z)
    x_grid = 10 * np.cos(theta_grid)
    y_grid = 10 * np.sin(theta_grid)
    
    # 1. Oil Layer (Transparent)
    z_oil = np.where(z_grid > current_water_height + rag_height, z_grid, np.nan)
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_oil, colorscale=[[0, 'lightyellow'], [1, 'gold']], showscale=False, opacity=0.1, name='Oil Phase', showlegend=True))

    # 2. Rag Layer (Emulsion)
    z_rag = np.where((z_grid > current_water_height) & (z_grid <= current_water_height + rag_height), z_grid, np.nan)
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_rag, colorscale=[[0, 'darkred'], [1, 'orange']], showscale=False, opacity=0.9, name='Rag Layer (Emulsion)', showlegend=True))

    # 3. Water Layer
    z_w = np.where(z_grid <= current_water_height, z_grid, np.nan)
    fig.add_trace(go.Surface(x=x_grid, y=y_grid, z=z_w, colorscale=[[0, 'darkblue'], [1, 'cyan']], showscale=False, opacity=0.9, name='Water Bed', showlegend=True))

    # 4. Droplets (Strictly inside the tank using polar coordinates)
    np.random.seed(42) 
    num_drops = 400
    r_drop = 9.0 * np.sqrt(np.random.rand(num_drops)) 
    theta_drop = 2 * np.pi * np.random.rand(num_drops)
    drop_x = r_drop * np.cos(theta_drop)
    drop_y = r_drop * np.sin(theta_drop)
    
    drop_z_initial = np.random.uniform(current_water_height + rag_height, 15, num_drops)
    fall_distance = v_final * sim_time * 3600
    drop_z_current = np.maximum(current_water_height, drop_z_initial - fall_distance)

    fig.add_trace(go.Scatter3d(
        x=drop_x, y=drop_y, z=drop_z_current,
        mode='markers', marker=dict(size=4, color='cyan', symbol='circle', opacity=0.8), name='Water Droplets', showlegend=True
    ))

    # Force Legend to show for Surfaces by adding dummy scatter traces
    fig.add_trace(go.Scatter3d(x=[None], y=[None], z=[None], mode='markers', marker=dict(size=10, color='gold'), name='Oil Phase (Volume)'))
    fig.add_trace(go.Scatter3d(x=[None], y=[None], z=[None], mode='markers', marker=dict(size=10, color='orange'), name='Rag Layer (Emulsion)'))
    fig.add_trace(go.Scatter3d(x=[None], y=[None], z=[None], mode='markers', marker=dict(size=10, color='darkblue'), name='Water Bed (Free Water)'))
    fig.add_trace(go.Scatter3d(x=[None], y=[None], z=[None], mode='markers', marker=dict(size=5, color='cyan'), name='Suspended Droplets'))

    fig.update_layout(
        scene=dict(
            xaxis=dict(title='X (m)', showbackground=False, range=[-11, 11]),
            yaxis=dict(title='Y (m)', showbackground=False, range=[-11, 11]),
            zaxis=dict(title='Height (m)', range=[0, 16]),
            camera=dict(eye=dict(x=1.5, y=1.5, z=1.0))
        ),
        margin=dict(l=0, r=0, b=0, t=0),
        height=600,
        legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01, bgcolor='rgba(255, 255, 255, 0.8)')
    )
    st.plotly_chart(fig, use_container_width=True)

# --- TAB 2: CUSTODY ---
with tab2:
    col1, col2 = st.columns(2)
    with col1:
        tov = st.number_input("Total Observed Volume (TOV) [m³]", value=12400.0)
        fw = st.number_input("Free Water (FW) [m³]", value=150.0)
        tank_temp = st.number_input("Cargo Temp [°C]", value=float(scen["p"]["temp"]), key=f"ct_{scenario_name}")
        
        alpha = 0.00065
        vcf = math.exp(-alpha * (tank_temp - 15) - 0.8 * (alpha**2) * ((tank_temp - 15)**2))
        gov = tov - fw
        gsv = gov * vcf
        nsv = gsv - 2.0
        
        st.markdown(f"**VCF:** `{vcf:.5f}`")
        st.metric("Shore NSV", f"{nsv:,.2f} m³")
        
    with col2:
        ship_nsv = st.number_input("Ship NSV [m³]", value=12400.0 if "Dispute" in scenario_name else nsv)
        diff = nsv - ship_nsv
        pct_diff = (diff / ship_nsv) * 100
        
        st.metric("Difference (Shore - Ship)", f"{diff:.2f} m³")
        st.metric("Difference (%)", f"{pct_diff:.3f}%")
        
        if abs(pct_diff) > 0.3:
            st.error("🚨 **ALERT:** Discrepancy > 0.3% tolerance! \n\nCheck Table 6A vs 6B or temperature probes.")
        else:
            st.success("✅ Within acceptable operational tolerance.")

# --- TAB 3: BLENDING ---
with tab3:
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        k_vol = st.slider("Kirkuk Volume (%)", 0, 100, scen["p"]["blend_k"], key=f"bk_{scenario_name}")
        b_vol = 100 - k_vol
        st.write(f"Basrah Medium Volume: **{b_vol}%**")
        
        sg_k = 141.5 / (131.5 + CRUDES["Kirkuk"]["api"])
        sg_b = 141.5 / (131.5 + CRUDES["Basrah Medium"]["api"])
        sg_mix = (k_vol/100)*sg_k + (b_vol/100)*sg_b
        api_mix = 141.5 / sg_mix - 131.5
        sulphur_mix = (k_vol/100)*CRUDES["Kirkuk"]["sulphur"] + (b_vol/100)*CRUDES["Basrah Medium"]["sulphur"]
        
        st.metric("Blend API", f"{api_mix:.2f}°")
        st.metric("Blend Sulphur", f"{sulphur_mix:.2f} wt%")

    with col_b2:
        sat_mix = (k_vol/100)*CRUDES["Kirkuk"]["saturates"] + (b_vol/100)*CRUDES["Basrah Medium"]["saturates"]
        asp_mix = (k_vol/100)*CRUDES["Kirkuk"]["asphaltenes"] + (b_vol/100)*CRUDES["Basrah Medium"]["asphaltenes"]
        aro_mix = (k_vol/100)*CRUDES["Kirkuk"]["aromatics"] + (b_vol/100)*CRUDES["Basrah Medium"]["aromatics"]
        res_mix = (k_vol/100)*CRUDES["Kirkuk"]["resins"] + (b_vol/100)*CRUDES["Basrah Medium"]["resins"]
        cii = (sat_mix + asp_mix) / (aro_mix + res_mix)
        
        fig_cii = go.Figure(go.Indicator(
            mode = "gauge+number", value = cii, title = {'text': "CII Index (Stability)"},
            gauge = {'axis': {'range': [0.4, 1.5]}, 'bar': {'color': "black"},
                     'steps': [
                         {'range': [0.4, 0.7], 'color': "lightgreen"},
                         {'range': [0.7, 0.9], 'color': "yellow"},
                         {'range': [0.9, 1.5], 'color': "red"}]}
        ))
        fig_cii.update_layout(height=250)
        st.plotly_chart(fig_cii, use_container_width=True)
        
        if cii > 0.9:
            st.error("🚨 **CRITICAL:** Asphaltenes will flocculate. Add aromatic solvent immediately.")
        elif cii > 0.7:
            st.warning("⚠️ **WARNING:** Marginal stability. Monitor closely.")
        else:
            st.success("✅ **STABLE:** Safe to blend.")

# --- TAB 4: SPM ---
with tab4:
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        cond = st.number_input("Product Conductivity (pS/m)", value=float(scen["p"]["cond"]))
        eps_0 = 8.854e-12
        eps_r = 2.2
        tau = (eps_r * eps_0) / (cond * 1e-12)
        
        st.markdown(f"**Relaxation Time (τ):** `{tau:.1f} s`")
        st.markdown(f"**Safe Wait Time (5τ):** `{tau*5:.1f} s`")
        
        if tau > 30:
            st.error("🚨 **DANGER:** Static charge dissipating slowly. Wait 5τ before dipping.")
            
    with col_s2:
        velocity = st.number_input("Line Velocity (m/s)", value=float(scen["p"]["vel"]))
        if velocity > 3.0:
            st.error("🚨 **HIGH RISK:** Velocity > 3 m/s generates immense static. Reduce flow.")
        else:
            st.success("✅ Velocity within safe API RP 2003 limits.")
