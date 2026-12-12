"""Deterministic generator of fictional staffing data.

The dataset is a pure function of (seed, today): same inputs, same rows. It is built in
two layers: a large generated mass (this module), then a few hand-written scenarios
planted on top (scenarios.py).
"""

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import holidays as holidays_lib

from app.seed import reference as ref
from app.seed.dates import at_ten, monday_on_or_after, month_start, weekdays_between
from app.seed.reference import EFFORT_LABELS, FOUR_DAYS, FULL_TIME, HALF_TIME, ONE_HOUR
from app.seed.rows import (
    Assignment,
    CalendarDay,
    Contract,
    Country,
    Customer,
    Dataset,
    DemoClock,
    Holiday,
    LineSkill,
    Person,
    PersonSkill,
    Region,
    RequestLine,
    Skill,
    StaffingRequest,
    TimeOff,
    User,
)
from app.seed.scenarios import plant_scenarios

# Volumes.
PEOPLE_COUNT = 410
CUSTOMER_COUNT = 36
PRE_SALES_COUNT = 15

# Share of each region's people who are on a running contract today. Running contracts
# are added region by region until this share is reached.
UTILISATION_TODAY = {"FR": 0.78, "UKI": 0.72, "DACH": 0.82, "NA": 0.70, "APAC": 0.66}
FINISHED_PER_RUNNING = 0.25  # finished contracts added for each running one
UPCOMING_PER_RUNNING = 0.35  # contracts starting in the coming weeks, same idea

# Shape of a contract. Tuples are drawn uniformly: a repeated value is more likely.
TEAM_SIZES = (3, 4, 5, 6, 8, 10, 12)
GROUP_SIZES = (1, 2, 2, 3, 4)  # people asked for on one line
MAX_LINES = 4
SKILLS_PER_PERSON = (4, 6)  # fewest and most skills a generated person has
HALF_TIME_SHARE = 0.15  # share of lines that ask for half-time people
OPEN_SEAT_SHARE = 0.7  # share of upcoming contracts that still miss one or two people
UPCOMING_START_WEEKS = (1, 10)  # an upcoming contract starts this many weeks from now
WEEKDAYS_PER_MONTH = Decimal("21.7")

PROJECT_WORDS = ("pilot", "rollout", "programme", "platform")
DELIVERY_SKILLS = tuple(
    name
    for name, category, _ in ref.SKILLS
    if category in ("modelling", "engineering", "consulting") and name != ref.FORECASTING
)
WORKSHOP_SKILLS = ("Use-case discovery", "Executive communication", "Solution architecture")
PROTOTYPE_SKILLS = ("Prompt engineering", "Retrieval-augmented generation", "Agent design")


def generate(seed: int, today: date) -> Dataset:
    """Build the whole fictional dataset.

    Same `seed` and same `today` always give the same rows. The order of the steps
    matters: people and customers first, then demand staffed with the people who
    are free, then the hand-written scenarios on top.

    Args:
        seed: Seed of the random generator.
        today: The day the data is built for. Finished, running and upcoming
            contracts are placed relative to it.

    Returns:
        The rows of every table, ready to be loaded.
    """
    rng = random.Random(seed)
    data = Dataset(demo_clock=[DemoClock(today)])
    add_reference_data(data, years=list(range(today.year - 1, today.year + 3)))
    add_users(data)
    add_people(data, rng)
    add_customers(data, rng)
    workforce = Workforce(data)
    add_delivery_demand(data, rng, workforce, today)
    add_pre_sales_demand(data, rng, workforce, today)
    add_time_off(data, rng, today)
    plant_scenarios(data, today)
    return data


# Reference data and users ---------------------------------------------------------------


