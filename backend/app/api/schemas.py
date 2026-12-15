"""Request and response models shared by the API and the generated frontend types.

The following conventions apply across the API.

- The backend computes coverage, completeness, scores, conflicts, counters and KPIs.
- Dates are ISO strings (`2027-03-01`). Both ends of a period are included.
- A line's `fte` is the fraction of a full-time schedule requested per person.
  Aggregates across people can exceed one FTE.
- In a request line, `null` means the information is missing.
- Model-assisted drafts include the model name and latency in `ai`.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["account_lead", "staffing_manager", "leadership"]
EngagementType = Literal["delivery", "pre_sales"]
RequestStatus = Literal[
    "submitted", "needs_info", "ready_to_staff", "proposed", "confirmed", "cancelled"
]
AssignmentStatus = Literal["proposed", "confirmed", "released"]
StaffingState = Literal["not_staffed", "partially_staffed", "fully_staffed"]
Queue = Literal[
    "all", "open", "needs_info", "to_staff", "to_approve", "open_seats", "confirmed", "cancelled"
]
EventType = Literal[
    "submitted",
    "question_asked",
    "question_answered",
    "answer_pending",
    "proposed",
    "confirmed",
    "plan_changed",
    "status_changed",
    "cancelled",
    "concession_proposed",
    "concession_accepted",
    "concession_declined",
    "concession_reverted",
]
ConcessionStatus = Literal["pending", "expired", "accepted", "declined", "reverted"]
# "level" lowers one mandatory skill by one level. "split" shares a full-time seat
# between two half-time roles that keep every level.
ConcessionKind = Literal["level", "split"]
# Names of the levels stored in person_skills.level and line_skills.min_level.
SKILL_LEVELS = {1: "Working", 2: "Advanced", 3: "Expert"}
AvailabilityKind = Literal["free", "partly_booked", "booked", "leave", "holiday"]
ConflictFixAction = Literal["extend", "end", "add"]
Seniority = Literal["junior", "mid", "senior", "principal"]


# Shared ---------------------------------------------------------------------------------


class AiMeta(BaseModel):
    """Model name and elapsed time for a successful generation."""

    model: str
    latency_ms: int


class Staffing(BaseModel):
    """How much of a request or of a line is staffed. Computed, never stored.

    Only confirmed assignments count. The state follows the days covered, so two people
    who cover eight weeks out of ten are "partially staffed" with no seat fully filled.
    """

    state: StaffingState
    seats_filled: int = Field(description="Seats covered on every working day of their line.")
    seats_total: int | None = Field(
        description="Seats asked for. Null when a headcount is missing."
    )
    covered_fte_days: float = Field(description="Working days covered, weighted by FTE.")
    demand_fte_days: float | None = Field(
        description="Headcount x FTE x working days. Null when volume or dates are missing."
    )


class RequestStatusChange(BaseModel):
    """Answer to an action on a request: its status after the action."""

    request_id: int
    status: RequestStatus
    warning: str | None = Field(default=None, description="Date checks on the submitted lines.")


class TextIn(BaseModel):
    """A free text typed by the user. It is data for the model, never an instruction."""

    text: str = Field(min_length=1, max_length=4000)


class DraftText(BaseModel):
    """A clarification question or gap summary with optional model attribution."""

    text: str
    ai: AiMeta | None


# Reference data -------------------------------------------------------------------------


class Meta(BaseModel):
    """What the front end needs before anything else."""

    app_name: str
    today: date = Field(description="Current date, or the explicit reference day of a pinned demo.")


class User(BaseModel):
    """An application account, listed in the "View as" selector."""

    user_id: int
    full_name: str
    role: Role


class Region(BaseModel):
    """A staffing region."""

    region_code: str
    name: str


class Country(BaseModel):
    """A country with a calendar available for customer work."""

    country_code: str
    name: str


class Skill(BaseModel):
    """A skill of the official list."""

    skill_id: int
    name: str
    category: str


class NewCustomerIn(BaseModel, extra="forbid", str_strip_whitespace=True):
    """Customer details supplied by the account lead who will own the customer."""

    name: str = Field(min_length=1, max_length=200)
    industry: str = Field(min_length=1, max_length=200)
    country_code: str = Field(min_length=2, max_length=2)


class NewContractIn(BaseModel, extra="forbid", str_strip_whitespace=True):
    """Commercial terms for a selected customer, in euros over an inclusive period."""

    name: str = Field(min_length=1, max_length=200)
    value_eur: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    start_date: date
    end_date: date


class CustomerRef(BaseModel):
    """A customer, as shown inside another object."""

    customer_id: int
    name: str


class Customer(CustomerRef):
    """A customer, as listed when choosing one for a new request."""

    industry: str
    country_code: str
    region_code: str


class ContractRef(BaseModel):
    """A contract, as shown inside another object."""

    contract_id: int
    name: str
    value_eur: float
    start_date: date | None = None
    end_date: date | None = None


class Contract(ContractRef):
    """A contract, as listed when choosing one for a new request."""

    start_date: date
    end_date: date


# People ---------------------------------------------------------------------------------


class PersonRef(BaseModel):
    """A person, as shown inside another object."""

    person_id: int
    full_name: str
    city: str


class PersonSummary(PersonRef):
    """A person, as shown in a list of candidates."""

    job_title: str
    seniority: Seniority
    country_code: str
    region_code: str


class PersonSkill(BaseModel):
    """A skill of a person, with their level from 1 (working) to 3 (expert)."""

    skill_id: int
    name: str
    category: str
    level: int


class DateRange(BaseModel):
    """A period, both days included."""

    start_date: date
    end_date: date


class PersonAssignment(BaseModel):
    """An assignment, seen from the person."""

    assignment_id: int
    request_id: int
    request_title: str
    line_label: str
    start_date: date
    end_date: date
    fte: float
    status: AssignmentStatus


class WeekLoad(BaseModel):
    """The confirmed FTE of a person in one week."""

    week_start: date = Field(description="The Monday of the week.")
    booked_fte: float


class PersonDetail(PersonSummary):
    """Everything the person drawer shows."""

    bio: str
    capacity_fte: float
    skills: list[PersonSkill]
    time_off: list[DateRange]
    assignments: list[PersonAssignment]
    load: list[WeekLoad] = Field(description="One entry per week of the period asked for.")


# Requests: lists ------------------------------------------------------------------------


class LineSummary(BaseModel):
    """The volume of one line, enough to write "2 x 1.0 FTE, 1 Mar to 30 Apr"."""

    headcount: int | None
    fte: float | None
    start_date: date | None
    end_date: date | None


class LastEvent(BaseModel):
    """The latest event of a request, in one phrase."""

    type: EventType
    actor_name: str
    summary: str
    at: datetime


class PendingQuestion(BaseModel):
    """A question of the Staffing Manager that the account lead has not answered yet."""

    text: str
    asked_by: str
    asked_at: datetime


class RequestSummary(BaseModel):
    """A request, as one row of a list."""

    request_id: int
    title: str
    account_lead: User = Field(description="Current customer owner, who can answer questions.")
    customer: CustomerRef
    engagement_type: EngagementType
    status: RequestStatus
    staffing: Staffing
    created_at: datetime
    start_date: date | None = Field(description="Earliest start of its lines.")
    regions: list[str] = Field(description="Region codes of its lines.")
    line_count: int
    headcount_total: int | None = Field(description="Null when a headcount is missing.")
    line_summaries: list[LineSummary]
    missing_fields: list[str] = Field(description='Labels to display, such as "End date".')
    conflict_count: int = Field(description="Assignments that double-book someone.")
    open_seat_from: date | None = Field(description="First day with a seat not covered.")
    last_event: LastEvent | None
    pending_question: PendingQuestion | None
    concession_pending: bool = Field(
        description="A change to the need awaits the account lead's decision."
    )


class QueueCounts(BaseModel):
    """Number of requests in each queue, for the tabs and filters."""

    all: int
    open: int = Field(description="submitted, needs_info, ready_to_staff and proposed.")
    needs_info: int
    to_staff: int = Field(description="ready_to_staff.")
    to_approve: int = Field(description="proposed.")
    open_seats: int = Field(description="confirmed with seats still open.")
    confirmed: int
    cancelled: int
    conflicts: int = Field(description="Requests with at least one conflict.")


class RequestList(BaseModel):
    """The requests of one queue, with the counters of every queue."""

    counts: QueueCounts
    requests: list[RequestSummary]


class QueueTriage(BaseModel):
    """The open requests by what they need next, as request ids in queue order."""

    full_team: list[int] = Field(description="Every need has a team covering its whole period.")
    trade_off: list[int] = Field(description="At least one need cannot be covered as written.")
    awaiting_lead: list[int] = Field(
        description="Details are missing or a proposed change awaits the account lead."
    )


# Requests: detail -----------------------------------------------------------------------


class LineSkill(BaseModel):
    """A skill a line requires (`required`) or would like to have."""

    skill_id: int
    name: str
    required: bool
    min_level: int


class LineAssignment(BaseModel):
    """A person on a line for a period."""

    assignment_id: int
    person: PersonRef
    start_date: date
    end_date: date
    fte: float
    status: AssignmentStatus


class UncoveredPeriod(BaseModel):
    """A period of a line where some of the FTE asked for has nobody."""

    start_date: date
    end_date: date
    fte: float = Field(description="The FTE missing over the period.")


class Evidence(BaseModel):
    """Verbatim excerpt from a person's profile, checked by code against the biography."""

    person_id: int
    quote: str


