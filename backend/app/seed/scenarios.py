"""Hand-written scenarios planted on top of the generated data.

Each `plant_*` function sets up one situation the tool must handle well. Dates are
computed from `today`, so the scenarios stay in the right place whenever the data is
generated. Planted people are added after the generated lines are staffed, so their
bookings are exactly the ones written here.
"""

from datetime import date, timedelta
from decimal import Decimal

from app.seed import reference as ref
from app.seed.dates import at_ten, monday_on_or_after, month_start
from app.seed.reference import FORECASTING, FULL_TIME, HALF_TIME, ONE_HOUR
from app.seed.rows import (
    Assignment,
    Contract,
    Customer,
    Dataset,
    LineSkill,
    Person,
    PersonSkill,
    RequestLine,
    StaffingRequest,
    TimeOff,
)

ENGINEER = "Forward Deployed ML Engineer"


def plant_scenarios(data: Dataset, today: date) -> None:
    """Add every hand-written scenario to the dataset.

    Args:
        data: The dataset, with the generated layer already in it.
        today: The day the data is built for. Every scenario is dated from it.
    """
    programme = add_background_programme(data, today)
    plant_time_series_request(data, today, programme)
    plant_one_hour_workshop(data, today)
    plant_incomplete_request(data, today)
    plant_region_under_pressure(data, today)
    plant_change_of_plan_conflict(data, today, programme)


def forecast_period(today: date) -> tuple[date, date]:
    """Return the period of the time series request: 1 March to 30 April.

    Args:
        today: The day the data is built for.

    Returns:
        1 March and 30 April of this year when 1 March is still ahead, of next
        year otherwise.
    """
    year = today.year if today < date(today.year, 3, 1) else today.year + 1
    return date(year, 3, 1), date(year, 4, 30)


# Scenarios ------------------------------------------------------------------------------


