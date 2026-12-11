"""One dataclass per table, with fields named and ordered like the columns in schema.sql.

`Dataset` holds the rows of every table. Its field names are the table names, listed in
an order that respects foreign keys, so the loader can insert them one after the other.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar


@dataclass
class DemoClock:
    """Reference day shared by the interface, model and reports."""

    today: date


@dataclass
class Region:
    """A row of `regions`: a staffing region such as DACH."""

    TABLE: ClassVar[str] = "regions"
    region_code: str
    name: str


@dataclass
class Country:
    """A row of `countries`: a country and the region it belongs to."""

    TABLE: ClassVar[str] = "countries"
    country_code: str
    name: str
    region_code: str


@dataclass
class CalendarDay:
    """A row of `calendar`: one day, flagged as a weekday or not."""

    TABLE: ClassVar[str] = "calendar"
    day: date
    is_weekday: bool


@dataclass
class Holiday:
    """A row of `holidays`: a national public holiday of one country."""

    TABLE: ClassVar[str] = "holidays"
    country_code: str
    day: date
    name: str


@dataclass
class Skill:
    """A row of `skills`: something a person can do or know, in one category."""

    TABLE: ClassVar[str] = "skills"
    skill_id: int
    name: str
    category: str
    description: str


@dataclass
class Person:
    """A row of `people`: someone who can be staffed, with a capacity in FTE."""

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
    """A row of `person_skills`: the level (1 to 3) of a person in a skill."""

    TABLE: ClassVar[str] = "person_skills"
    person_id: int
    skill_id: int
    level: int


@dataclass
class TimeOff:
    """A row of `time_off`: a period of leave of a person, both days included."""

    TABLE: ClassVar[str] = "time_off"
    time_off_id: int
    person_id: int
    start_date: date
    end_date: date


@dataclass
class User:
    """A row of `users`: an application account with one of the three roles."""

    TABLE: ClassVar[str] = "users"
    user_id: int
    full_name: str
    email: str
    role: str


@dataclass
class Customer:
    """A row of `customers`: a customer and the account lead who owns it."""

    TABLE: ClassVar[str] = "customers"
    customer_id: int
    name: str
    industry: str
    country_code: str
    account_lead_id: int


@dataclass
class Contract:
    """A row of `contracts`: signed work for a customer, with a value and dates."""

    TABLE: ClassVar[str] = "contracts"
    contract_id: int
    customer_id: int
    name: str
    value_eur: Decimal
    start_date: date
    end_date: date


@dataclass
class StaffingRequest:
    """A row of `staffing_requests`: what an account lead asked for."""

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
    """A row of `request_lines`: one group of people asked for. None is unknown."""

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
    """A row of `line_skills`: a skill a line requires or would like to have."""

    TABLE: ClassVar[str] = "line_skills"
    line_id: int
    skill_id: int
    required: bool
    min_level: int


@dataclass
class Assignment:
    """A row of `assignments`: one person on one line for a period, at an FTE."""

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
    """The rows of every table, before they are written to the database.

    Field names are the table names, in an order that respects foreign keys: the
    loader inserts them one after the other.
    """

    demo_clock: list[DemoClock] = field(default_factory=list)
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

        The id column is always the first field, and ids are 1, 2, 3... in insertion
        order.

        Args:
            row_type: The dataclass of the table, for example `Person`.
            **columns: The other fields of the row, by name.

        Returns:
            The new row, with its id set.
        """
        rows = getattr(self, row_type.TABLE)
        row = row_type(len(rows) + 1, **columns)
        rows.append(row)
        return row