def add_reference_data(data: Dataset, years: list[int]) -> None:
    """Add regions, countries, the calendar, public holidays and skills.

    Args:
        data: The dataset being built; rows are appended to it.
        years: Consecutive years to cover with calendar days and holidays.
    """
    data.regions = [Region(code, name) for code, name in ref.REGIONS.items()]
    data.countries = [Country(c.code, c.name, c.region) for c in ref.COUNTRIES]

    day = date(years[0], 1, 1)
    while day.year <= years[-1]:
        data.calendar.append(CalendarDay(day, is_weekday=day.weekday() < 5))
        day += timedelta(days=1)

    for country in ref.COUNTRIES:
        national = holidays_lib.country_holidays(country.code, years=years, language="en_US")
        data.holidays += [Holiday(country.code, d, name) for d, name in sorted(national.items())]

    for name, category, description in ref.SKILLS:
        data.add(Skill, name=name, category=category, description=description)


def add_users(data: Dataset) -> None:
    """Add the application accounts.

    One staffing manager, one leadership account, and the account leads of each
    region.

    Args:
        data: The dataset being built; rows are appended to it.
    """

    def add(full_name: str, role: str) -> None:
        """Add one account, with an email built from the name.

        Args:
            full_name: First and last name.
            role: `account_lead`, `staffing_manager` or `leadership`.
        """
        email = full_name.lower().replace(" ", ".") + "@example.com"
        data.add(User, full_name=full_name, email=email, role=role)

    add(ref.STAFFING_MANAGER, "staffing_manager")
    add(ref.LEADERSHIP, "leadership")
    for names in ref.ACCOUNT_LEADS.values():
        for full_name in names:
            add(full_name, "account_lead")


# People ---------------------------------------------------------------------------------


def add_people(data: Dataset, rng: random.Random) -> None:
    """Add the generated people and their skills.

    Each country gets its share of `PEOPLE_COUNT`, so regions keep the intended
    sizes. Job title, seniority, city and skills are drawn at random. One person
    in ten works four days a week.

    Args:
        data: The dataset being built; rows are appended to it. Skills must already be in it.
        rng: The seeded random generator.
    """
    skill_id = {skill.name: skill.skill_id for skill in data.skills}
    # Skills that can be drawn at random. Languages follow the country, and forecasting
    # is kept rare on purpose: only planted people have it.
    drawable = defaultdict(list)
    for name, category, _ in ref.SKILLS:
        if category != "language" and name != ref.FORECASTING:
            drawable[category].append(name)

    used_names: set[str] = set()
    for country in ref.COUNTRIES:
        # Each country gets its share of the people, so regions keep the intended sizes.
        for _ in range(round(country.share * PEOPLE_COUNT)):
            job = rng.choices(ref.JOB_TITLES, weights=[j.share for j in ref.JOB_TITLES])[0]
            seniority = rng.choices(list(job.seniorities), weights=list(job.seniorities.values()))[
                0
            ]
            city = rng.choice(country.cities)
            skills = draw_skills(rng, job, seniority, drawable)
            bio = write_bio(rng, job.title, seniority, city, skills)
            if country.language:
                skills[country.language] = 3

            person = data.add(
                Person,
                full_name=draw_name(rng, country, used_names),
                job_title=job.title,
                seniority=seniority,
                country_code=country.code,
                city=city,
                capacity_fte=FOUR_DAYS if rng.random() < 0.10 else FULL_TIME,
                bio=bio,
            )
            for name, level in skills.items():
                data.person_skills.append(PersonSkill(person.person_id, skill_id[name], level))


def draw_skills(
    rng: random.Random, job: ref.JobTitleRef, seniority: str, drawable: dict[str, list[str]]
) -> dict[str, int]:
    """Draw a few distinct skills with a level each, according to the job title.

    Args:
        rng: The seeded random generator.
        job: The job title, which says how likely each skill category is.
        seniority: Seniority of the person. Senior people get higher levels.
        drawable: Names of the skills that may be drawn, by category.

    Returns:
        The level (1 to 3) of the person in each skill drawn, by skill name.
    """
    count = rng.randint(*SKILLS_PER_PERSON)
    skills: dict[str, int] = {}
    while len(skills) < count:
        category = rng.choices(list(job.skill_mix), weights=list(job.skill_mix.values()))[0]
        name = rng.choice(drawable[category])
        if name not in skills:
            skills[name] = rng.choices((1, 2, 3), weights=ref.SKILL_LEVEL_WEIGHTS[seniority])[0]
    return skills


