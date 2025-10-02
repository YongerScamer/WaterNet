import pandas as pd
from datetime import datetime
from sqlalchemy.orm import Session
from db_app.db import SessionLocal
from db_app.db.models import (
    Measurement,
    Meter,
    Building,
    Heatpoint,
    MeterType,
    RiskOfAnomaly,
    District,
    RecordedAnomaly,
)


def parse_datetime(date_str: str, hour_range: str | None = None) -> datetime:
    try:
        base_date = datetime.strptime(date_str, "%d.%m.%Y").date()
    except ValueError:
        try:
            base_date = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S").date()
        except ValueError:
            raise ValueError(f"Unknown date format: {date_str}")

    if hour_range:
        try:
            start_hour = int(hour_range.split("-")[0])
        except Exception:
            start_hour = 0
    else:
        start_hour = 0
    return datetime.combine(base_date, datetime.min.time()).replace(hour=start_hour)


def insert_odpu_gvs(df: pd.DataFrame, meter_id: int) -> list[Measurement]:
    return [
        Measurement(
            meter_id=meter_id,
            recorded_at=parse_datetime(row["date"], row.get("hour_range")),
            cumulative_value=None,
            period_value=float(row["period_value"]),
            t1=float(row["t1"]) if not pd.isna(row["t1"]) else None,
            t2=float(row["t2"]) if not pd.isna(row["t2"]) else None,
            quality=None,
        )
        for _, row in df.iterrows()
    ]


def insert_xvs_itp(df: pd.DataFrame, meter_id: int) -> list[Measurement]:
    return [
        Measurement(
            meter_id=meter_id,
            recorded_at=parse_datetime(row["date"], row.get("hour_range")),
            cumulative_value=float(row["cumulative_value"]),
            period_value=float(row["period_value"]),
            t1=None,
            t2=None,
            quality=None,
        )
        for _, row in df.iterrows()
    ]


def load_csv_and_insert(path: str, meter_id: int, use_bulk: bool = True):
    df = pd.read_csv(path)
    df = df.rename(
        columns={
            "Дата": "date",
            "Время суток, ч": "hour_range",
            "Потребление накопленным итогом, м3": "cumulative_value",
            "Потребление за период, м3": "period_value",
            "Т1 гвс, оС": "t1",
            "Т2 гвс, оС": "t2",
        }
    )

    with SessionLocal() as session:
        try:
            meter = session.query(Meter).filter_by(meter_id=meter_id).one_or_none()
            if not meter or not meter.meter_type:
                raise ValueError(f"Meter id={meter_id} or its type not found")

            meter_type = meter.meter_type.name.lower()

            if "гвс" in meter_type or "gvs" in meter_type:
                measurements = insert_odpu_gvs(df, meter_id)
            elif "хвс" in meter_type or "xvs" in meter_type:
                measurements = insert_xvs_itp(df, meter_id)
            else:
                raise ValueError(f"No handler for meter type '{meter_type}'")

            if use_bulk:
                session.bulk_save_objects(measurements)
            else:
                session.add_all(measurements)

            session.commit()
            print(f"Data from {path} inserted (meter_id={meter_id}, type={meter_type})")

        except Exception as e:
            session.rollback()
            print(f"Error inserting data: {e}")
            raise


def add_district(name: str, additional_info: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            district = District(district_name=name, additional_info=additional_info)
            session.add(district)
            session.commit()
            session.refresh(district)
            print(f"District added id={district.district_id}, name={name}")
            return district.district_id
        except Exception as e:
            session.rollback()
            print(f"Error adding district: {e}")
            raise


def add_building(address: str, district_id: int | None = None, fias: str | None = None, unom: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            building = Building(address=address, district_id=district_id, fias=fias, unom=unom)
            session.add(building)
            session.commit()
            session.refresh(building)
            print(f"Building added id={building.building_id}, address={address}, district_id={district_id}")
            return building.building_id
        except Exception as e:
            session.rollback()
            print(f"Error adding building: {e}")
            raise


def add_heatpoint(building_id: int, number: int, additional_info: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            hp = Heatpoint(building_id=building_id, number=number, additional_info=additional_info)
            session.add(hp)
            session.commit()
            session.refresh(hp)
            print(f"Heatpoint added id={hp.heatpoint_id}, building_id={building_id}")
            return hp.heatpoint_id
        except Exception as e:
            session.rollback()
            print(f"Error adding heatpoint: {e}")
            raise


def add_meter_type(name: str, additional_info: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            mt = MeterType(name=name, additional_info=additional_info)
            session.add(mt)
            session.commit()
            session.refresh(mt)
            print(f"Meter type added id={mt.meter_type_id}, name={name}")
            return mt.meter_type_id
        except Exception as e:
            session.rollback()
            print(f"Error adding meter type: {e}")
            raise


def add_meter(
    meter_type_id: int,
    heatpoint_id: int,
    building_id: int,
    serial_number: str,
    channel: str | None = None,
    installed: datetime | None = None,
    removed: datetime | None = None,
) -> int:
    with SessionLocal() as session:
        try:
            meter = Meter(
                meter_type_id=meter_type_id,
                heatpoint_id=heatpoint_id,
                building_id=building_id,
                serial_number=serial_number,
                channel=channel,
                installed_at=installed or datetime.now(),
                removed_at=removed,
            )
            session.add(meter)
            session.commit()
            session.refresh(meter)
            print(f"Meter added id={meter.meter_id}, serial={serial_number}, type_id={meter_type_id}")
            return meter.meter_id
        except Exception as e:
            session.rollback()
            print(f"Error adding meter: {e}")
            raise


def add_risk_of_anomaly(meter_id: int, recorded_at: datetime, probability: float) -> int:
    with SessionLocal() as session:
        try:
            risk = RiskOfAnomaly(meter_id=meter_id, recorded_at=recorded_at, probability=probability)
            session.add(risk)
            session.commit()
            session.refresh(risk)
            print(f"Risk of anomaly added id={risk.risk_id}, meter_id={meter_id}, probability={probability}")
            return risk.risk_id
        except Exception as e:
            session.rollback()
            print(f"Error adding risk of anomaly: {e}")
            raise


def add_recorded_anomaly(meter_id: int, recorded_at: datetime, comment: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            anomaly = RecordedAnomaly(meter_id=meter_id, recorded_at=recorded_at, comment=comment)
            session.add(anomaly)
            session.commit()
            session.refresh(anomaly)
            print(f"Recorded anomaly added id={anomaly.recorded_anomaly_id}, meter_id={meter_id}")
            return anomaly.recorded_anomaly_id
        except Exception as e:
            session.rollback()
            print(f"Error adding recorded anomaly: {e}")
            raise


def approve_risk_and_record_anomaly(risk_id: int, comment: str | None = None) -> int:
    with SessionLocal() as session:
        try:
            risk = session.get(RiskOfAnomaly, risk_id)
            if not risk:
                raise ValueError(f"Risk of anomaly id={risk_id} not found")

            risk.is_confirmed = True
            anomaly = RecordedAnomaly(
                meter_id=risk.meter_id,
                recorded_at=risk.recorded_at,
                comment=comment,
            )

            session.add(anomaly)
            session.commit()
            session.refresh(anomaly)

            print(f"Risk id={risk_id} confirmed, anomaly id={anomaly.recorded_anomaly_id} added")
            return anomaly.recorded_anomaly_id
        except Exception as e:
            session.rollback()
            print(f"Error confirming risk and adding anomaly: {e}")
            raise