class SplitPart(BaseModel):
    """One of the two half-time roles of a split, with the mandatory skills it owns."""

    label: str
    fte: float
    skills: list[LineSkill] = Field(description="Mandatory skills of this role, levels unchanged.")
    people: int = Field(description="People who could hold this role when it was computed.")


class SharedExcerpt(BaseModel):
    """Profile excerpt as the account lead reads it: the words, never the person."""

    quote: str
    role: int | None = Field(
        default=None, description="Split only: 1 or 2, the half-time role the excerpt supports."
    )


class LineConcession(BaseModel):
    """The latest change to the need offered on a line, shown identically to both roles.

    A staffing manager sends it and the customer's account lead decides. The coverage is
    a projection made when it was sent. Nobody is reserved before the manager confirms
    a team. After an accepted split, both half-time lines carry the same concession.
    """

    proposal_id: int
    line_id: int = Field(description="Line the concession was sent on.")
    variant_id: str = Field(description="Matches the computed variant it was sent from.")
    status: ConcessionStatus = Field(
        description="Expired means the request changed before the account lead decided."
    )
    kind: ConcessionKind
    skill_id: int | None = Field(default=None, description="Level only: the lowered skill.")
    skill_name: str | None = None
    from_level: int | None = Field(default=None, description="Level required before.")
    to_level: int | None = Field(
        default=None, description="One level lower. The skill stays mandatory."
    )
    parts: list[SplitPart] = Field(
        default_factory=list, description="Split only: the two half-time roles."
    )
    covered_fte_days: float = Field(description="Projected coverage with the concession.")
    demand_fte_days: float
    uncovered: list[UncoveredPeriod] = Field(description="Periods still open in the projection.")
    note: str = Field(description="Risk stated by the staffing manager.")
    condition: str | None = Field(
        description="Customer commitment the account lead must confirm before accepting."
    )
    evidence: list[SharedExcerpt]
    reason: str | None = Field(
        default=None, description="Why the account lead declined, when they said so."
    )
    sent_by: str
    team_available: bool | None = Field(
        default=None,
        description="Pending: the projected team is unchanged. Accepted: a team exists "
        "for the changed need. Null in lists and once people are assigned.",
    )
    can_revert: bool = Field(
        description="Accepted and nobody assigned yet: the account lead can restore the need."
    )