def draw_name(rng: random.Random, country: ref.CountryRef, used: set[str]) -> str:
    """Draw a full name that nobody has yet.

    Args:
        rng: The seeded random generator.
        country: Country of the person. Most names come from its name pool.
        used: Names already taken. The new name is added to it.

    Returns:
        The first and last name.
    """
    while True:
        pool = country.name_pool if rng.random() < 0.85 else rng.choice(list(ref.FIRST_NAMES))
        name = f"{rng.choice(ref.FIRST_NAMES[pool])} {rng.choice(ref.LAST_NAMES[pool])}"
        if name not in used:
            used.add(name)
            return name


def write_bio(
    rng: random.Random, job_title: str, seniority: str, city: str, skills: dict[str, int]
) -> str:
    """Write the short biography shown on a person's profile.

    Args:
        rng: The seeded random generator, used for the years of experience.
        job_title: Job title of the person.
        seniority: Seniority of the person, which bounds the years of experience.
        city: City where the person is based.
        skills: Level of the person in each skill, by skill name.

    Returns:
        Role, location, strongest skills and a concrete example of previous work.
    """
    best = sorted(skills, key=lambda name: -skills[name])[:2]
    low, high = ref.YEARS_OF_EXPERIENCE[seniority]
    return (
        f"{seniority.capitalize()} {job_title} based in {city}, "
        f"{rng.randint(low, high)} years of experience. "
        f"Strongest in {best[0]} and {best[1]}. {ref.EXPERIENCE[best[0]]}"
    )


# Customers ------------------------------------------------------------------------------


def add_customers(data: Dataset, rng: random.Random) -> None:
    """Add the generated customers, each with an industry and an account lead.

    Each country gets its share of `CUSTOMER_COUNT`, and at least one customer.

    Args:
        data: The dataset being built; rows are appended to it. Users must already be in it.
        rng: The seeded random generator.
    """
    user_id = {user.full_name: user.user_id for user in data.users}
    industries = list(ref.INDUSTRY_SUFFIXES)
    prefixes = rng.sample(ref.CUSTOMER_PREFIXES, len(ref.CUSTOMER_PREFIXES))
    for country in ref.COUNTRIES:
        # Each country gets its share of the customers, and at least one.
        for _ in range(max(1, round(country.share * CUSTOMER_COUNT))):
            industry = rng.choice(industries)
            data.add(
                Customer,
                name=f"{prefixes.pop()} {rng.choice(ref.INDUSTRY_SUFFIXES[industry])}",
                industry=industry,
                country_code=country.code,
                account_lead_id=user_id[rng.choice(ref.ACCOUNT_LEADS[country.region])],
            )


def region_of(customer: Customer) -> str:
    """Return the region a customer belongs to.

    Args:
        customer: The customer.

    Returns:
        The code of the region of the customer's country, for example `DACH`.
    """
    return next(c.region for c in ref.COUNTRIES if c.code == customer.country_code)


# Who is free when -----------------------------------------------------------------------


