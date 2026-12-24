Completed and verified the Building A2 wind lateral design submittal at:
/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip

Deliverables packaged in submission.zip (exact 5 files, 144,471 bytes):
  1. lateral_schedule.xlsx      9 worksheets matching template headings, 0 blank/placeholder cells
  2. diaphragm_plan.dxf         417 entities across all 7 required layers on building grid (feet), TRANSVERSE (W01) and LONGITUDINAL (W07) plans, ASD basis stated on face
  3. constraint_register.xlsx   Sheet Register with 107 clause-audited rows citing only current issued documents (0 superseded/archive rows, <= 8 numbers/row)
  4. calculations.pdf           8 pages, 8.5 x 11 portrait, ASD basis stated on face and headers, covering all 7 required sections plus VE-1 and mesh convergence
  5. design_basis.md            Required 9-item basis table, 6-line governing scenario table, and prose resolution of all document conflicts

Key Governing Parameters & As-Built Verification:
  Code / Risk Category          2021 IBC (MT ARM 24.301.131), ASCE 7-16, Risk Category III (NDDC-AHJ-014)
  Wind Hazard                   V = 115 mph, Exposure C, Kd = 0.85, Kzt = 1.19 (TS-2026-02), Ke = 0.8671 (zg = 3940.0 ft, ALTA-2025-77)
  Velocity Pressures            q_h = 28.75 psf (h = 28.00 ft), q_p = 29.37 psf (+31.00 ft parapet), q_p = 30.31 psf (+36.00 ft north screen wall on N108-N111)
  As-Built Geometry             39,600 sf net roof area (240x180 ft less 60x40 ft NE generator yard notch and 40x30 ft mechanical well); 63 panels, 73 active piers (field-cut opening S14-O1 on panel S14 leaves 2.50 ft active pier and 1.50 ft leg < 2.0 ft neglected per Criteria 5.4)
  Load Basis                    ASD (0.6W; 0.6D + 0.6W for panel stability), CDS-B36 omega_d = 2.35

DIAPH-MT 1.0 Verification & Convergence:
  VE-1 Benchmark                240 elements / 273 nodes, Y resultant = 20.00 kips, reactions = 10.00 / 10.00 kips, peak unit shear = 185.23 plf, peak chord force = 2.57 kips, peak Y displacement = 0.1669 in (exact match to Criteria 9.8)
  Mesh Convergence (W in W01)   L1 (H=10 ft, 396 el): 47.053 kips; L2 (H=5 ft, 1,584 el): 47.233 kips; L3 (H=2.5 ft, 6,336 el): 47.322 kips -> L2 to L3 change = 0.19% (<= 5.0% limit); all submitted quantities reported at L2

Design Summary & Acceptance Checks (Level L2, ASD):
  Deck Zones (4 types <= 4)     D22-36/4-2 (Z11, Z13, Z22 [4 ft span -> G'=20.47 k/in, cap unchanged 417.0 plf], Z23, Z31), D22-36/4-4 (Z21, Z41, Z42), D22-36/7-4 (Z32, Z33, Z43), D18-36/9-4 (Z12)
  Peak Zone Shear Utilization   91.8% (Z33: 773.5 / 842.6 plf ASD in W08)
  Chords & Collectors           PL12x1 on C-E2; PL3x3/8 on all other 11 lines; peak T/C utilization = 59.0%
  Governing Wall Reactions      S: 32.76 k (W07), E: 20.84 k (W05), N1: 22.53 k (W07), W: 47.23 k (W01), N2: 25.68 k (W08), E2: 47.63 k (W01)
  Diaphragm Deflection          Max X = 0.3749 in, Max Y = 0.5336 in (<= 0.55 in limit); Max pier drift = 0.041 in (<= h/400 = 0.84 in)
  Panel Connections             All 63 panels pass B1 base shear <= 1.40 kip/ft (max E201: 13.86 / 14.00 kips = 99.0%); 199 Type E1 embeds; 8 Type T1 base tie-downs (N201, N202, N204, E201, E202, E203, E204, N112; all remaining panels stable under 0.6D + 0.6W)
  Installed Cost                $214,247.73 (deck $139,428.00 + chords $18,404.73 + E1 embeds $36,815.00 + T1 tie-downs $19,600.00; $95,752.27 below $310,000 cap; $0.00 discrepancy across Cost and component schedules)

End-to-End Verification:
  Independently extracted submission.zip, re-ran DIAPH-MT at L1/L2/L3 from lateral_schedule.xlsx alone, and confirmed agreement within 0.005 plf / 0.0005 kips / 0.00005 in across all 72 ShearWalls, 216 Diaphragm, 144 Chords, 24 Drift, and 3 Convergence rows, plus automated checks on DXF layers/labels, PDF portrait dimensions/content, design_basis.md tables, and constraint_register.xlsx verbatim clauses.