class RequestLine(BaseModel):
    """One group of people asked for, with who is on it and what is not covered."""

    line_id: int
    label: str
    headcount: int | None
    fte: float | None
    start_date: date | None
    end_date: date | None
    region_code: str | None
    remote_ok: bool
    skills: list[LineSkill]
    missing_fields: list[str] = Field(description='Labels to display, such as "End date".')
    working_days: int | None = Field(
        description="Weekdays of the period minus the holidays of the customer's country."
    )
    staffing: Staffing
    assignments: list[LineAssignment]
    uncovered: list[UncoveredPeriod]
    outdated_bookings: bool = Field(
        description="A change of plan left confirmed bookings outside the dates or above "
        "the FTE of this line. Confirmation replaces them with the proposed team or releases them."
    )
    concession: LineConcession | None = None


class Conflict(BaseModel):
    """A capacity, leave or holiday conflict. Only project overlaps have a request id."""

    assignment_id: int
    person: PersonRef
    start_date: date = Field(description="First day of the overlap.")
    end_date: date = Field(description="Last day of the overlap.")
    conflicting_request_id: int | None
    conflicting_request_title: str
    conflicting_line_label: str


class FieldChange(BaseModel):
    """One field that changed, or would change, with its value before and after."""

    line_id: int | None
    line_label: str | None
    field: str
    before: str | None
    after: str | None