class Workforce:
    """The generated people, their skills and the bookings made so far.

    Demand is generated against it, so that requests ask for skills the organisation
    has and are staffed by people who were free at the time.
    """

    def __init__(self, data: Dataset) -> None:
        """Index the people of a dataset by region, with their skills and capacity.

        Args:
            data: The dataset, with people and their skills already in it.
        """
        region_of_country = {c.code: c.region for c in ref.COUNTRIES}
        skill_name = {skill.skill_id: skill.name for skill in data.skills}
        self.by_region: dict[str, list[Person]] = defaultdict(list)
        for person in data.people:
            self.by_region[region_of_country[person.country_code]].append(person)
        self.skills: dict[int, dict[str, int]] = defaultdict(dict)  # person_id -> {skill: level}
        for ps in data.person_skills:
            self.skills[ps.person_id][skill_name[ps.skill_id]] = ps.level
        self.capacity = {person.person_id: person.capacity_fte for person in data.people}
        self.booked: dict[int, list[tuple[date, date, Decimal]]] = defaultdict(list)

    def free_capacity(self, person: Person, start: date, end: date) -> Decimal:
        """Return the lowest free capacity of a person over a period.

        Args:
            person: The person to check.
            start: First day of the period, included.
            end: Last day of the period, included.

        Returns:
            The FTE the person can still take on every day of the period.
        """
        bookings = self.booked[person.person_id]
        overlapping = [b for b in bookings if b[0] <= end and b[1] >= start]
        # The load only goes up on a day a booking starts, so those days are enough to check.
        days = {start} | {b[0] for b in overlapping if b[0] > start}
        peak = max(sum(fte for s, e, fte in overlapping if s <= day <= e) for day in days)
        return self.capacity[person.person_id] - peak

    def free_people(
        self, rng: random.Random, region: str, start: date, end: date, fte: Decimal
    ) -> list[Person]:
        """List the people of a region who can take a booking over a whole period.

        Args:
            rng: The seeded random generator, used to shuffle the result.
            region: Code of the region.
            start: First day of the period, included.
            end: Last day of the period, included.
            fte: The FTE each person must have free on every day.

        Returns:
            The people who qualify, in random order.
        """
        free = [p for p in self.by_region[region] if self.free_capacity(p, start, end) >= fte]
        rng.shuffle(free)
        return free

    def book(self, person: Person, start: date, end: date, fte: Decimal) -> None:
        """Record that a person is taken over a period.

        Args:
            person: The person booked.
            start: First day of the booking, included.
            end: Last day of the booking, included.
            fte: Share of a full-time person taken by the booking.
        """
        self.booked[person.person_id].append((start, end, fte))

    def staffed_on(self, region: str, day: date) -> int:
        """Count the people of a region who have at least one booking on a day.

        Args:
            region: Code of the region.
            day: The day to look at.

        Returns:
            The number of people booked, whatever their FTE.
        """
        return sum(
            any(start <= day <= end for start, end, _ in self.booked[person.person_id])
            for person in self.by_region[region]
        )


# Demand, staffed as it is generated -----------------------------------------------------


@dataclass
class LineSpec:
    """What one request line asks for and who was found for it, before it gets ids.

    `team` can be shorter than `headcount`: the difference is the open demand.
    """

    label: str
    headcount: int
    fte: Decimal
    start_date: date
    end_date: date
    skill: str
    min_level: int
    team: list[Person]
    remote_ok: bool = False  # people from other regions are acceptable

    def describe(self) -> str:
        """Describe the line in one phrase, used in the text of generated requests.

        Returns:
            For example "2 x MLOps, full time, 04 Jan 2027 to 26 Mar 2027".
        """
        return (
            f"{self.headcount} x {self.skill}, {EFFORT_LABELS[self.fte]}, "
            f"{self.start_date:%d %b %Y} to {self.end_date:%d %b %Y}"
        )


