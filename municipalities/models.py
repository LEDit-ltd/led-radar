"""Database schema (SQLAlchemy 2, portable between SQLite and PostgreSQL)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

DEPARTMENT_TYPES = ("PROTOCOL", "PROCUREMENT", "TECHNICAL_SERVICES", "SPORTS", "SPORTS_FACILITIES",
                    "DEPUTY_MAYOR_SPORTS", "MAYOR_OFFICE", "FINANCIAL_SERVICES", "ADMINISTRATION", "EDUCATION",
                    "CULTURE_AND_SPORTS", "GENERAL", "OTHER", "UNKNOWN")
PRIORITY_TYPES = ("PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES")
PROCUREMENT_STAGES = ("BUDGET_APPROVAL", "INVITATION", "TENDER_NOTICE", "AWARD", "CONTRACT")  # in this order
VERIFICATION_STATUSES = ("DISCOVERED", "SYNTAX_VALID", "DOMAIN_VALID", "OFFICIAL_SOURCE_CONFIRMED",
                         "MANUALLY_VERIFIED", "NEEDS_REVIEW", "INVALID", "STALE", "SUPPRESSED")


def now() -> datetime:
    """UTC, without tzinfo: SQLite does not keep it."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _in(col: str, values) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Stamps:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Municipality(Stamps, Base):
    __tablename__ = "municipalities"
    id: Mapped[int] = mapped_column(primary_key=True)
    official_code: Mapped[str | None] = mapped_column(String(10), unique=True)  # ELSTAT, e.g. "4705"
    name_el: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), index=True)
    afm: Mapped[str | None] = mapped_column(String(9), unique=True)  # text: leading zeros matter
    diavgeia_uid: Mapped[str | None] = mapped_column(String(30), unique=True)
    kimdis_key: Mapped[str | None] = mapped_column(String(30), unique=True)
    region: Mapped[str | None] = mapped_column(String(100), index=True)
    regional_unit: Mapped[str | None] = mapped_column(String(100))
    postal_address: Mapped[str | None] = mapped_column(String(300))
    postal_code: Mapped[str | None] = mapped_column(String(5))
    website: Mapped[str | None] = mapped_column(String(300))
    general_email: Mapped[str | None] = mapped_column(String(254))
    general_phone: Mapped[str | None] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    discovery_status: Mapped[str] = mapped_column(String(20), default="NOT_STARTED", index=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime)

    departments: Mapped[list["Department"]] = relationship(back_populates="municipality", cascade="all, delete-orphan")
    contacts: Mapped[list["Contact"]] = relationship(back_populates="municipality", cascade="all, delete-orphan")
    aliases: Mapped[list["MunicipalityAlias"]] = relationship(cascade="all, delete-orphan")
    registry_sources: Mapped[list["RegistrySource"]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("normalized_name", "regional_unit", name="uq_municipality_name_unit"),
                      CheckConstraint("afm IS NULL OR length(afm) = 9", name="ck_municipality_afm"))


class RegistrySource(Base):
    """Provenance of every registry value. A row with source MANUAL locks that field against imports."""
    __tablename__ = "registry_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(40))
    value: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("municipality_id", "field", "source", name="uq_registry_source"),)