class Actor(BaseModel):
    """Who did something."""

    full_name: str
    role: Role


class Event(BaseModel):
    """One entry of the activity feed of a request."""

    event_id: int
    type: EventType
    actor: Actor | None = Field(description="Null when the application did it.")
    at: datetime
    summary: str
    text: str | None = Field(description="The question, the answer or the change of plan typed.")
    diff: list[FieldChange]


class StatusStep(BaseModel):
    """One step of the status timeline."""

    status: RequestStatus
    at: datetime


class ConfirmationGap(UncoveredPeriod):
    """Work that would still be open on one need after confirmation."""

    line_id: int


class ConfirmationCoverage(BaseModel):
    """Coverage across all lines if the manager confirms the proposed assignments."""

    covered_fte_days: float
    remaining_fte_days: float
    gaps: list[ConfirmationGap] = Field(default_factory=list)


class RequestDetail(BaseModel):
    """Everything the request page shows, for the account lead and the Staffing Manager."""

    request_id: int
    event_id: int | None = Field(description="Latest request event at the time of this review.")
    title: str
    account_lead: User = Field(description="Current customer owner, who can answer questions.")
    customer: CustomerRef
    contract: ContractRef | None = Field(description="Null for pre-sales work.")
    contract_warnings: list[str] = Field(
        default_factory=list,
        description="Current needs outside the contract. Advisory only, including after booking.",
    )
    engagement_type: EngagementType
    requested_by: User
    raw_text: str
    status: RequestStatus
    staffing: Staffing
    confirmation_coverage: ConfirmationCoverage | None = Field(
        description="Null without a team to confirm, with conflicts or with unknown demand."
    )
    created_at: datetime
    status_history: list[StatusStep]
    pending_question: PendingQuestion | None
    lines: list[RequestLine]
    conflicts: list[Conflict]
    events: list[Event]


# Account lead: new request, answers, change of plan ---------------------------------------


class AnalyzeIn(BaseModel):
    """The text of a new request, before it is turned into lines."""

    customer_id: int
    contract_id: int | None
    engagement_type: EngagementType
    raw_text: str = Field(min_length=1, max_length=4000)


class DraftSkill(BaseModel):
    """A skill of the official list that the model matched to the words of the request."""

    skill_id: int
    name: str
    required: bool
    min_level: int
    matched_from: str = Field(description="The words of the request that led to this skill.")


class DraftLine(BaseModel):
    """A line proposed by the model, to be checked and completed by the account lead."""

    label: str
    headcount: int | None
    fte: float | None
    start_date: date | None
    end_date: date | None
    region_code: str | None
    remote_ok: bool
    skills: list[DraftSkill]
    source_quote: str = Field(description="The part of the request the line comes from.")
    missing_fields: list[str] = Field(description="Decided by code, not by the model.")
    question: str | None = Field(description="The question to ask for the missing fields.")
    warning: str | None = Field(
        default=None, description="Past or out-of-contract dates requiring review."
    )