def draw_line(
    rng: random.Random,
    workforce: Workforce,
    region: str,
    skill_pool: tuple[str, ...],
    seats: int,
    start: date,
    end: date,
    fte: Decimal | None = None,
) -> LineSpec | None:
    """Book up to `seats` free people who share a skill, and describe their line.

    The skill is taken from the first free person who has one from the pool, so the
    line asks for something the organisation can actually provide.

    Args:
        rng: The seeded random generator.
        workforce: Who is free when. The people chosen are booked in it.
        region: Code of the region where people are looked for.
        skill_pool: Names of the skills the line may ask for.
        seats: Most people to book.
        start: First day of the line, included.
        end: Last day of the line, included.
        fte: Allocation of each person. When not given, it follows what the first
            free person has left: full time, four days a week or half time.

    Returns:
        The line with the people booked on it, or None when nobody in the region
        is free.
    """
    free = workforce.free_people(rng, region, start, end, fte or HALF_TIME)
    anchor = next((p for p in free if set(workforce.skills[p.person_id]) & set(skill_pool)), None)
    if anchor is None:
        return None
    skill = rng.choice([s for s in workforce.skills[anchor.person_id] if s in skill_pool])
    if fte is None:
        available = workforce.free_capacity(anchor, start, end)
        if available < FOUR_DAYS or rng.random() < HALF_TIME_SHARE:
            fte = HALF_TIME
        else:
            fte = FULL_TIME if available >= FULL_TIME else FOUR_DAYS

    team = [
        person
        for person in free
        if skill in workforce.skills[person.person_id]
        and workforce.free_capacity(person, start, end) >= fte
    ][:seats]
    for person in team:
        workforce.book(person, start, end, fte)

    return LineSpec(
        label=skill,
        headcount=len(team),
        fte=fte,
        start_date=start,
        end_date=end,
        skill=skill,
        min_level=min(workforce.skills[person.person_id][skill] for person in team),
        team=team,
        remote_ok=rng.random() < 0.25,
    )


def add_delivery_demand(
    data: Dataset, rng: random.Random, workforce: Workforce, today: date
) -> None:
    """Add contracts with their delivery request, region by region.

    Running contracts are added until the region reaches its share of staffed
    people (`UTILISATION_TODAY`). Finished and upcoming contracts are then added in
    proportion.

    Args:
        data: The dataset being built; rows are appended to it.
        rng: The seeded random generator.
        workforce: Who is free when. The people staffed are booked in it.
        today: The day the data is built for.
    """
    customers = defaultdict(list)
    for customer in data.customers:
        customers[region_of(customer)].append(customer)

    for region, share in UTILISATION_TODAY.items():
        target = round(share * len(workforce.by_region[region]))
        running = 0
        while (missing := target - workforce.staffed_on(region, today)) > 0:
            team_size = min(rng.choice(TEAM_SIZES), missing)
            customer = rng.choice(customers[region])
            if not add_contract(data, rng, workforce, today, customer, "running", team_size):
                break  # nobody left to staff in the region
            running += 1
        for phase, ratio in (
            ("finished", FINISHED_PER_RUNNING),
            ("upcoming", UPCOMING_PER_RUNNING),
        ):
            for _ in range(round(running * ratio)):
                customer = rng.choice(customers[region])
                add_contract(data, rng, workforce, today, customer, phase, rng.choice(TEAM_SIZES))


