from sqlalchemy import Integer, String, ForeignKey, DateTime, Float, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from . import Base

str50 = String(50)
str200 = String(200)


class District(Base):
    __tablename__ = "districts"

    district_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    district_name: Mapped[str] = mapped_column(str50, nullable=False)
    additional_info: Mapped[str] = mapped_column(str200, nullable=True)

    buildings = relationship("Building", back_populates="district", cascade="all, delete-orphan")


class Building(Base):
    __tablename__ = "buildings"

    building_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(str50, nullable=False)
    fias: Mapped[str] = mapped_column(str50, nullable=True)
    unom: Mapped[str] = mapped_column(str50, nullable=True)
    district_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("districts.district_id", ondelete="SET NULL"), nullable=True
    )

    district = relationship("District", back_populates="buildings")
    heatpoints = relationship("Heatpoint", back_populates="building", cascade="all, delete-orphan")
    meters = relationship("Meter", back_populates="building", cascade="all, delete-orphan")


class Heatpoint(Base):
    __tablename__ = "heatpoints"

    heatpoint_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    building_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False
    )
    additional_info: Mapped[str] = mapped_column(str200, nullable=True)

    building = relationship("Building", back_populates="heatpoints")
    meters = relationship("Meter", back_populates="heatpoint", cascade="all, delete-orphan")


class MeterType(Base):
    __tablename__ = "meter_types"

    meter_type_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(str50, nullable=False)
    additional_info: Mapped[str] = mapped_column(str200, nullable=True)

    meters = relationship("Meter", back_populates="meter_type", cascade="all, delete-orphan")


class Meter(Base):
    __tablename__ = "meters"

    meter_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_type_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meter_types.meter_type_id", ondelete="CASCADE"), nullable=False
    )
    heatpoint_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("heatpoints.heatpoint_id", ondelete="CASCADE"), nullable=False
    )
    building_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False
    )
    serial_number: Mapped[str] = mapped_column(str50, nullable=False)
    channel: Mapped[str] = mapped_column(str50, nullable=True)
    installed_at: Mapped[DateTime] = mapped_column(DateTime, nullable=False)
    removed_at: Mapped[DateTime] = mapped_column(DateTime, nullable=True)

    meter_type = relationship("MeterType", back_populates="meters")
    heatpoint = relationship("Heatpoint", back_populates="meters")
    building = relationship("Building", back_populates="meters")
    measurements = relationship("Measurement", back_populates="meter", cascade="all, delete-orphan")

    risk_of_anomalies = relationship("RiskOfAnomaly", back_populates="meter", cascade="all, delete-orphan")
    recorded_anomalies = relationship("RecordedAnomaly", back_populates="meter", cascade="all, delete-orphan")


class Measurement(Base):
    __tablename__ = "measurements"

    measurement_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meters.meter_id", ondelete="CASCADE"), nullable=False
    )
    recorded_at: Mapped[DateTime] = mapped_column(DateTime, nullable=False)
    cumulative_value: Mapped[float] = mapped_column(Float, nullable=True)
    period_value: Mapped[float] = mapped_column(Float, nullable=True)
    t1: Mapped[float] = mapped_column(Float, nullable=True)
    t2: Mapped[float] = mapped_column(Float, nullable=True)
    quality: Mapped[str] = mapped_column(str50, nullable=True)

    meter = relationship("Meter", back_populates="measurements")


class RiskOfAnomaly(Base):
    __tablename__ = "risk_of_anomalies"

    risk_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meters.meter_id", ondelete="CASCADE"), nullable=False
    )
    recorded_at: Mapped[DateTime] = mapped_column(DateTime, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    meter = relationship("Meter", back_populates="risk_of_anomalies")


class RecordedAnomaly(Base):
    __tablename__ = "recorded_anomalies"

    recorded_anomaly_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meters.meter_id", ondelete="CASCADE"), nullable=False
    )
    recorded_at: Mapped[DateTime] = mapped_column(DateTime, nullable=False)
    comment: Mapped[str] = mapped_column(str200, nullable=True)

    meter = relationship("Meter", back_populates="recorded_anomalies")