class Analysis(BaseModel):
    """Editable needs from an audited model call, before request creation."""

    title: str
    lines: list[DraftLine]
    ai: AiMeta


class LineSkillIn(BaseModel):
    """A skill of a line, as sent when a request is submitted."""

    skill_id: int
    required: bool = True
    min_level: int = Field(default=1, ge=1, le=3)


class LineIn(BaseModel):
    """A line, as sent when a request is submitted. Null means not known yet."""

    label: str
    headcount: int | None = Field(default=None, gt=0)
    fte: float | None = Field(default=None, gt=0, le=1)
    start_date: date | None = None
    end_date: date | None = None
    region_code: str | None = None
    remote_ok: bool = False
    skills: list[LineSkillIn]


class NewRequestIn(BaseModel):
    """A request submitted by an account lead, after checking the lines."""

    customer_id: int
    contract_id: int | None
    engagement_type: EngagementType
    title: str
    raw_text: str
    lines: list[LineIn] = Field(min_length=1)


class LineAnswerIn(BaseModel):
    """The fields of one line that an answer fills in. Fields left out do not change."""

    line_id: int
    skills: list[LineSkillIn] = Field(default_factory=list)
    headcount: int | None = Field(default=None, gt=0)
    fte: float | None = Field(default=None, gt=0, le=1)
    start_date: date | None = None
    end_date: date | None = None
    region_code: str | None = None
    remote_ok: bool = False


class AnswerIn(BaseModel):
    """The answer of an account lead to a question: completed fields and a note."""

    lines: list[LineAnswerIn]
    note: str | None = None
    keep_open: bool = Field(
        default=False, description="The note postpones the answer. Ignored if a field changes."
    )


class AnswerDraft(BaseModel):
    """Structured field edits detected in an account lead's reply, awaiting confirmation."""

    lines: list[LineAnswerIn] = Field(default_factory=list)
    diff: list[FieldChange] = Field(default_factory=list)
    keep_open: bool = Field(default=False, description="The lead will answer later.")
    ai: AiMeta | None = None


class ManualPlanChange(BaseModel):
    """Reviewed line edits also work without a model key."""

    line_id: int
    start_date: date | None = None
    end_date: date | None = None
    headcount: int | None = Field(default=None, gt=0, le=10000)
    fte: float | None = Field(default=None, gt=0, le=1)
    remote_ok: bool | None = None


class PlanChangeDraft(BaseModel):
    """Saved field changes awaiting approval, from manual edits or a free-text request."""

    proposal_id: int
    diff: list[FieldChange]
    ai: AiMeta | None
    warning: str | None = None


# Staffing Manager: candidates, options, proposals -----------------------------------------


class SkillMatch(BaseModel):
    """A skill asked by the line, with the level of the candidate (0 when they lack it)."""

    skill_id: int
    name: str
    level: int
    required: bool
    min_level: int


class AvailabilitySegment(BaseModel):
    """A stretch of days where a candidate has the same availability."""

    start_date: date
    end_date: date
    kind: AvailabilityKind
    free_fte: float


class Candidate(BaseModel):
    """A person who could staff a line, with a score computed by code."""

    person: PersonSummary
    score: int = Field(description="0 to 100: skills and levels, region, share of days free.")
    skill_matches: list[SkillMatch]
    free_days: int = Field(description="Working days of the period with enough FTE free.")
    partial_days: int = Field(
        description="Working days with some free FTE below the requested rate."
    )
    total_days: int = Field(description="Working days of the period.")
    free_fte: float = Field(description="Lowest free FTE on the days the person is free.")
    availability: list[AvailabilitySegment] = Field(
        description="Contiguous segments that cover the whole period, for the bar."
    )


class CandidateList(BaseModel):
    """The ranked candidates of a line over a period."""

    line_id: int
    start_date: date
    end_date: date
    working_days: int
    hidden_out_of_region: int = Field(
        description="Matching people in other regions, hidden unless include_remote is true."
    )
    candidates: list[Candidate]