def add_contract(
    data: Dataset,
    rng: random.Random,
    workforce: Workforce,
    today: date,
    customer: Customer,
    phase: str,
    team_size: int,
) -> bool:
    """Add one contract, its delivery request and the assignments of its team.

    Args:
        data: The dataset being built; rows are appended to it.
        rng: The seeded random generator.
        workforce: Who is free when. The people staffed are booked in it.
        today: The day the data is built for.
        customer: The customer who signs the contract.
        phase: `running`, `finished` or `upcoming`: where the contract sits
            relative to today.
        team_size: Number of people to look for, over at most `MAX_LINES` lines.

    Returns:
        False when nobody could be staffed, in which case nothing is added.
    """
    start, end = draw_contract_dates(rng, today, phase)

    specs: list[LineSpec] = []
    to_find = team_size
    while to_find > 0 and len(specs) < MAX_LINES:
        last_line = len(specs) == MAX_LINES - 1
        seats = to_find if last_line else min(to_find, rng.choice(GROUP_SIZES))
        spec = draw_line(rng, workforce, region_of(customer), DELIVERY_SKILLS, seats, start, end)
        if spec is None:
            break
        specs.append(spec)
        to_find -= len(spec.team)
    if not specs:
        return False

    # Some upcoming contracts still miss people: that is the open demand.
    if phase == "upcoming" and rng.random() < OPEN_SEAT_SHARE:
        rng.choice(specs).headcount += rng.randint(1, 2)

    # The contract value follows the size of the team: person-months times a monthly rate.
    fte_months = (
        sum(
            spec.headcount * spec.fte * weekdays_between(spec.start_date, spec.end_date)
            for spec in specs
        )
        / WEEKDAYS_PER_MONTH
    )
    monthly_rate = rng.randint(22, 36) * 1000
    value = max(round(fte_months * monthly_rate / 5000) * 5000, 20000)

    contract = data.add(
        Contract,
        customer_id=customer.customer_id,
        name=f"{specs[0].skill} {rng.choice(PROJECT_WORDS)}",
        value_eur=Decimal(value),
        start_date=start,
        end_date=end,
    )
    asked_on = min(start, today) - timedelta(days=rng.randint(20, 60))
    add_request(
        data,
        customer=customer,
        contract_id=contract.contract_id,
        engagement_type="delivery",
        title=f"{customer.name}: {contract.name}",
        asked_on=asked_on,
        specs=specs,
    )
    return True


def draw_contract_dates(rng: random.Random, today: date, phase: str) -> tuple[date, date]:
    """Draw the dates of a contract, from a Monday to a Friday.

    Args:
        rng: The seeded random generator.
        today: The day the data is built for.
        phase: `running` (covers today), `finished` (ended before this week) or
            `upcoming` (starts in the coming weeks).

    Returns:
        The first and the last day of the contract.
    """
    this_monday = today - timedelta(days=today.weekday())
    if phase == "running":
        weeks_ago = rng.randint(2, 40)
        start = this_monday - timedelta(weeks=weeks_ago)
        weeks = weeks_ago + rng.randint(3, 35)
    elif phase == "finished":
        weeks = rng.randint(12, 40)
        start = this_monday - timedelta(weeks=weeks + rng.randint(1, 8))
    else:  # upcoming
        weeks = rng.randint(12, 40)
        start = this_monday + timedelta(weeks=rng.randint(*UPCOMING_START_WEEKS))
    return start, start + timedelta(weeks=weeks, days=-3)


def add_pre_sales_demand(
    data: Dataset, rng: random.Random, workforce: Workforce, today: date
) -> None:
    """Add short work done before a sale, with no contract.

    Half are workshops of an hour to a day, half are prototypes of a few weeks.
    Some of the future ones are left with nobody assigned.

    Args:
        data: The dataset being built; rows are appended to it.
        rng: The seeded random generator.
        workforce: Who is free when. The people staffed are booked in it.
        today: The day the data is built for.
    """
    for _ in range(PRE_SALES_COUNT):
        customer = rng.choice(data.customers)
        start = monday_on_or_after(today + timedelta(days=rng.randint(-30, 75)))
        if rng.random() < 0.5:
            label, pool, headcount = "Workshop", WORKSHOP_SKILLS, 1
            fte = rng.choice((ONE_HOUR, HALF_TIME, FULL_TIME))
            start += timedelta(days=rng.randint(0, 4))
            end = start
        else:
            label, pool, headcount = "Prototype", PROTOTYPE_SKILLS, rng.choice((1, 2))
            fte = rng.choice((FULL_TIME, HALF_TIME))
            end = start + timedelta(weeks=rng.randint(4, 8), days=-3)

        # Four in ten future requests are still waiting for someone.
        still_open = start > today and rng.random() < 0.4
        spec = None
        if not still_open:
            spec = draw_line(rng, workforce, region_of(customer), pool, headcount, start, end, fte)
        if spec is None:
            spec = LineSpec(label, headcount, fte, start, end, rng.choice(pool), 2, team=[])
        spec.label, spec.headcount = label, headcount

        add_request(
            data,
            customer=customer,
            contract_id=None,
            engagement_type="pre_sales",
            title=f"{customer.name}: {label.lower()} on {spec.skill}",
            asked_on=min(start, today) - timedelta(days=rng.randint(3, 15)),
            specs=[spec],
        )