def plant_time_series_request(data: Dataset, today: date, programme: StaffingRequest) -> None:
    """Set the stage for the time series request of the README walkthrough.

    That request asks for two people on time series analysis from 1 March to
    30 April, plus part-time help to scope the work beforehand. It is not seeded:
    the account lead types it. What is planted is the customer, its contract and
    the people who could answer it.

    Forecasting is rare: only the nine people added here have it. The strongest
    specialist in the customer's region is busy for the first three weeks, so no
    single answer is perfect and the tool has to offer partial coverage.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.
        programme: The background programme used to keep some of them busy.
    """
    start, end = forecast_period(today)
    customer = add_customer(data, "Orvane Energy", "Energy and utilities", "FR", "Claire Vasseur")
    data.add(
        Contract,
        customer_id=customer.customer_id,
        name="Load forecasting pilot",
        value_eur=Decimal(180_000),
        start_date=start,
        end_date=end,
    )
    far_end = end + timedelta(days=90)

    # In the customer's region.
    ines = add_person(
        data,
        "Inès Marchetti",
        ENGINEER,
        "senior",
        "FR",
        "Paris",
        "Senior Forward Deployed ML Engineer based in Paris, 9 years of experience. "
        "Built demand and load forecasting systems for two grid operators.",
        {
            FORECASTING: 3,
            "Classical machine learning": 3,
            "Energy and utilities": 2,
            "Python backend": 2,
            "French": 3,
        },
    )
    # Busy full time for the first three weeks of the period, free afterwards.
    keep_busy(
        data,
        programme,
        ines,
        "Paris modelling",
        FORECASTING,
        start - timedelta(days=120),
        start + timedelta(days=18),
        FULL_TIME,
    )

    # Free for the whole period, but less senior.
    add_person(
        data,
        "Bastien Leroux",
        ENGINEER,
        "mid",
        "FR",
        "Lyon",
        "Mid Forward Deployed ML Engineer based in Lyon, 4 years of experience. "
        "Worked on sales forecasting for a retailer and on the data pipelines behind it.",
        {FORECASTING: 2, "Classical machine learning": 2, "Data engineering": 2, "French": 3},
    )

    helene = add_person(
        data,
        "Hélène Carpentier",
        "Forward Deployed AI Engineer, Technical Lead",
        "principal",
        "FR",
        "Paris",
        "Principal Technical Lead based in Paris, 15 years of experience. "
        "Led forecasting and optimisation programmes for energy companies.",
        {
            FORECASTING: 3,
            "Energy and utilities": 3,
            "Project management": 2,
            "Solution architecture": 2,
            "French": 3,
        },
    )
    # Half of her time is taken for the whole period: she can only join part time.
    keep_busy(
        data,
        programme,
        helene,
        "Programme technical lead",
        "Project management",
        start - timedelta(days=120),
        far_end,
        HALF_TIME,
    )

    karim = add_person(
        data,
        "Karim Haddad",
        ENGINEER,
        "mid",
        "FR",
        "Paris",
        "Mid Forward Deployed ML Engineer based in Paris, 5 years of experience. "
        "Put anomaly detection models into production for an industrial customer.",
        {FORECASTING: 2, "MLOps": 2, "Python backend": 2, "French": 3},
    )
    # On leave for two weeks in the middle of April.
    data.add(
        TimeOff,
        person_id=karim.person_id,
        start_date=start + timedelta(days=42),
        end_date=start + timedelta(days=53),
    )

    # In other regions.
    # Free, but based in another region.
    add_person(
        data,
        "Jonas Reinhardt",
        ENGINEER,
        "senior",
        "DE",
        "Munich",
        "Senior Forward Deployed ML Engineer based in Munich, 8 years of experience. "
        "Built predictive maintenance models on sensor data for car plants.",
        {FORECASTING: 3, "Manufacturing": 2, "Classical machine learning": 2, "German": 3},
    )

    priya = add_person(
        data,
        "Priya Raman",
        ENGINEER,
        "senior",
        "GB",
        "London",
        "Senior Forward Deployed ML Engineer based in London, 10 years of experience. "
        "Works on risk and cash-flow forecasting for banks.",
        {FORECASTING: 2, "Financial services": 2, "Classical machine learning": 3},
    )
    keep_busy(
        data,
        programme,
        priya,
        "London analytics",
        FORECASTING,
        start - timedelta(days=120),
        far_end,
        FULL_TIME,
    )

    daniel = add_person(
        data,
        "Daniel Okafor",
        ENGINEER,
        "senior",
        "US",
        "New York",
        "Senior Forward Deployed ML Engineer based in New York, 9 years of experience. "
        "Built demand forecasting for retail supply chains.",
        {FORECASTING: 3, "Retail and consumer goods": 2, "Data engineering": 2},
    )
    keep_busy(
        data,
        programme,
        daniel,
        "New York analytics",
        FORECASTING,
        start - timedelta(days=120),
        far_end,
        FULL_TIME,
    )

    # Free, junior and far away.
    add_person(
        data,
        "Aditi Menon",
        ENGINEER,
        "junior",
        "SG",
        "Singapore",
        "Junior Forward Deployed ML Engineer based in Singapore, 2 years of experience. "
        "Assisted on a sales forecasting project during her first engagement.",
        {FORECASTING: 1, "Classical machine learning": 1, "Python backend": 2},
    )

    lena = add_person(
        data,
        "Lena Brandt",
        ENGINEER,
        "mid",
        "CH",
        "Zurich",
        "Mid Forward Deployed ML Engineer based in Zurich, 6 years of experience. "
        "Worked on consumption forecasting for a Swiss utility.",
        {FORECASTING: 2, "Energy and utilities": 1, "MLOps": 2, "German": 3},
    )
    keep_busy(
        data,
        programme,
        lena,
        "Zurich analytics",
        FORECASTING,
        start - timedelta(days=120),
        start + timedelta(days=39),
        FULL_TIME,
    )

    # Candidates for the part-time scoping before delivery starts.
    margaux = add_person(
        data,
        "Margaux Delorme",
        "AI Solution Architect",
        "senior",
        "FR",
        "Paris",
        "Senior AI Solution Architect based in Paris, 11 years of experience. "
        "Scopes data and AI projects for utilities before delivery teams arrive.",
        {
            "Solution architecture": 3,
            "Use-case discovery": 2,
            "Energy and utilities": 2,
            "Data engineering": 2,
            "French": 3,
        },
    )
    # 60% busy during the four weeks before the period: 40% of her time is left.
    keep_busy(
        data,
        programme,
        margaux,
        "Architecture review",
        "Solution architecture",
        start - timedelta(days=28),
        start - timedelta(days=3),
        Decimal("0.6"),
    )

    # Free.
    add_person(
        data,
        "Thomas Guérin",
        "AI Deployment Strategist",
        "senior",
        "FR",
        "Paris",
        "Senior AI Deployment Strategist based in Paris, 10 years of experience. "
        "Runs discovery workshops with operations and finance leaders in the energy sector.",
        {
            "Use-case discovery": 3,
            "Executive communication": 3,
            "Energy and utilities": 2,
            "French": 3,
        },
    )