class ProposedAssignment(BaseModel):
    """One assignment of a staffing option."""

    person_id: int
    full_name: str
    start_date: date
    end_date: date
    fte: float


class PersonFit(BaseModel):
    """Read-only check for one person, including people outside the ranking."""

    event_id: int | None
    candidate: Candidate
    blockers: list[str]
    assignment: ProposedAssignment | None
    replaces: list[str] = Field(
        description="Names on the current proposal or, if none, the confirmed schedule."
    )
    enable_remote: bool


class ProposePersonIn(BaseModel):
    """Version and remote preference reviewed by the manager."""

    event_id: int | None
    include_remote: bool = False


ManualWarningKind = Literal["skill_gap", "remote", "partial", "no_capacity", "redundant"]


class ManualWarning(BaseModel):
    """One warning on a manually composed team. Only a skill gap prevents staging."""

    kind: ManualWarningKind
    message: str


class ManualMemberPreview(BaseModel):
    """Server-computed slots and warnings for one person in a manual team."""

    person: PersonSummary
    skill_matches: list[SkillMatch]
    assignments: list[ProposedAssignment]
    covered_fte_days: float
    warnings: list[ManualWarning] = Field(default_factory=list)


class ManualPreviewIn(BaseModel):
    """Ordered people chosen manually to preview a custom team on one line."""

    person_ids: list[int] = Field(min_length=1, max_length=20)


class ManualPreviewOut(BaseModel):
    """Conflict-free schedule, coverage and warnings computed for a manual team."""

    line_id: int
    event_id: int | None
    members: list[ManualMemberPreview]
    assignments: list[ProposedAssignment]
    coverage_pct: int
    covered_fte_days: float
    demand_fte_days: float
    short_days: float
    uncovered: list[UncoveredPeriod] = Field(default_factory=list)
    replaces: list[str] = Field(
        default_factory=list,
        description="Names on the current proposal or, if none, the confirmed schedule.",
    )
    enables_remote: bool
    warnings: list[ManualWarning] = Field(default_factory=list)
    can_stage: bool


class ManualAssignmentIn(BaseModel):
    """One reviewed assignment slot in a manually composed team."""

    person_id: int = Field(strict=True, gt=0)
    start_date: date
    end_date: date
    fte: float = Field(gt=0, le=1)


class ManualStageIn(BaseModel):
    """Reviewed manual team staged as a draft on one request line."""

    event_id: int | None
    include_remote: bool = False
    assignments: list[ManualAssignmentIn] = Field(min_length=1, max_length=100)


class StaffingOption(BaseModel):
    """One way to staff a line, calculated by code and optionally explained by Mistral.

    The figures (`coverage_pct`, `short_days`) are recomputed by code from the assignments.
    """

    key: str
    title: str
    rationale: str
    handover: str = Field(
        default="", description="Who takes over from whom, computed by code. Empty if nobody."
    )
    coverage_pct: int
    short_days: float = Field(description="FTE-days of the line that stay uncovered.")
    uncovered: list[UncoveredPeriod] = Field(default_factory=list)
    assignments: list[ProposedAssignment]
    evidence: list[Evidence] = Field(default_factory=list)


class ConcessionVariant(BaseModel):
    """One change to the need that would unlock a line nobody can staff as requested.

    Code computes every figure and nobody is reserved. A lowered skill stays mandatory.
    A split keeps every level and the daily volume.
    """

    key: str
    variant_id: str = Field(description="Stable id to send back, whatever the A to C order.")
    kind: ConcessionKind
    skill_id: int | None = Field(default=None, description="Level only: the lowered skill.")
    skill_name: str | None = None
    from_level: int | None = None
    to_level: int | None = None
    parts: list[SplitPart] = Field(
        default_factory=list, description="Split only: the two half-time roles."
    )
    covered_fte_days: float = Field(description="Projected coverage with the concession.")
    demand_fte_days: float
    uncovered: list[UncoveredPeriod]
    assignments: list[ProposedAssignment] = Field(
        description="Projected team, in the order of `parts` for a split. Managers only."
    )


