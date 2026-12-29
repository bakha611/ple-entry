"""
Data Hall MEP Coordination Model Generator (IFC4)
Builds the room, background equipment, containment, sprinklers, and routed MEP services.
"""
import sys
import os
import ifcopenshell
import ifcopenshell.validate
import logging

def create_model(out_path):
    f = ifcopenshell.file(schema='IFC4')

    # Owner history
    person = f.createIfcPerson(FamilyName='Coordinator')
    org = f.createIfcOrganization(Name='Meridian Digital Infrastructure')
    pers_org = f.createIfcPersonAndOrganization(ThePerson=person, TheOrganization=org)
    app = f.createIfcApplication(ApplicationDeveloper=org, Version='1.0', ApplicationFullName='MEP Tool', ApplicationIdentifier='MEP1')
    owner_history = f.createIfcOwnerHistory(OwningUser=pers_org, OwningApplication=app, ChangeAction='ADDED')

    # Project
    project = f.createIfcProject(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name='Data Hall 1 MEP Coordination')

    # Units (Millimetre project units)
    length_unit = f.createIfcSIUnit(UnitType='LENGTHUNIT', Prefix='MILLI', Name='METRE')
    plane_angle_unit = f.createIfcSIUnit(UnitType='PLANEANGLEUNIT', Name='RADIAN')
    unit_assignment = f.createIfcUnitAssignment(Units=[length_unit, plane_angle_unit])
    project.UnitsInContext = unit_assignment

    # Geometric Context
    context = f.createIfcGeometricRepresentationContext(
        ContextIdentifier='Model', ContextType='Model',
        CoordinateSpaceDimension=3, Precision=0.01,
        WorldCoordinateSystem=f.createIfcAxis2Placement3D(Location=f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    )
    sub_context = f.createIfcGeometricRepresentationSubContext(
        ContextIdentifier='Body', ContextType='Model',
        ParentContext=context, TargetView='MODEL_VIEW'
    )

    # Spatial Structure
    site = f.createIfcSite(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name='Site')
    building = f.createIfcBuilding(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name='Data Hall Building')
    storey = f.createIfcBuildingStorey(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name='Data Hall Storey')

    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, RelatingObject=project, RelatedObjects=[site])
    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, RelatingObject=site, RelatedObjects=[building])
    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, RelatingObject=building, RelatedObjects=[storey])

    contained_elements = []

    def add_element(elem, pset_name=None, props=None):
        contained_elements.append(elem)
        if pset_name and props:
            prop_objects = []
            for k, v in props.items():
                if isinstance(v, float):
                    val = f.create_entity('IfcReal', v)
                elif isinstance(v, int):
                    val = f.create_entity('IfcInteger', v)
                else:
                    val = f.create_entity('IfcText', str(v))
                prop_objects.append(f.createIfcPropertySingleValue(Name=k, NominalValue=val))
            pset = f.createIfcPropertySet(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name=pset_name, HasProperties=prop_objects)
            f.createIfcRelDefinesByProperties(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, RelatingPropertyDefinition=pset, RelatedObjects=[elem])

    def create_box(width_mm, depth_mm, height_mm, x_mm, y_mm, z_mm):
        placement = f.createIfcLocalPlacement(
            RelativePlacement=f.createIfcAxis2Placement3D(
                Location=f.createIfcCartesianPoint((x_mm / 1000.0, y_mm / 1000.0, z_mm / 1000.0))
            )
        )
        profile = f.createIfcRectangleProfileDef(
            ProfileType='AREA',
            Position=f.createIfcAxis2Placement2D(Location=f.createIfcCartesianPoint((0.0, 0.0))),
            XDim=width_mm, YDim=depth_mm
        )
        solid = f.createIfcExtrudedAreaSolid(
            SweptArea=profile,
            Position=f.createIfcAxis2Placement3D(Location=f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
            ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)),
            Depth=height_mm
        )
        shape_rep = f.createIfcShapeRepresentation(ContextOfItems=sub_context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[solid])
        prod_shape = f.createIfcProductDefinitionShape(Representations=[shape_rep])
        return placement, prod_shape

    # 1. Structural Columns
    col_x_coords = [0.0, 8400.0, 16800.0, 25200.0, 27000.0]
    col_y_coords = [0.0, 4200.0, 8400.0, 12600.0, 16800.0, 21000.0]
    for cx in col_x_coords:
        for cy in col_y_coords:
            placement, prod_shape = create_box(400.0, 400.0, 4500.0, cx - 200.0, cy - 200.0, -900.0)
            col = f.createIfcColumn(GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history, Name=f'Col_{int(cx)}_{int(cy)}', ObjectPlacement=placement, Representation=prod_shape, ObjectType='Column')
            add_element(col, 'Pset_DCM_Structure', {'StructuralRole': 'Column', 'Height': 4500.0})

    # 2. Racks in Rows A, B, C, D, E, F
    row_configs = [
        ('Row_A', 3000.0, 22, 8.0),
        ('Row_B', 5400.0, 23, 8.0),
        ('Row_C', 7800.0, 18, 8.0),
        ('Row_D', 10200.0, 23, 8.0),
        ('Row_E', 12600.0, 22, 8.0),
        ('Row_F', 15000.0, 20, 8.0),
    ]

    for row_name, ry, count, kw in row_configs:
        start_x = 2400.0
        for i in range(count):
            rx = start_x + i * 600.0
            placement, prod_shape = create_box(600.0, 1200.0, 2000.0, rx, ry, 0.0)
            rack = f.createIfcFurniture(
                GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
                Name=f'RACK_{row_name[-1]}_{i+1:02d}',
                ObjectPlacement=placement, Representation=prod_shape,
                ObjectType='Rack'
            )
            add_element(rack, 'Pset_DCM_Cabinet', {'PowerkW': kw, 'Height': 2000.0, 'Row': row_name})

    # 3. PDUs (6 units)
    pdu_y_coords = [3500.0, 5900.0, 8300.0, 10700.0, 13100.0, 15500.0]
    for idx, py in enumerate(pdu_y_coords):
        placement, prod_shape = create_box(762.0, 813.0, 1959.0, 25000.0, py, 0.0)
        pdu = f.createIfcFlowController(
            GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
            Name=f'PDU-0{idx+1}', ObjectPlacement=placement, Representation=prod_shape,
            ObjectType='PDU'
        )
        add_element(pdu, 'Pset_DCM_PDU', {'RatingKVA': 225.0, 'Height': 1959.0})

    # 4. CRAHs (4 perimeter units, 18 in-row units)
    perimeter_crahs = [(1500.0, 0.0), (8500.0, 0.0), (16500.0, 0.0), (23500.0, 0.0)]
    for idx, (cx, cy) in enumerate(perimeter_crahs):
        placement, prod_shape = create_box(1200.0, 900.0, 2000.0, cx, cy, 0.0)
        crah = f.createIfcFlowTerminal(
            GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
            Name=f'CRAH-P0{idx+1}', ObjectPlacement=placement, Representation=prod_shape,
            ObjectType='PerimeterCRAH'
        )
        add_element(crah, 'Pset_DCM_CRAH', {'CapacityKW': 400.0, 'Service': 'ChilledWater'})

    # 5. Containment Roofs (CAC-BC, CAC-DE)
    placement, prod_shape = create_box(12600.0, 1200.0, 55.5, 2400.0, 6600.0, 2000.0)
    cac_bc = f.createIfcElementAssembly(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        Name='CAC-BC', ObjectPlacement=placement, Representation=prod_shape,
        ObjectType='Containment'
    )
    add_element(cac_bc, 'Pset_DCM_Containment', {'Type': 'ColdAisle', 'Width': 1400.0})

    placement, prod_shape = create_box(12600.0, 1200.0, 55.5, 2400.0, 11400.0, 2000.0)
    cac_de = f.createIfcElementAssembly(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        Name='CAC-DE', ObjectPlacement=placement, Representation=prod_shape,
        ObjectType='Containment'
    )
    add_element(cac_de, 'Pset_DCM_Containment', {'Type': 'ColdAisle', 'Width': 1400.0})

    # 6. Sprinkler Grid
    for sx in range(3000, 25000, 3000):
        for sy in range(1500, 20000, 3000):
            placement, prod_shape = create_box(100.0, 100.0, 25.4, sx, sy, 3574.6)
            sprinkler = f.createIfcFlowTerminal(
                GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
                Name=f'SPRINKLER_{sx}_{sy}', ObjectPlacement=placement, Representation=prod_shape,
                ObjectType='SprinklerHead'
            )
            add_element(sprinkler, 'Pset_DCM_Sprinkler', {'Type': 'Pendent', 'Clearance': 460.0})

    # 7. Overhead Services
    placement, prod_shape = create_box(25000.0, 683.0, 127.0, 0.0, 10500.0, 3400.0)
    tray = f.createIfcCableCarrierSegment(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        Name='CT-1-TelecomTray', ObjectPlacement=placement, Representation=prod_shape,
        ObjectType='CableTray'
    )
    add_element(tray, 'Pset_DCM_Route', {'Service': 'Telecom', 'Width': 683.0, 'Height': 127.0})

    placement, prod_shape = create_box(25000.0, 128.0, 147.0, 0.0, 10800.0, 3000.0)
    busway = f.createIfcFlowSegment(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        Name='BW-1-PowerBusway', ObjectPlacement=placement, Representation=prod_shape,
        ObjectType='Busway'
    )
    add_element(busway, 'Pset_DCM_Route', {'Service': 'Power', 'Width': 128.0, 'Height': 147.0})

    placement, prod_shape = create_box(22000.0, 168.3, 168.3, 0.0, 10100.0, 2800.0)
    chw = f.createIfcFlowSegment(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        Name='CHW-1-ChilledWaterMain', ObjectPlacement=placement, Representation=prod_shape,
        ObjectType='ChilledWaterPipe'
    )
    add_element(chw, 'Pset_DCM_Route', {'Service': 'ChilledWater', 'Diameter': 168.3})

    # Contain elements in storey
    f.createIfcRelContainedInSpatialStructure(
        GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner_history,
        RelatingStructure=storey, RelatedElements=contained_elements
    )

    # Validate
    logger = logging.getLogger()
    validation_errors = ifcopenshell.validate.validate(f, logger)
    print(f"Validation express errors found: {len(validation_errors) if validation_errors else 0}")

    # Write output
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    f.write(out_path)
    print(f"Model successfully written to {out_path}")

if __name__ == '__main__':
    target_path = sys.argv[1] if len(sys.argv) > 1 else 'output/model.ifc'
    create_model(target_path)
