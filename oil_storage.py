import math

# --- 1. CRUDE DATA (From your assays) ---
CRUDES = {
    "Kirkuk": {"api": 34.2, "visc_20": 8.684, "visc_40": 5.023, "visc_50": 4.007, "asphaltenes": 2.7},
    "Basrah Medium": {"api": 28.2, "visc_20": 25.84, "visc_40": 12.44, "visc_50": 9.239, "asphaltenes": 3.4}
}

def get_density(api):
    """Convert API gravity to density in kg/m3 at 15C"""
    sg = 141.5 / (131.5 + api)
    return sg * 999.0

def get_viscosity(crude_name, temp_c):
    """Simple linear interpolation for viscosity based on assay data"""
    data = CRUDES[crude_name]
    if temp_c <= 20: return data["visc_20"]
    if temp_c >= 50: return data["visc_50"]
    
    if temp_c <= 40:
        # Interpolate between 20 and 40
        fraction = (temp_c - 20) / (40 - 20)
        return data["visc_20"] - fraction * (data["visc_20"] - data["visc_40"])
    else:
        # Interpolate between 40 and 50
        fraction = (temp_c - 40) / (50 - 40)
        return data["visc_40"] - fraction * (data["visc_40"] - data["visc_50"])

def calculate_settling_time(crude_name, temp_c, tank_height_m=12.0, droplet_microns=100):
    """
    Calculates settling time using Stokes Law.
    v = (rho_w - rho_o) * g * d^2 / (18 * mu)
    """
    # Properties
    rho_oil = get_density(CRUDES[crude_name]["api"])
    rho_water = 998.0 # Approx at 20C-50C
    
    visc_cst = get_viscosity(crude_name, temp_c)
    visc_pas = visc_cst * rho_oil / 1000.0 # Dynamic viscosity (Pa.s)
    
    d_m = droplet_microns * 1e-6 # convert to meters
    g = 9.81
    
    # Stokes velocity (m/s)
    v = ((rho_water - rho_oil) * g * (d_m**2)) / (18 * visc_pas)
    
    # Time in hours
    time_hours = (tank_height_m / v) / 3600
    return time_hours

# --- RUN THE CALCULATION ---
if __name__ == "__main__":
    print("=== OIL STORAGE SETTLING CALCULATOR ===\n")
    
    tank_h = 12.0 # meters
    droplet = 100 # microns

    for crude in CRUDES.keys():
        print(f"--- {crude} ---")
        for temp in [20, 40, 50]:
            time_h = calculate_settling_time(crude, temp, tank_h, droplet)
            print(f"At {temp}°C: Settling time for 100µm droplet = {time_h:.1f} hours")
        print("\n")
