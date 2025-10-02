from datetime import datetime
import os
from sqlalchemy import func
from db_app.db import SessionLocal
from db_app.db.models import Measurement
from db_app.queries.queries import (
    add_building,
    add_heatpoint,
    add_meter_type,
    add_meter,
    load_csv_and_insert,
    add_district,
    add_risk_of_anomaly,
)


def main():
    print("=== Start loading data into DB ===")
    
    district_central = add_district("Central")
    district_north = add_district("North", "Additional info")

    building_id = add_building(
        address="Moscow, Test Street, 1",
        district_id=district_central
    )
    heatpoint_id = add_heatpoint(building_id=building_id, number=1)

    mt_odpu_gvs = add_meter_type(name="ODPU GVS")
    mt_xvs_itp = add_meter_type(name="XVS ITP")

    meter_id_gvs = add_meter(
        meter_type_id=mt_odpu_gvs,
        heatpoint_id=heatpoint_id,
        building_id=building_id,
        serial_number="GVS-001",
        installed=datetime(2025, 1, 1),
    )
    meter_id_xvs = add_meter(
        meter_type_id=mt_xvs_itp,
        heatpoint_id=heatpoint_id,
        building_id=building_id,
        serial_number="XVS-001",
        installed=datetime(2025, 1, 1),
    )

    BASE_DIR = os.path.dirname(__file__)
    load_csv_and_insert(os.path.join(BASE_DIR, "queries", "odpu_gvs.csv"), meter_id=meter_id_gvs)
    load_csv_and_insert(os.path.join(BASE_DIR, "queries", "xvs_itp.csv"), meter_id=meter_id_xvs)

    add_risk_of_anomaly(meter_id=meter_id_gvs, recorded_at="03.05.2025", probability=0.89)

    with SessionLocal() as session:
        total = session.query(func.count(Measurement.measurement_id)).scalar()
        print(f"Total measurements in DB: {total}")

    print("=== Data load completed ===")


if __name__ == "__main__":
    main()