class Department(Stamps, Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    department_type: Mapped[str] = mapped_column(String(30))
    department_name_el: Mapped[str | None] = mapped_column(String(300))
    department_name_en: Mapped[str | None] = mapped_column(String(300))
    website_url: Mapped[str | None] = mapped_column(Text)
    municipality: Mapped[Municipality] = relationship(back_populates="departments")
    __table_args__ = (UniqueConstraint("municipality_id", "department_type", name="uq_department_type"),
                      CheckConstraint(_in("department_type", DEPARTMENT_TYPES), name="ck_department_type"))


class Contact(Stamps, Base):
    """One row per inbox and municipality, however many departments share it (see ContactDepartment)."""
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    contact_name: Mapped[str | None] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    normalized_email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(50))
    normalized_phone: Mapped[str | None] = mapped_column(String(20), index=True)
    contact_type: Mapped[str] = mapped_column(String(20), default="UNKNOWN")
    verification_status: Mapped[str] = mapped_column(String(30), default="DISCOVERED", index=True)
    confidence_score: Mapped[int] = mapped_column(Integer, default=0)
    manually_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    do_not_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    municipality: Mapped[Municipality] = relationship(back_populates="contacts")
    department: Mapped[Department | None] = relationship()
    sources: Mapped[list["ContactSource"]] = relationship(back_populates="contact", cascade="all, delete-orphan")
    department_links: Mapped[list["ContactDepartment"]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("municipality_id", "normalized_email", name="uq_contact_email"),
        Index("uq_contact_phone_only", "municipality_id", "normalized_phone", unique=True,
              sqlite_where=text("normalized_email IS NULL"), postgresql_where=text("normalized_email IS NULL")),
        CheckConstraint("normalized_email IS NOT NULL OR normalized_phone IS NOT NULL", name="ck_contact_channel"),
        CheckConstraint("confidence_score BETWEEN 0 AND 100", name="ck_contact_score"),
        CheckConstraint(_in("verification_status", VERIFICATION_STATUSES), name="ck_contact_status"))


class ContactDepartment(Base):
    """Departments served by a contact, with the evidence for each classification."""
    __tablename__ = "contact_departments"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True)
    evidence_level: Mapped[str] = mapped_column(String(10))  # line / near / heading / page / email / registry
    evidence_text: Mapped[str | None] = mapped_column(Text)
    department: Mapped[Department] = relationship()


class ContactSource(Base):
    __tablename__ = "contact_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    source_url: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20))  # HTML / PDF / KIMDIS / REGISTRY
    source_title: Mapped[str | None] = mapped_column(String(300))
    evidence_text: Mapped[str | None] = mapped_column(Text)
    extracted_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    source_publication_date: Mapped[datetime | None] = mapped_column(DateTime)
    contact: Mapped[Contact] = relationship(back_populates="sources")
    __table_args__ = (UniqueConstraint("contact_id", "source_url", name="uq_contact_source"),)


class DiscoveryRun(Base):
    __tablename__ = "discovery_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")  # RUNNING/COMPLETED/PARTIAL/FAILED/INTERRUPTED
    pages_scanned: Mapped[int] = mapped_column(Integer, default=0)
    contacts_found: Mapped[int] = mapped_column(Integer, default=0)
    contacts_updated: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    error_details: Mapped[str | None] = mapped_column(Text)  # JSON list of {url, error}


class MunicipalityAlias(Base):
    __tablename__ = "municipality_aliases"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(200), index=True)  # normalized
    source: Mapped[str] = mapped_column(String(40))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("municipality_id", "alias", "source", name="uq_alias"),)


class ProcurementLink(Base):
    __tablename__ = "municipality_procurement_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # ΚΗΜΔΗΣ / TED / ΔΙΑΥΓΕΙΑ
    external_reference: Mapped[str] = mapped_column(String(60))
    external_record_key: Mapped[str] = mapped_column(String(120))
    match_method: Mapped[str] = mapped_column(String(20))
    confidence_score: Mapped[int] = mapped_column(Integer)
    review_status: Mapped[str] = mapped_column(String(20), default="NEEDS_REVIEW")  # CONFIRMED/NEEDS_REVIEW/REJECTED
    stage: Mapped[str] = mapped_column(String(20), default="TENDER_NOTICE")  # see PROCUREMENT_STAGES
    procurement_group: Mapped[str | None] = mapped_column(String(120), index=True)  # same purchase, all stages
    event_date: Mapped[str | None] = mapped_column(String(10))
    title: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Float)  # without VAT when the source says so
    supplier: Mapped[str | None] = mapped_column(Text)   # contractor; information only, never an identifier
    url: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("municipality_id", "external_record_key", name="uq_procurement_link"),
                      CheckConstraint(_in("stage", PROCUREMENT_STAGES), name="ck_procurement_stage"))


class Suppression(Base):
    __tablename__ = "suppressions"
    id: Mapped[int] = mapped_column(primary_key=True)
    normalized_email: Mapped[str] = mapped_column(String(254), unique=True)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