def plant_one_hour_workshop(data: Dataset, today: date) -> None:
    """Add a pre-sales request for one person, for one hour, on one day next month.

    It is the short end of the range of efforts, before any contract exists.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.
    """
    customer = add_customer(data, "Halden Assurance", "Financial services", "GB", "Helen Marsh")
    first = month_start(today, 1)
    day = first + timedelta(days=(1 - first.weekday()) % 7 + 7)  # second Tuesday of next month
    request = add_request(
        data,
        customer,
        None,
        "pre_sales",
        "ready_to_staff",
        today - timedelta(days=2),
        title="Halden Assurance: executive intro workshop",
        raw_text=(
            "Could we get someone for a one-hour intro workshop with the COO of Halden "
            f"Assurance on {day:%d %B}? They want to see where generative AI could help "
            "their claims team."
        ),
    )
    add_line(
        data,
        request,
        "Executive workshop",
        "UKI",
        "Use-case discovery",
        2,
        headcount=1,
        fte=ONE_HOUR,
        start=day,
        end=day,
        nice_to_have="Financial services",
    )


def plant_incomplete_request(data: Dataset, today: date) -> None:
    """Add a request that cannot be staffed yet.

    Headcount, allocation and end date are unknown, so its status is `needs_info`.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.
    """
    customer = add_customer(data, "Tessaly Bank", "Financial services", "US", "Rachel Stein")
    start = monday_on_or_after(today + timedelta(days=21))
    contract = data.add(
        Contract,
        customer_id=customer.customer_id,
        name="Document processing platform",
        value_eur=Decimal(900_000),
        start_date=start,
        end_date=start + timedelta(weeks=30, days=-3),
    )
    request = add_request(
        data,
        customer,
        contract,
        "delivery",
        "needs_info",
        today - timedelta(days=1),
        title="Tessaly Bank: ML engineers",
        raw_text=(
            "We'll need a couple of ML folks for Tessaly Bank asap, probably through the "
            "summer. Details to follow."
        ),
    )
    add_line(
        data,
        request,
        "ML engineering",
        "NA",
        "Document AI",
        2,
        headcount=None,
        fte=None,
        start=start,
        end=None,
    )


def plant_region_under_pressure(data: Dataset, today: date) -> None:
    """Add a programme that leaves DACH clearly short of people next month.

    Nine full-time seats open on the first Monday of next month, with nobody
    assigned.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.
    """
    customer = add_customer(data, "Halvane Motors", "Manufacturing", "DE", "Katrin Vogel")
    start = monday_on_or_after(month_start(today, 1))
    end = start + timedelta(weeks=20, days=-3)
    contract = data.add(
        Contract,
        customer_id=customer.customer_id,
        name="Factory copilot rollout",
        value_eur=Decimal(1_600_000),
        start_date=start,
        end_date=end,
    )
    request = add_request(
        data,
        customer,
        contract,
        "delivery",
        "ready_to_staff",
        today - timedelta(days=6),
        title="Halvane Motors: Factory copilot rollout",
        raw_text=(
            "Halvane Motors signed the factory copilot rollout. We need 4 people for the "
            "on-site deployment, 3 on the assistant itself and 2 on MLOps, all full time "
            f"from {start:%d %B} for 20 weeks, based in DACH."
        ),
    )
    for label, skill, headcount in (
        ("On-site deployment", "On-premise deployment", 4),
        ("Assistant engineering", "Retrieval-augmented generation", 3),
        ("Model operations", "MLOps", 2),
    ):
        add_line(
            data,
            request,
            label,
            "DACH",
            skill,
            2,
            headcount=headcount,
            fte=FULL_TIME,
            start=start,
            end=end,
            nice_to_have="Manufacturing",
        )


