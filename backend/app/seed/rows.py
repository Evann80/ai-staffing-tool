"""One dataclass per table, with fields named and ordered like the columns in schema.sql.

`Dataset` holds the rows of every table. Its field names are the table names, listed in
an order that respects foreign keys, so the loader can insert them one after the other.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar


@dataclass
class Region:
    TABLE: ClassVar[str] = "regions"
    region_code: str
    name: str


@dataclass
class Country:
    TABLE: ClassVar[str] = "countries"
    country_code: str
    name: str
    region_code: str


@dataclass
class CalendarDay:
    TABLE: ClassVar[str] = "calendar"
    day: date
    is_weekday: bool


@dataclass
class Holiday:
    TABLE: ClassVar[str] = "holidays"
    country_code: str
    day: date
    name: str


@dataclass
class Skill:
    TABLE: ClassVar[str] = "skills"
    skill_id: int
    name: str
    category: str
    description: str


@dataclass
class Person:
    TABLE: ClassVar[str] = "people"
    person_id: int
    full_name: str
    job_title: str
    seniority: str
    country_code: str
    city: str
    capacity_fte: Decimal
    bio: str


@dataclass
class PersonSkill:
    TABLE: ClassVar[str] = "person_skills"
    person_id: int
    skill_id: int
    level: int


@dataclass
class TimeOff:
    TABLE: ClassVar[str] = "time_off"
    time_off_id: int
    person_id: int
    start_date: date
    end_date: date


@dataclass
class User:
    TABLE: ClassVar[str] = "users"
    user_id: int
    full_name: str
    email: str
    role: str


@dataclass
class Customer:
    TABLE: ClassVar[str] = "customers"
    customer_id: int
    name: str
    industry: str
    country_code: str
    account_lead_id: int


@dataclass
class Contract:
    TABLE: ClassVar[str] = "contracts"
    contract_id: int
    customer_id: int
    name: str
    value_eur: Decimal
    start_date: date
    end_date: date


@dataclass
class StaffingRequest:
    TABLE: ClassVar[str] = "staffing_requests"
    request_id: int
    customer_id: int
    contract_id: int | None
    engagement_type: str
    requested_by: int
    title: str
    raw_text: str
    status: str
    created_at: datetime


@dataclass
class RequestLine:
    TABLE: ClassVar[str] = "request_lines"
    line_id: int
    request_id: int
    label: str
    headcount: int | None
    fte: Decimal | None
    start_date: date | None
    end_date: date | None
    region_code: str | None
    remote_ok: bool


@dataclass
class LineSkill:
    TABLE: ClassVar[str] = "line_skills"
    line_id: int
    skill_id: int
    required: bool
    min_level: int


@dataclass
class Assignment:
    TABLE: ClassVar[str] = "assignments"
    assignment_id: int
    line_id: int
    person_id: int
    start_date: date
    end_date: date
    fte: Decimal
    status: str


@dataclass
class Dataset:
    regions: list[Region] = field(default_factory=list)
    countries: list[Country] = field(default_factory=list)
    calendar: list[CalendarDay] = field(default_factory=list)
    holidays: list[Holiday] = field(default_factory=list)
    skills: list[Skill] = field(default_factory=list)
    people: list[Person] = field(default_factory=list)
    person_skills: list[PersonSkill] = field(default_factory=list)
    time_off: list[TimeOff] = field(default_factory=list)
    users: list[User] = field(default_factory=list)
    customers: list[Customer] = field(default_factory=list)
    contracts: list[Contract] = field(default_factory=list)
    staffing_requests: list[StaffingRequest] = field(default_factory=list)
    request_lines: list[RequestLine] = field(default_factory=list)
    line_skills: list[LineSkill] = field(default_factory=list)
    assignments: list[Assignment] = field(default_factory=list)

    def add[Row](self, row_type: type[Row], **columns) -> Row:
        """Append a row to a table that has an id column, giving it the next id.

        The id column is always the first field, and ids are 1, 2, 3... in insertion order.
        """
        rows = getattr(self, row_type.TABLE)
        row = row_type(len(rows) + 1, **columns)
        rows.append(row)
        return row
