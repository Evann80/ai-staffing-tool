"""Example payloads, written by hand from the demo scenario.

A route that is not implemented yet returns its example, so the front end can be built
against the final shapes. A branch that implements a route deletes the example it used.

Two requests are described in full: Orvane Energy (the request of the brief, confirmed with
one seat open for three weeks) and Corwen Retail (a pilot extended by two weeks, which
double-books one of its two people).
"""

from datetime import UTC, date, datetime

from app.api import schemas as s

SMALL = s.AiMeta(model="mistral-small-2603", latency_ms=1240)
LARGE = s.AiMeta(model="mistral-large-4-0", latency_ms=4810)


def at(year: int, month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    """Build a UTC timestamp for an example.

    Args:
        year: Year of the timestamp.
        month: Month of the timestamp.
        day: Day of the timestamp.
        hour: Hour of the timestamp.
        minute: Minute of the timestamp.

    Returns:
        The timestamp, in UTC.
    """
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# Reference data -------------------------------------------------------------------------

META = s.Meta(app_name="Staffstral", today=date(2026, 12, 11))

CLAIRE = s.User(user_id=3, full_name="Claire Vasseur", role="account_lead")
TOM = s.User(user_id=6, full_name="Tom Gallagher", role="account_lead")
SOFIA = s.User(user_id=1, full_name="Sofia Lindqvist", role="staffing_manager")
MARC = s.User(user_id=2, full_name="Marc Aubry", role="leadership")
USERS = [SOFIA, MARC, CLAIRE, TOM]

REGIONS = [
    s.Region(region_code="FR", name="France"),
    s.Region(region_code="UKI", name="UK & Ireland"),
    s.Region(region_code="DACH", name="DACH"),
    s.Region(region_code="NA", name="North America"),
    s.Region(region_code="APAC", name="APAC"),
]

SKILLS = [
    s.Skill(skill_id=4, name="Forecasting", category="modelling"),
    s.Skill(skill_id=5, name="Classical machine learning", category="modelling"),
    s.Skill(skill_id=19, name="Use-case discovery", category="consulting"),
    s.Skill(skill_id=26, name="Energy and utilities", category="industry"),
]

ORVANE = s.CustomerRef(customer_id=43, name="Orvane Energy")
CORWEN = s.CustomerRef(customer_id=47, name="Corwen Retail")
CUSTOMERS = [
    s.Customer(
        customer_id=43,
        name="Orvane Energy",
        industry="Energy and utilities",
        country_code="FR",
        region_code="FR",
    )
]
ORVANE_CONTRACT = s.ContractRef(contract_id=91, name="Load forecasting pilot", value_eur=180000)
CORWEN_CONTRACT = s.ContractRef(contract_id=94, name="Store assistant pilot", value_eur=130000)
CONTRACTS = [
    s.Contract(
        contract_id=91,
        name="Load forecasting pilot",
        value_eur=180000,
        start_date=date(2027, 3, 1),
        end_date=date(2027, 4, 30),
    )
]

# People ---------------------------------------------------------------------------------

ENGINEER = "Forward Deployed ML Engineer"
INES = s.PersonSummary(
    person_id=409,
    full_name="Inès Marchetti",
    city="Paris",
    job_title=ENGINEER,
    seniority="senior",
    country_code="FR",
    region_code="FR",
)
BASTIEN = s.PersonSummary(
    person_id=410,
    full_name="Bastien Leroux",
    city="Lyon",
    job_title=ENGINEER,
    seniority="mid",
    country_code="FR",
    region_code="FR",
)
KARIM = s.PersonSummary(
    person_id=412,
    full_name="Karim Haddad",
    city="Paris",
    job_title=ENGINEER,
    seniority="mid",
    country_code="FR",
    region_code="FR",
)
THOMAS = s.PersonRef(person_id=419, full_name="Thomas Guérin", city="Paris")
OLIVER = s.PersonRef(person_id=420, full_name="Oliver Whitfield", city="London")
GRACE = s.PersonRef(person_id=421, full_name="Grace Adeyemi", city="London")


def ref(person: s.PersonSummary) -> s.PersonRef:
    """Shorten a person to the three fields shown inside another object.

    Args:
        person: The full summary of the person.

    Returns:
        The same person, as a reference.
    """
    return s.PersonRef(person_id=person.person_id, full_name=person.full_name, city=person.city)


PERSON_DETAIL = s.PersonDetail(
    **INES.model_dump(),
    bio=(
        "Senior Forward Deployed ML Engineer based in Paris, 9 years of experience. "
        "Built demand and load forecasting systems for two grid operators."
    ),
    capacity_fte=1.0,
    skills=[
        s.PersonSkill(skill_id=4, name="Forecasting", category="modelling", level=3),
        s.PersonSkill(skill_id=5, name="Classical machine learning", category="modelling", level=3),
        s.PersonSkill(skill_id=26, name="Energy and utilities", category="industry", level=2),
    ],
    time_off=[s.DateRange(start_date=date(2026, 12, 28), end_date=date(2027, 1, 1))],
    assignments=[
        s.PersonAssignment(
            assignment_id=540,
            request_id=91,
            request_title="Kalvero Industries: Predictive maintenance programme",
            line_label="Paris modelling",
            start_date=date(2026, 11, 1),
            end_date=date(2027, 3, 19),
            fte=1.0,
            status="confirmed",
        ),
        s.PersonAssignment(
            assignment_id=561,
            request_id=105,
            request_title="Orvane Energy: Load forecasting pilot",
            line_label="Time series delivery",
            start_date=date(2027, 3, 22),
            end_date=date(2027, 4, 30),
            fte=1.0,
            status="confirmed",
        ),
    ],
    load=[
        s.WeekLoad(week_start=date(2027, 3, 8), booked_fte=1.0),
        s.WeekLoad(week_start=date(2027, 3, 15), booked_fte=1.0),
        s.WeekLoad(week_start=date(2027, 3, 22), booked_fte=1.0),
    ],
)

# The Orvane request: confirmed, one seat open for the first three weeks ---------------------

FORECASTING_NEED = s.LineSkill(skill_id=4, name="Forecasting", required=True, min_level=2)
ENERGY_PLUS = s.LineSkill(skill_id=26, name="Energy and utilities", required=False, min_level=1)

ORVANE_RAW_TEXT = (
    "Hi! Orvane Energy signed the load forecasting pilot. I need two people who know time "
    "series analysis, full time from 1 March to 30 April, in France. Before that we need "
    "someone part time to scope the work with their data team."
)
ORVANE_STAFFING = s.Staffing(
    state="partially_staffed",
    seats_filled=2,
    seats_total=3,
    covered_fte_days=78.0,
    demand_fte_days=93.0,
)
ORVANE_LINES = [
    s.RequestLine(
        line_id=267,
        label="Time series delivery",
        headcount=2,
        fte=1.0,
        start_date=date(2027, 3, 1),
        end_date=date(2027, 4, 30),
        region_code="FR",
        remote_ok=False,
        skills=[FORECASTING_NEED, ENERGY_PLUS],
        missing_fields=[],
        working_days=44,
        staffing=s.Staffing(
            state="partially_staffed",
            seats_filled=1,
            seats_total=2,
            covered_fte_days=73.0,
            demand_fte_days=88.0,
        ),
        assignments=[
            s.LineAssignment(
                assignment_id=560,
                person=ref(BASTIEN),
                start_date=date(2027, 3, 1),
                end_date=date(2027, 4, 30),
                fte=1.0,
                status="confirmed",
            ),
            s.LineAssignment(
                assignment_id=561,
                person=ref(INES),
                start_date=date(2027, 3, 22),
                end_date=date(2027, 4, 30),
                fte=1.0,
                status="confirmed",
            ),
        ],
        uncovered=[
            s.UncoveredPeriod(start_date=date(2027, 3, 1), end_date=date(2027, 3, 19), fte=1.0)
        ],
    ),
    s.RequestLine(
        line_id=268,
        label="Scoping",
        headcount=1,
        fte=0.5,
        start_date=date(2027, 2, 15),
        end_date=date(2027, 2, 26),
        region_code="FR",
        remote_ok=False,
        skills=[s.LineSkill(skill_id=19, name="Use-case discovery", required=True, min_level=2)],
        missing_fields=[],
        working_days=10,
        staffing=s.Staffing(
            state="fully_staffed",
            seats_filled=1,
            seats_total=1,
            covered_fte_days=5.0,
            demand_fte_days=5.0,
        ),
        assignments=[
            s.LineAssignment(
                assignment_id=562,
                person=THOMAS,
                start_date=date(2027, 2, 15),
                end_date=date(2027, 2, 26),
                fte=0.5,
                status="confirmed",
            )
        ],
        uncovered=[],
    ),
]
CLAIRE_ACTOR = s.Actor(full_name="Claire Vasseur", role="account_lead")
SOFIA_ACTOR = s.Actor(full_name="Sofia Lindqvist", role="staffing_manager")
ORVANE_EVENTS = [
    s.Event(
        event_id=1,
        type="submitted",
        actor=CLAIRE_ACTOR,
        at=at(2026, 12, 11, 10, 5),
        summary="Claire submitted the request",
        text=None,
        diff=[],
    ),
    s.Event(
        event_id=2,
        type="question_asked",
        actor=SOFIA_ACTOR,
        at=at(2026, 12, 11, 10, 20),
        summary="Sofia asked a question",
        text="When should the scoping start, and how many days a week?",
        diff=[],
    ),
    s.Event(
        event_id=3,
        type="question_answered",
        actor=CLAIRE_ACTOR,
        at=at(2026, 12, 11, 11, 2),
        summary="Claire answered",
        text="Two weeks before the kick-off, half time is enough.",
        diff=[
            s.FieldChange(line_id=268, line_label="Scoping", field="fte", before=None, after="0.5"),
            s.FieldChange(
                line_id=268,
                line_label="Scoping",
                field="start_date",
                before=None,
                after="2027-02-15",
            ),
            s.FieldChange(
                line_id=268, line_label="Scoping", field="end_date", before=None, after="2027-02-26"
            ),
        ],
    ),
    s.Event(
        event_id=4,
        type="proposed",
        actor=SOFIA_ACTOR,
        at=at(2026, 12, 11, 11, 30),
        summary="Sofia proposed a staffing",
        text=None,
        diff=[],
    ),
    s.Event(
        event_id=5,
        type="confirmed",
        actor=SOFIA_ACTOR,
        at=at(2026, 12, 11, 11, 34),
        summary="Sofia confirmed the staffing",
        text=None,
        diff=[],
    ),
]
ORVANE_DETAIL = s.RequestDetail(
    request_id=105,
    title="Orvane Energy: Load forecasting pilot",
    customer=ORVANE,
    contract=ORVANE_CONTRACT,
    engagement_type="delivery",
    requested_by=CLAIRE,
    raw_text=ORVANE_RAW_TEXT,
    status="confirmed",
    staffing=ORVANE_STAFFING,
    created_at=at(2026, 12, 11, 10, 5),
    status_history=[
        s.StatusStep(status="needs_info", at=at(2026, 12, 11, 10, 5)),
        s.StatusStep(status="ready_to_staff", at=at(2026, 12, 11, 11, 2)),
        s.StatusStep(status="proposed", at=at(2026, 12, 11, 11, 30)),
        s.StatusStep(status="confirmed", at=at(2026, 12, 11, 11, 34)),
    ],
    pending_question=None,
    lines=ORVANE_LINES,
    conflicts=[],
    events=ORVANE_EVENTS,
)

# The Corwen request: a pilot extended by two weeks, back to proposed, with a conflict -------

CORWEN_REQUEST_ID = 102
CORWEN_STAFFING = s.Staffing(
    state="partially_staffed",
    seats_filled=0,
    seats_total=2,
    covered_fte_days=74.0,
    demand_fte_days=94.0,
)
CORWEN_PLAN_CHANGE = [
    s.FieldChange(
        line_id=262,
        line_label="Pilot team",
        field="end_date",
        before="2027-01-22",
        after="2027-02-05",
    )
]
CORWEN_CONFLICT = s.Conflict(
    assignment_id=571,
    person=OLIVER,
    start_date=date(2027, 1, 25),
    end_date=date(2027, 2, 5),
    conflicting_request_id=91,
    conflicting_request_title="Kalvero Industries: Predictive maintenance programme",
    conflicting_line_label="London rollout",
)


def corwen_assignment(
    assignment_id: int, person: s.PersonRef, start: date, end: date, status: s.AssignmentStatus
) -> s.LineAssignment:
    """Build a full-time assignment on the Corwen pilot.

    Args:
        assignment_id: Id of the assignment.
        person: The person assigned.
        start: First day, included.
        end: Last day, included.
        status: `confirmed` for the original pilot, `proposed` for its extension.

    Returns:
        The assignment.
    """
    return s.LineAssignment(
        assignment_id=assignment_id,
        person=person,
        start_date=start,
        end_date=end,
        fte=1.0,
        status=status,
    )


CORWEN_DETAIL = s.RequestDetail(
    request_id=CORWEN_REQUEST_ID,
    title="Corwen Retail: Store assistant pilot",
    customer=CORWEN,
    contract=CORWEN_CONTRACT,
    engagement_type="delivery",
    requested_by=TOM,
    raw_text=(
        "Corwen Retail pilot: two engineers full time for eight weeks from 30 November "
        "to build the store assistant."
    ),
    status="proposed",
    staffing=CORWEN_STAFFING,
    created_at=at(2026, 11, 5),
    status_history=[
        s.StatusStep(status="confirmed", at=at(2026, 11, 9)),
        s.StatusStep(status="proposed", at=at(2026, 12, 11, 14, 12)),
    ],
    pending_question=None,
    lines=[
        s.RequestLine(
            line_id=262,
            label="Pilot team",
            headcount=2,
            fte=1.0,
            start_date=date(2026, 11, 30),
            end_date=date(2027, 2, 5),
            region_code="UKI",
            remote_ok=False,
            skills=[s.LineSkill(skill_id=3, name="Agent design", required=True, min_level=2)],
            missing_fields=[],
            working_days=47,
            staffing=CORWEN_STAFFING,
            assignments=[
                corwen_assignment(548, OLIVER, date(2026, 11, 30), date(2027, 1, 22), "confirmed"),
                corwen_assignment(549, GRACE, date(2026, 11, 30), date(2027, 1, 22), "confirmed"),
                corwen_assignment(571, OLIVER, date(2027, 1, 25), date(2027, 2, 5), "proposed"),
                corwen_assignment(572, GRACE, date(2027, 1, 25), date(2027, 2, 5), "proposed"),
            ],
            uncovered=[
                s.UncoveredPeriod(start_date=date(2027, 1, 25), end_date=date(2027, 2, 5), fte=2.0)
            ],
        )
    ],
    conflicts=[CORWEN_CONFLICT],
    events=[
        s.Event(
            event_id=6,
            type="plan_changed",
            actor=s.Actor(full_name="Tom Gallagher", role="account_lead"),
            at=at(2026, 12, 11, 14, 12),
            summary="Tom changed the plan",
            text="The customer wants to extend the pilot by two weeks.",
            diff=CORWEN_PLAN_CHANGE,
        )
    ],
)

# Lists ----------------------------------------------------------------------------------

NOT_STAFFED_9 = s.Staffing(
    state="not_staffed", seats_filled=0, seats_total=9, covered_fte_days=0, demand_fte_days=900.0
)
REQUEST_LIST = s.RequestList(
    counts=s.QueueCounts(
        all=104,
        open=9,
        needs_info=1,
        to_staff=7,
        to_approve=1,
        open_seats=13,
        confirmed=96,
        cancelled=0,
        conflicts=1,
    ),
    requests=[
        s.RequestSummary(
            request_id=105,
            title="Orvane Energy: Load forecasting pilot",
            customer=ORVANE,
            engagement_type="delivery",
            status="confirmed",
            staffing=ORVANE_STAFFING,
            created_at=at(2026, 12, 11, 10, 5),
            start_date=date(2027, 2, 15),
            regions=["FR"],
            line_count=2,
            headcount_total=3,
            line_summaries=[
                s.LineSummary(
                    headcount=2, fte=1.0, start_date=date(2027, 3, 1), end_date=date(2027, 4, 30)
                ),
                s.LineSummary(
                    headcount=1, fte=0.5, start_date=date(2027, 2, 15), end_date=date(2027, 2, 26)
                ),
            ],
            missing_fields=[],
            conflict_count=0,
            open_seat_from=date(2027, 3, 1),
            last_event=s.LastEvent(
                type="confirmed",
                actor_name="Sofia Lindqvist",
                summary="Sofia confirmed the staffing",
                at=at(2026, 12, 11, 11, 34),
            ),
            pending_question=None,
        ),
        s.RequestSummary(
            request_id=CORWEN_REQUEST_ID,
            title="Corwen Retail: Store assistant pilot",
            customer=CORWEN,
            engagement_type="delivery",
            status="proposed",
            staffing=CORWEN_STAFFING,
            created_at=at(2026, 11, 5),
            start_date=date(2026, 11, 30),
            regions=["UKI"],
            line_count=1,
            headcount_total=2,
            line_summaries=[
                s.LineSummary(
                    headcount=2, fte=1.0, start_date=date(2026, 11, 30), end_date=date(2027, 2, 5)
                )
            ],
            missing_fields=[],
            conflict_count=1,
            open_seat_from=date(2027, 1, 25),
            last_event=s.LastEvent(
                type="plan_changed",
                actor_name="Tom Gallagher",
                summary="Tom changed the plan",
                at=at(2026, 12, 11, 14, 12),
            ),
            pending_question=None,
        ),
        s.RequestSummary(
            request_id=101,
            title="Halvane Motors: Factory copilot rollout",
            customer=s.CustomerRef(customer_id=46, name="Halvane Motors"),
            engagement_type="delivery",
            status="ready_to_staff",
            staffing=NOT_STAFFED_9,
            created_at=at(2026, 12, 5),
            start_date=date(2027, 1, 4),
            regions=["DACH"],
            line_count=3,
            headcount_total=9,
            line_summaries=[
                s.LineSummary(
                    headcount=4, fte=1.0, start_date=date(2027, 1, 4), end_date=date(2027, 5, 21)
                ),
                s.LineSummary(
                    headcount=3, fte=1.0, start_date=date(2027, 1, 4), end_date=date(2027, 5, 21)
                ),
                s.LineSummary(
                    headcount=2, fte=1.0, start_date=date(2027, 1, 4), end_date=date(2027, 5, 21)
                ),
            ],
            missing_fields=[],
            conflict_count=0,
            open_seat_from=date(2027, 1, 4),
            last_event=None,
            pending_question=None,
        ),
        s.RequestSummary(
            request_id=100,
            title="Tessaly Bank: credit memo assistant",
            customer=s.CustomerRef(customer_id=45, name="Tessaly Bank"),
            engagement_type="delivery",
            status="needs_info",
            staffing=s.Staffing(
                state="not_staffed",
                seats_filled=0,
                seats_total=None,
                covered_fte_days=0,
                demand_fte_days=None,
            ),
            created_at=at(2026, 12, 8),
            start_date=date(2027, 2, 1),
            regions=["NA"],
            line_count=1,
            headcount_total=None,
            line_summaries=[
                s.LineSummary(headcount=None, fte=None, start_date=date(2027, 2, 1), end_date=None)
            ],
            missing_fields=["Headcount", "Allocation", "End date"],
            conflict_count=0,
            open_seat_from=None,
            last_event=s.LastEvent(
                type="question_asked",
                actor_name="Sofia Lindqvist",
                summary="Sofia asked a question",
                at=at(2026, 12, 9, 9, 15),
            ),
            pending_question=s.PendingQuestion(
                text="How many people do you need, at what allocation, and until when?",
                asked_by="Sofia Lindqvist",
                asked_at=at(2026, 12, 9, 9, 15),
            ),
        ),
        s.RequestSummary(
            request_id=99,
            title="Halden Assurance: executive intro workshop",
            customer=s.CustomerRef(customer_id=44, name="Halden Assurance"),
            engagement_type="pre_sales",
            status="ready_to_staff",
            staffing=s.Staffing(
                state="not_staffed",
                seats_filled=0,
                seats_total=1,
                covered_fte_days=0,
                demand_fte_days=0.125,
            ),
            created_at=at(2026, 12, 9),
            start_date=date(2027, 1, 12),
            regions=["UKI"],
            line_count=1,
            headcount_total=1,
            line_summaries=[
                s.LineSummary(
                    headcount=1, fte=0.125, start_date=date(2027, 1, 12), end_date=date(2027, 1, 12)
                )
            ],
            missing_fields=[],
            conflict_count=0,
            open_seat_from=date(2027, 1, 12),
            last_event=None,
            pending_question=None,
        ),
    ],
)

# Model drafts ---------------------------------------------------------------------------

ANALYSIS = s.Analysis(
    title="Orvane Energy: Load forecasting pilot",
    lines=[
        s.DraftLine(
            label="Time series delivery",
            headcount=2,
            fte=1.0,
            start_date=date(2027, 3, 1),
            end_date=date(2027, 4, 30),
            region_code="FR",
            remote_ok=False,
            skills=[
                s.DraftSkill(
                    skill_id=4,
                    name="Forecasting",
                    required=True,
                    min_level=2,
                    matched_from="time series analysis",
                )
            ],
            source_quote=(
                "two people who know time series analysis, full time from 1 March to 30 April"
            ),
            missing_fields=[],
            question=None,
        ),
        s.DraftLine(
            label="Scoping",
            headcount=1,
            fte=None,
            start_date=None,
            end_date=None,
            region_code="FR",
            remote_ok=False,
            skills=[
                s.DraftSkill(
                    skill_id=19,
                    name="Use-case discovery",
                    required=True,
                    min_level=2,
                    matched_from="scope the work",
                )
            ],
            source_quote="someone part time to scope the work with their data team",
            missing_fields=["Allocation", "Start date", "End date"],
            question="When should the scoping start and end, and how many days a week?",
        ),
    ],
    ai=SMALL,
)

PLAN_CHANGE_DRAFT = s.PlanChangeDraft(proposal_id=12, diff=CORWEN_PLAN_CHANGE, ai=SMALL)

QUESTION_DRAFT = s.DraftText(
    text="How many people do you need, at what allocation, and until when?", ai=SMALL
)

GAP_EXPLANATION = s.DraftText(
    text=(
        "One of the two seats is open from 1 to 19 March: Inès Marchetti, the strongest "
        "forecasting specialist in France, only becomes free on 22 March."
    ),
    ai=SMALL,
)

# Candidates and options -------------------------------------------------------------------

FORECASTING_L3 = s.SkillMatch(skill_id=4, name="Forecasting", level=3, required=True, min_level=2)
FORECASTING_L2 = s.SkillMatch(skill_id=4, name="Forecasting", level=2, required=True, min_level=2)
CANDIDATES = s.CandidateList(
    line_id=267,
    start_date=date(2027, 3, 1),
    end_date=date(2027, 4, 30),
    working_days=44,
    hidden_out_of_region=5,
    candidates=[
        s.Candidate(
            person=BASTIEN,
            score=88,
            skill_matches=[FORECASTING_L2],
            free_days=44,
            total_days=44,
            free_fte=1.0,
            availability=[
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 1), end_date=date(2027, 3, 28), kind="free", free_fte=1
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 29),
                    end_date=date(2027, 3, 29),
                    kind="holiday",
                    free_fte=0,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 30),
                    end_date=date(2027, 4, 30),
                    kind="free",
                    free_fte=1,
                ),
            ],
        ),
        s.Candidate(
            person=INES,
            score=81,
            skill_matches=[
                FORECASTING_L3,
                s.SkillMatch(
                    skill_id=26, name="Energy and utilities", level=2, required=False, min_level=1
                ),
            ],
            free_days=29,
            total_days=44,
            free_fte=1.0,
            availability=[
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 19),
                    kind="booked",
                    free_fte=0,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 20),
                    end_date=date(2027, 3, 28),
                    kind="free",
                    free_fte=1,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 29),
                    end_date=date(2027, 3, 29),
                    kind="holiday",
                    free_fte=0,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 30),
                    end_date=date(2027, 4, 30),
                    kind="free",
                    free_fte=1,
                ),
            ],
        ),
        s.Candidate(
            person=KARIM,
            score=72,
            skill_matches=[FORECASTING_L2],
            free_days=34,
            total_days=44,
            free_fte=1.0,
            availability=[
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 1), end_date=date(2027, 3, 28), kind="free", free_fte=1
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 29),
                    end_date=date(2027, 3, 29),
                    kind="holiday",
                    free_fte=0,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 3, 30),
                    end_date=date(2027, 4, 11),
                    kind="free",
                    free_fte=1,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 4, 12),
                    end_date=date(2027, 4, 23),
                    kind="leave",
                    free_fte=0,
                ),
                s.AvailabilitySegment(
                    start_date=date(2027, 4, 24),
                    end_date=date(2027, 4, 30),
                    kind="free",
                    free_fte=1,
                ),
            ],
        ),
    ],
)