class ConcessionAdvice(BaseModel):
    """Mistral's reading of the profiles behind the computed variants.

    Code checks every quote against the biography before returning it.
    """

    key: str | None = Field(description="Recommended variant. Null when the model abstains.")
    evidence: list[Evidence]
    risk: str = Field(description="What stays unverified, or why no variant is recommended.")
    question: str | None = Field(description="Safeguard to ask the customer for.")
    ai: AiMeta


class Alternatives(BaseModel):
    """What a manager can put to the account lead when no team meets the need as written."""

    blocker: str | None = Field(description="Why no alternative is offered, when none is.")
    variants: list[ConcessionVariant] = Field(description="At most three, lowered levels first.")
    advice: ConcessionAdvice | None = Field(
        default=None, description="Asked automatically when variants exist. Null if it failed."
    )
    advice_issue: str | None = Field(
        default=None, description="Why no advice is shown. The variants stay usable."
    )


class StaffingOptions(BaseModel):
    """A preview with a retry reason if generation failed or availability changed."""

    proposal_id: int
    options: list[StaffingOption]
    generating: bool = False
    issue: Literal["failed", "stale"] | None = None
    ai: AiMeta | None
    alternatives: Alternatives | None = Field(
        default=None, description="Computed only when the line's own policy yields no team."
    )


class ApplyProposalIn(BaseModel):
    """Which option of a proposal to apply. Leave out for a proposal without options."""

    option_key: str | None = None
    condition_confirmed: bool = Field(
        default=False,
        description="The account lead confirms the customer condition attached to a concession.",
    )


class RejectProposalIn(BaseModel, str_strip_whitespace=True):
    """Optional reason for discarding a proposal. Recorded for a declined concession."""

    reason: str | None = Field(default=None, max_length=500)


class ConfirmStaffingIn(BaseModel):
    """Request version displayed with the assignments under review."""

    event_id: int = Field(strict=True, gt=0)


class ProposalOutcome(BaseModel):
    """What happened to a proposal, and the status of its request afterwards."""

    proposal_id: int
    outcome: Literal["applied", "rejected", "reverted"]
    request_id: int
    status: RequestStatus


class SendConcessionIn(BaseModel, str_strip_whitespace=True):
    """The concession a manager sends after checking the evidence and stating the risk.

    Only the variant is chosen here. Levels, roles and coverage are recomputed by the server.
    """

    event_id: int | None = Field(description="Request version shown with the variants.")
    variant_id: str = Field(max_length=200)
    note: str = Field(min_length=1, max_length=1000, description="Risk for the account lead.")
    condition: str | None = Field(
        default=None,
        max_length=500,
        description="Customer commitment the account lead must confirm to accept.",
    )
    evidence: list[Evidence] = Field(default_factory=list, max_length=5)


class ConflictFixChange(BaseModel):
    """One change that would resolve a conflict."""

    action: ConflictFixAction
    assignment_id: int | None = Field(description="The assignment changed. Null for `add`.")
    person: PersonRef
    start_date: date
    end_date: date
    fte: float


class ConflictFixDraft(BaseModel):
    """A proposed replacement for the first conflicting period of a request."""

    proposal_id: int
    changes: list[ConflictFixChange]
    rationale: str
    ai: AiMeta | None = Field(
        default=None, description="Set when Mistral chose between several eligible people."
    )
    evidence: list[Evidence] = Field(
        default_factory=list, description="Profile excerpts behind that choice, checked by code."
    )


class ConflictReplaceIn(BaseModel):
    """Manual replacement chosen by the manager for one conflicting date window."""

    event_id: int = Field(strict=True, gt=0)
    assignment_id: int = Field(strict=True, gt=0)
    start_date: date
    end_date: date
    person_id: int = Field(strict=True, gt=0)
    include_remote: bool = False


# Leadership -----------------------------------------------------------------------------


