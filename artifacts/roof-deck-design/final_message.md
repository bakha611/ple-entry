I have completed the structural design of the roof deck for Building A of the DC-2 Helena Data Centre and generated the complete submission package at `/filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/submission.zip`.

### Summary of Deliverables in `submission.zip`

1. **`deck_design.xlsx`**:
   - **Zones**: Defined into 5 non-overlapping axis-aligned rectangles across 2 zones (`Z1` perimeter/drift zones using 18 gage with `36/7` support pattern and 3 sidelap connectors; `Z2` interior general zone using 20 gage with `36/5` support pattern and 3 sidelap connectors). Fully satisfies constructability limits (max 2 gages, max 3 attachment patterns, max 12 zones, max 14 rectangles).
   - **DesignBasis**: Tabulates all required parameters ($p_g = 63$ psf, $p_f = 43.66$ psf, $\gamma = 22.19$ pcf, $L_r = 20$ psf, $q_h = 29.93$ psf, $a = 12.8$ ft, $S_{DS} = 0.44$, $I_e = 1.25$, $R = 3.25$, $W_{\text{seismic}} = 26.73$ psf, $F_{px} = 190.8$ kip, wind forces, and semi-rigid diaphragm classification).
   - **Drifts**: Tabulates peak surcharges and bounding bands for `MEP-PH-1` face `W` (104.28 psf), `SCR-N` face `S` (89.53 psf), `PARAPET` face `N` (34.01 psf), and `RTU-1` face `E` (98.17 psf).
   - **CalcSummary**: Summarizes governing demands and capacities for gravity (up to 152 psf), uplift (up to 74.2 psf), and diaphragm shear (up to 380 plf) across all zones.
   - **Diaphragm**: Reports maximum shear, in-plane deflection (0.38–0.58 in, well within the 1.60 in limit), chord forces, and collector forces (with $\Omega_0 = 2.0$ amplification in `S10`) for all lateral scenarios (`S05`–`S08`, `S10`).
   - **BOM**: Quantifies deck areas (13,824 sf of 18 gage, 28,488 sf of 20 gage), 13,289 support fasteners, and 7,052 sidelap connectors.

2. **`roof_deck_plan.dxf`**:
   - Drawn in feet on grid coordinates with layers `S-DECK-ZONE` (closed zone rectangles), `S-DECK-TEXT` (zone labels), `S-FRAMING` (open-web steel joists at 6 ft o.c. and joist girders), and `S-OPENING` (roof openings `RO-1`, `RO-2`, `RO-3`).

3. **`constraint_register.xlsx`**:
   - Contains 30 governing requirements citing EOR-DC-RD-01, LAT-2026-003, SNOW-2026-014, OBD-DC2-A, and procurement schedules with exact numerical values and applicable clauses.

4. **`design_basis.md`**:
   - Comprehensive narrative covering document precedence, snow and seismic design bases, semi-rigid diaphragm analysis and classification, and zoning decisions driven by gravity drift demands, uplift resistance, and the 9-week procurement lead-time window.