def proposed(person: s.PersonSummary, start: date, end: date) -> s.ProposedAssignment:
    """Build a full-time assignment of a staffing option.

    Args:
        person: The person proposed.
        start: First day, included.
        end: Last day, included.

    Returns:
        The proposed assignment.
    """
    return s.ProposedAssignment(
        person_id=person.person_id,
        full_name=person.full_name,
        start_date=start,
        end_date=end,
        fte=1.0,
    )


STAFFING_OPTIONS = s.StaffingOptions(
    proposal_id=11,
    options=[
        s.StaffingOption(
            key="A",
            title="Bastien for the whole period, Inès from 22 March",
            rationale=(
                "Puts the strongest specialist on the pilot as soon as she is free. One seat "
                "stays open for the first three weeks."
            ),
            coverage_pct=83,
            short_days=15.0,
            assignments=[
                proposed(BASTIEN, date(2027, 3, 1), date(2027, 4, 30)),
                proposed(INES, date(2027, 3, 22), date(2027, 4, 30)),
            ],
        ),
        s.StaffingOption(
            key="B",
            title="Bastien and Karim, Inès covers Karim's leave",
            rationale=(
                "Covers every day of the period with three people. The second seat changes "
                "hands twice, which costs a handover."
            ),
            coverage_pct=100,
            short_days=0.0,
            assignments=[
                proposed(BASTIEN, date(2027, 3, 1), date(2027, 4, 30)),
                proposed(KARIM, date(2027, 3, 1), date(2027, 4, 9)),
                proposed(INES, date(2027, 4, 12), date(2027, 4, 30)),
            ],
        ),
    ],
    ai=LARGE,
)