def add_request(
    data: Dataset,
    customer: Customer,
    contract_id: int | None,
    engagement_type: str,
    title: str,
    asked_on: date,
    specs: list[LineSpec],
) -> None:
    """Write a request, its lines and the confirmed assignments of the people found.

    The request is `confirmed` as soon as one person is assigned, even when seats are
    still open, and `ready_to_staff` when nobody is. How much of a request is staffed
    is computed from its lines and assignments, never stored in the status.

    Args:
        data: The dataset being built; rows are appended to it.
        customer: The customer the request is for. Its account lead is the
            requester.
        contract_id: Id of the contract, or None for pre-sales work.
        engagement_type: `delivery` or `pre_sales`.
        title: Short title of the request.
        asked_on: Day the request was made.
        specs: The lines of the request, each with the people found for it.
    """
    skill_id = {skill.name: skill.skill_id for skill in data.skills}
    someone_assigned = any(spec.team for spec in specs)
    needs = "; ".join(spec.describe() for spec in specs)
    request = data.add(
        StaffingRequest,
        customer_id=customer.customer_id,
        contract_id=contract_id,
        engagement_type=engagement_type,
        requested_by=customer.account_lead_id,
        title=title,
        raw_text=f"Staffing for {customer.name}: {needs}.",
        status="confirmed" if someone_assigned else "ready_to_staff",
        created_at=at_ten(asked_on),
    )
    for spec in specs:
        line = data.add(
            RequestLine,
            request_id=request.request_id,
            label=spec.label,
            headcount=spec.headcount,
            fte=spec.fte,
            start_date=spec.start_date,
            end_date=spec.end_date,
            region_code=region_of(customer),
            remote_ok=spec.remote_ok,
        )
        data.line_skills.append(LineSkill(line.line_id, skill_id[spec.skill], True, spec.min_level))
        # The customer's industry is a plus, never a requirement.
        data.line_skills.append(LineSkill(line.line_id, skill_id[customer.industry], False, 1))
        for person in spec.team:
            data.add(
                Assignment,
                line_id=line.line_id,
                person_id=person.person_id,
                start_date=spec.start_date,
                end_date=spec.end_date,
                fte=spec.fte,
                status="confirmed",
            )


# Time off -------------------------------------------------------------------------------


def add_time_off(data: Dataset, rng: random.Random, today: date) -> None:
    """Add leave for the generated people.

    Leave falls in the nine months around today: two months back, seven months
    ahead. Six people in ten take one or two weeks, one in four takes a short break.

    Args:
        data: The dataset being built; rows are appended to it.
        rng: The seeded random generator.
        today: The day the data is built for.
    """
    first = month_start(today, -2)
    span = (month_start(today, 7) - first).days
    for person in data.people:
        if rng.random() < 0.60:  # a holiday of one or two weeks
            start = monday_on_or_after(first + timedelta(days=rng.randint(0, span - 21)))
            end = start + timedelta(days=rng.choice((4, 11)))
            data.add(TimeOff, person_id=person.person_id, start_date=start, end_date=end)
        if rng.random() < 0.25:  # a short break of one to three days
            start = monday_on_or_after(first + timedelta(days=rng.randint(0, span - 7)))
            start += timedelta(days=rng.randint(0, 2))
            end = start + timedelta(days=rng.randint(0, 2))
            data.add(TimeOff, person_id=person.person_id, start_date=start, end_date=end)
