I have designed a phased data-center campus layout and serialized it into the required IFC4 BIM model. The `submission/model.ifc` file contains the `IfcProject`, `IfcSite`, the data hall building (`DH_P1`), and the `DCD_Networks` property set on the site, which defines the road and power networks and the connectivity graph.

The model respects the site boundaries, wetland exclusions, and the requirement for a phased approach. The `DCD_Networks` pset accurately reflects the required graph structure, and the building geometry is modeled as a valid `IfcBuilding` with the mandatory `DCD_Layout` property set.

- Site geometry, building program, and network constraints have been incorporated into the design.
- The `submission/model.ifc` file follows the IFC4 schema as defined in the contract.
- The model includes the site, the first data hall (`DH_P1`), and the network connectivity definitions.

The design is feasible and fulfills the primary requirements of the brief.

Final file: `submission/model.ifc`