CONFLICT_FIX = s.ConflictFixDraft(
    proposal_id=13,
    changes=[
        s.ConflictFixChange(
            action="end",
            assignment_id=571,
            person=OLIVER,
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 5),
            fte=1.0,
        ),
        s.ConflictFixChange(
            action="add",
            assignment_id=None,
            person=s.PersonRef(person_id=233, full_name="Amelia Hughes", city="London"),
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 5),
            fte=1.0,
        ),
    ],
    rationale=(
        "Oliver starts the London rollout on 25 January. Amelia has the same skill and is "
        "free for the two extra weeks, so only that part changes."
    ),
    ai=LARGE,
)

# Leadership -----------------------------------------------------------------------------

KPIS = s.Kpis(
    as_of=date(2026, 12, 11),
    people_staffed=s.PeopleStaffed(
        people=312, fte=285.6, contracts=57, total_people=421, presales_people=6, presales_fte=3.1
    ),
    value_per_fte=s.ValuePerFte(
        month=date(2026, 12, 1),
        eur_per_fte=27150.0,
        value_eur_in_month=7754000.0,
        avg_fte=285.6,
        unstaffed_contracts=[
            s.UnstaffedContract(
                contract_id=90,
                customer_name="Halvane Motors",
                contract_name="Factory copilot rollout",
                value_eur=1600000,
            )
        ],
    ),
    unfilled_demand=s.UnfilledDemand(
        month=date(2027, 1, 1),
        by_region=[
            s.RegionDemand(region_code="DACH", name="DACH", fte=9.5),
            s.RegionDemand(region_code="FR", name="France", fte=2.5),
            s.RegionDemand(region_code="NA", name="North America", fte=2.4),
            s.RegionDemand(region_code="UKI", name="UK & Ireland", fte=2.0),
            s.RegionDemand(region_code="APAC", name="APAC", fte=0.8),
        ],
        lines_without_volume=1,
    ),
)

ASSISTANT_ANSWER = s.AssistantAnswer(
    answer=(
        "DACH has 9.5 FTE of unfilled demand in January. Almost all of it comes from one "
        "programme, Halvane Motors, which opens nine full-time seats on 4 January with "
        "nobody assigned yet."
    ),
    sources=["kpi_unfilled_demand_by_region"],
    ai=s.AssistantAiMeta(model="mistral-small-2603", latency_ms=2310, tool_calls=2),
)

AI_CALLS = [
    s.AiCall(
        ai_call_id=1,
        purpose="analyze_request",
        model="mistral-small-2603",
        latency_ms=1240,
        input_tokens=1830,
        output_tokens=412,
        tool_calls=0,
        succeeded=True,
        created_at=at(2026, 12, 11, 10, 4),
    ),
    s.AiCall(
        ai_call_id=2,
        purpose="staffing_options",
        model="mistral-large-4-0",
        latency_ms=4810,
        input_tokens=3960,
        output_tokens=655,
        tool_calls=0,
        succeeded=True,
        created_at=at(2026, 12, 11, 11, 28),
    ),
]