def plant_change_of_plan_conflict(data: Dataset, today: date, programme: StaffingRequest) -> None:
    """Add a confirmed staffing that a change of plan puts in conflict.

    Oliver and Grace staff an eight-week pilot. Oliver starts on another line the
    Monday after it ends, so extending the pilot or pushing it back double-books
    him. Grace has nothing planned afterwards.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.
        programme: The background programme that holds Oliver's next booking.
    """
    customer = add_customer(
        data, "Corwen Retail", "Retail and consumer goods", "GB", "Tom Gallagher"
    )
    start = monday_on_or_after(today - timedelta(days=14))
    end = start + timedelta(weeks=8, days=-3)
    contract = data.add(
        Contract,
        customer_id=customer.customer_id,
        name="Store assistant pilot",
        value_eur=Decimal(130_000),
        start_date=start,
        end_date=end,
    )
    request = add_request(
        data,
        customer,
        contract,
        "delivery",
        "confirmed",
        start - timedelta(days=25),
        title="Corwen Retail: Store assistant pilot",
        raw_text=(
            "Corwen Retail pilot: two engineers full time for eight weeks from "
            f"{start:%d %B} to build the store assistant."
        ),
    )
    line = add_line(
        data,
        request,
        "Pilot team",
        "UKI",
        "Agent design",
        2,
        headcount=2,
        fte=FULL_TIME,
        start=start,
        end=end,
        nice_to_have="Retail and consumer goods",
    )

    oliver = add_person(
        data,
        "Oliver Whitfield",
        ENGINEER,
        "senior",
        "GB",
        "London",
        "Senior Forward Deployed ML Engineer based in London, 8 years of experience. "
        "Builds tool-using assistants for retail operations.",
        {"Agent design": 3, "Python backend": 2, "Retail and consumer goods": 2},
    )
    grace = add_person(
        data,
        "Grace Adeyemi",
        "Applied AI Engineer, Prototyping",
        "mid",
        "GB",
        "London",
        "Mid Applied AI Engineer based in London, 5 years of experience. "
        "Turns customer ideas into working assistant prototypes in a few weeks.",
        {"Agent design": 2, "Prompt engineering": 3, "Frontend engineering": 2},
    )
    book(data, line, oliver, start, end, FULL_TIME)
    book(data, line, grace, start, end, FULL_TIME)

    next_start = end + timedelta(days=3)  # the Monday after the pilot ends
    keep_busy(
        data,
        programme,
        oliver,
        "London rollout",
        "Agent design",
        next_start,
        next_start + timedelta(weeks=12, days=-3),
        FULL_TIME,
    )


# Building blocks ------------------------------------------------------------------------


def add_background_programme(data: Dataset, today: date) -> StaffingRequest:
    """Add a long programme used to keep some planted people busy.

    Each booking gets its own line with the same dates (see `keep_busy`), so the
    programme never shows unfilled demand of its own.

    Args:
        data: The dataset being built; rows are appended to it.
        today: The day the data is built for.

    Returns:
        The confirmed request of the programme. Lines are added to it later.
    """
    customer = add_customer(data, "Kalvero Industries", "Manufacturing", "DE", "Katrin Vogel")
    start = monday_on_or_after(today - timedelta(days=150))
    contract = data.add(
        Contract,
        customer_id=customer.customer_id,
        name="Predictive maintenance programme",
        value_eur=Decimal(2_400_000),
        start_date=start,
        end_date=start + timedelta(weeks=60, days=-3),
    )
    return add_request(
        data,
        customer,
        contract,
        "delivery",
        "confirmed",
        start - timedelta(days=40),
        title="Kalvero Industries: Predictive maintenance programme",
        raw_text="Multi-region predictive maintenance programme for Kalvero Industries.",
    )


def add_person(
    data: Dataset,
    full_name: str,
    job_title: str,
    seniority: str,
    country_code: str,
    city: str,
    bio: str,
    skills: dict[str, int],
) -> Person:
    """Add a hand-written person, full time, with their skills.

    Args:
        data: The dataset being built; rows are appended to it.
        full_name: First and last name.
        job_title: One of the job titles of the organisation.
        seniority: `junior`, `mid`, `senior` or `principal`.
        country_code: Country where the person is based, which sets their holidays.
        city: City where the person is based.
        bio: Short biography shown on the profile.
        skills: Level (1 to 3) in each skill, by skill name.

    Returns:
        The new person.
    """
    person = data.add(
        Person,
        full_name=full_name,
        job_title=job_title,
        seniority=seniority,
        country_code=country_code,
        city=city,
        capacity_fte=FULL_TIME,
        bio=bio,
    )
    for name, level in skills.items():
        data.person_skills.append(PersonSkill(person.person_id, skill_id(data, name), level))
    return person


