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