class PeopleStaffed(BaseModel):
    """KPI 1: people staffed on customer contracts on the as-of date."""

    people: int
    fte: float
    contracts: int = Field(description="Contracts with at least one person staffed.")
    total_people: int
    presales_people: int = Field(description="People on pre-sales work, counted apart.")
    presales_fte: float


class UnstaffedContract(BaseModel):
    """An active contract with nobody staffed in the month."""

    contract_id: int
    customer_name: str
    contract_name: str
    value_eur: float


class ValuePerFte(BaseModel):
    """KPI 2: contract value per staffed FTE, over a month."""

    month: date = Field(description="First day of the month.")
    eur_per_fte: float | None = Field(description="Null when nobody is staffed.")
    value_eur_in_month: float
    avg_fte: float
    unstaffed_contracts: list[UnstaffedContract]


class RegionDemandDriver(BaseModel):
    """One active request contributing to a region's unfilled FTE in the reporting month."""

    request_id: int
    title: str
    customer_name: str
    fte: float


class RegionDemand(BaseModel):
    """Unfilled demand of one region, in FTE."""

    region_code: str
    name: str
    fte: float
    drivers: list[RegionDemandDriver] = Field(default_factory=list)


class UnfilledDemand(BaseModel):
    """KPI 3: unfilled demand by region for the month after the as-of date."""

    month: date = Field(description="First day of the month.")
    by_region: list[RegionDemand]
    fte_without_region: float = Field(
        description="Unfilled FTE for the month on lines with no region specified."
    )
    lines_without_volume: int = Field(
        description="Active lines missing dates or volume across all months."
    )


class Kpis(BaseModel):
    """The three KPIs of the dashboard, each read from one SQL view."""

    as_of: date
    people_staffed: PeopleStaffed
    value_per_fte: ValuePerFte
    unfilled_demand: UnfilledDemand


# Assistants -----------------------------------------------------------------------------

Lever = Literal["enable_remote", "shift_dates", "concession", "ask_lead"]


class ChatMessage(BaseModel, str_strip_whitespace=True):
    """One turn of a short conversation with an assistant. The front end holds the history."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ToolUse(BaseModel):
    """One read-only function Mistral called, with the arguments validated by code."""

    name: str
    arguments: dict[str, str | int | bool | None]


class SuggestedPeriod(BaseModel):
    """The single day and month an answer is about, when the dashboard shows another."""

    as_of: date
    month: date = Field(description="First day of the month.")


class LeadershipAskIn(BaseModel):
    """A question about the KPIs, with the period the dashboard currently shows."""

    as_of: date
    month: date = Field(description="Any date in the contract value month shown.")
    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=50,
        description="Oldest first, ending with the question (1,000 characters at most). "
        "The server keeps the last six messages and 1,000 characters of each.",
    )


class LeadershipAskOut(BaseModel):
    """An answer built only from aggregated KPI tools. No tool returns a person."""

    answer: str
    tools_used: list[ToolUse] = Field(description="Calls that ran, in order.")
    suggested_period: SuggestedPeriod | None = Field(
        default=None,
        description="Computed by code from the tool arguments. Null when the answer covers "
        "the period shown or several periods.",
    )
    ai: AiMeta


class ExploreLineIn(BaseModel):
    """A question about the trade-offs on one request line."""

    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=50,
        description="Oldest first, ending with the question (1,000 characters at most). "
        "The server keeps the last six messages and 1,000 characters of each.",
    )


class ExploreLineOut(BaseModel):
    """An answer built from read-only simulations on the line. Nothing is changed."""

    answer: str
    tools_used: list[ToolUse] = Field(description="Simulations that ran, in order.")
    suggested_levers: list[Lever] = Field(
        default_factory=list,
        description="Shortcuts worth showing, computed by code from the simulations: a "
        "lever is listed only when its simulation improves coverage. Never applied "
        "automatically.",
    )
    ai: AiMeta


# Audit ----------------------------------------------------------------------------------


class AiCall(BaseModel):
    """One model call, as recorded in the audit trail."""

    ai_call_id: int
    purpose: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    tool_calls: int
    succeeded: bool
    created_at: datetime