def add_customer(
    data: Dataset, name: str, industry: str, country_code: str, account_lead: str
) -> Customer:
    """Add a hand-written customer.

    Args:
        data: The dataset being built; rows are appended to it.
        name: Name of the customer.
        industry: Industry of the customer, which is also the name of a skill.
        country_code: Country of the customer, which sets its region and holidays.
        account_lead: Full name of the user who owns the account.

    Returns:
        The new customer.
    """
    lead = next(user for user in data.users if user.full_name == account_lead)
    return data.add(
        Customer,
        name=name,
        industry=industry,
        country_code=country_code,
        account_lead_id=lead.user_id,
    )


def add_request(
    data: Dataset,
    customer: Customer,
    contract: Contract | None,
    engagement_type: str,
    status: str,
    asked_on: date,
    title: str,
    raw_text: str,
) -> StaffingRequest:
    """Add a hand-written staffing request, without lines.

    Args:
        data: The dataset being built; rows are appended to it.
        customer: The customer the request is for. Its account lead is the
            requester.
        contract: The contract the work belongs to, or None for pre-sales work.
        engagement_type: `delivery` or `pre_sales`.
        status: Status of the request, for example `ready_to_staff` or `needs_info`.
        asked_on: Day the request was made.
        title: Short title of the request.
        raw_text: The request as the account lead wrote it.

    Returns:
        The new request.
    """
    return data.add(
        StaffingRequest,
        customer_id=customer.customer_id,
        contract_id=contract.contract_id if contract else None,
        engagement_type=engagement_type,
        requested_by=customer.account_lead_id,
        title=title,
        raw_text=raw_text,
        status=status,
        created_at=at_ten(asked_on),
    )


def add_line(
    data: Dataset,
    request: StaffingRequest,
    label: str,
    region_code: str,
    required_skill: str,
    min_level: int,
    headcount: int | None,
    fte: Decimal | None,
    start: date | None,
    end: date | None,
    nice_to_have: str | None = None,
) -> RequestLine:
    """Add a line to a request, with its required skill.

    Args:
        data: The dataset being built; rows are appended to it.
        request: The request the line belongs to.
        label: Short name of the line.
        region_code: Region where the people are needed.
        required_skill: Name of the skill every person on the line must have.
        min_level: Lowest acceptable level (1 to 3) in that skill.
        headcount: Number of people, or None when not known yet.
        fte: Allocation of each person, or None when not known yet.
        start: First day, included, or None when not known yet.
        end: Last day, included, or None when not known yet.
        nice_to_have: Name of a skill that is a plus but not required.

    Returns:
        The new line.
    """
    line = data.add(
        RequestLine,
        request_id=request.request_id,
        label=label,
        headcount=headcount,
        fte=fte,
        start_date=start,
        end_date=end,
        region_code=region_code,
        remote_ok=False,
    )
    data.line_skills.append(
        LineSkill(line.line_id, skill_id(data, required_skill), True, min_level)
    )
    if nice_to_have:
        data.line_skills.append(LineSkill(line.line_id, skill_id(data, nice_to_have), False, 1))
    return line


def book(
    data: Dataset, line: RequestLine, person: Person, start: date, end: date, fte: Decimal
) -> None:
    """Add a confirmed assignment of a person to a line.

    Args:
        data: The dataset being built; rows are appended to it.
        line: The line the person works on.
        person: The person assigned.
        start: First day of the assignment, included.
        end: Last day of the assignment, included.
        fte: Share of a full-time person.
    """
    data.add(
        Assignment,
        line_id=line.line_id,
        person_id=person.person_id,
        start_date=start,
        end_date=end,
        fte=fte,
        status="confirmed",
    )


def keep_busy(
    data: Dataset,
    programme: StaffingRequest,
    person: Person,
    label: str,
    skill: str,
    start: date,
    end: date,
    fte: Decimal,
) -> None:
    """Book a person on the background programme, on a line made for that booking.

    Args:
        data: The dataset being built; rows are appended to it.
        programme: The request of the background programme.
        person: The person to keep busy.
        label: Short name of the line created.
        skill: Name of the skill the line requires. The person must have it.
        start: First day of the booking, included.
        end: Last day of the booking, included.
        fte: Share of a full-time person.
    """
    region = next(c.region for c in ref.COUNTRIES if c.code == person.country_code)
    line = add_line(
        data, programme, label, region, skill, 1, headcount=1, fte=fte, start=start, end=end
    )
    book(data, line, person, start, end, fte)


def skill_id(data: Dataset, name: str) -> int:
    """Find the id of a skill.

    Args:
        data: The dataset, with skills already in it.
        name: Exact name of the skill.

    Returns:
        The id of the skill.
    """
    return next(skill.skill_id for skill in data.skills if skill.name == name)
