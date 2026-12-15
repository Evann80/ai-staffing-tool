"""Calculate confirmed and projected staffing on the customer's working days."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import groupby

from psycopg import Connection

from app.api.schemas import (
    ConfirmationCoverage,
    ConfirmationGap,
    LineIn,
    RequestLine,
    Staffing,
    UncoveredPeriod,
)

type Workdays = list[tuple[date, Decimal]]


def booked_days(conn: Connection, request_ids: list[int]) -> dict[int, Workdays]:
    """Read the daily allocation of each line in one query, including empty days.

    Args:
        conn: Open database connection.
        request_ids: Requests visible to the caller.

    Returns:
        Ordered working days and confirmed FTE, grouped by line.
    """
    rows = conn.execute(
        """
        SELECT l.line_id, d.day, coalesce(sum(a.fte), 0)
        FROM request_lines l
        JOIN staffing_requests r USING (request_id)
        JOIN customers c USING (customer_id)
        JOIN calendar d ON d.day BETWEEN l.start_date AND l.end_date
        LEFT JOIN holidays h ON h.country_code = c.country_code AND h.day = d.day
        LEFT JOIN assignments a ON a.line_id = l.line_id AND a.status = 'confirmed'
                               AND d.day BETWEEN a.start_date AND a.end_date
        WHERE l.request_id = ANY(%s) AND d.is_weekday AND h.day IS NULL
        GROUP BY l.line_id, d.day
        ORDER BY l.line_id, d.day
        """,
        (request_ids,),
    )
    days = defaultdict(list)
    for line_id, day, fte in rows:
        days[line_id].append((day, fte))
    return days


def outdated_lines(conn: Connection, request_ids: list[int]) -> set[int]:
    """Find lines whose confirmed bookings no longer fit the need after a change of plan.

    A change of plan edits the need at once and leaves its bookings in force until
    the manager confirms. A line is outdated when, on any weekday, it holds a booking
    outside its dates or more confirmed FTE than it asks for. It is also outdated when a
    change approved since the last confirmation leaves more people booked together than
    seats, or somebody booked from another region: dates and FTE alone cannot show it.

    Args:
        conn: Open database connection.
        request_ids: Requests to check.

    Returns:
        Ids of the lines whose bookings must be replaced or released at confirmation.
    """
    rows = conn.execute(
        """
        SELECT l.line_id
        FROM request_lines l
        JOIN assignments a ON a.line_id = l.line_id AND a.status = 'confirmed'
        JOIN calendar d ON d.is_weekday AND d.day BETWEEN a.start_date AND a.end_date
        WHERE l.request_id = ANY(%s)
        GROUP BY l.line_id, d.day
        HAVING d.day NOT BETWEEN l.start_date AND l.end_date
            OR sum(a.fte) > l.headcount * l.fte
        UNION
        SELECT l.line_id
        FROM request_lines l
        JOIN assignments a ON a.line_id = l.line_id AND a.status = 'confirmed'
        JOIN people p USING (person_id)
        JOIN countries home ON home.country_code = p.country_code
        JOIN request_events e ON e.request_id = l.request_id AND e.type = 'plan_changed'
        CROSS JOIN jsonb_to_recordset(e.diff)
            AS change(line_id integer, field text)
        WHERE l.request_id = ANY(%s) AND change.line_id = l.line_id
          AND NOT EXISTS (SELECT 1 FROM request_events later
                          WHERE later.request_id = e.request_id
                            AND later.type = 'confirmed' AND later.event_id > e.event_id)
          AND CASE change.field
                  WHEN 'headcount' THEN l.headcount < (
                      SELECT count(DISTINCT peer.person_id) FROM assignments peer
                      WHERE peer.line_id = l.line_id AND peer.status = 'confirmed'
                        AND peer.start_date <= a.end_date AND peer.end_date >= a.start_date)
                  WHEN 'region_code' THEN NOT l.remote_ok AND home.region_code <> l.region_code
                  WHEN 'remote_ok' THEN NOT l.remote_ok AND home.region_code <> l.region_code
              END
        """,
        (request_ids, request_ids),
    )
    return {line_id for (line_id,) in rows}


def line_coverage(
    line: LineIn | RequestLine, days: Workdays
) -> tuple[Staffing, list[UncoveredPeriod]]:
    """Cap coverage per day and merge identical gaps across consecutive working days.

    Args:
        line: Demand per seat and number of seats.
        days: Customer working days with allocated FTE.

    Returns:
        Coverage and the periods where demand exceeds staffing.
    """
    staffing = Staffing(
        state="not_staffed",
        seats_filled=0,
        seats_total=line.headcount,
        covered_fte_days=0,
        demand_fte_days=None,
    )
    if None in (line.headcount, line.fte, line.start_date, line.end_date):
        return staffing, []

    per_seat = Decimal(str(line.fte))
    daily_demand = per_seat * line.headcount
    staffing.demand_fte_days = float(daily_demand * len(days))
    if not days:
        return staffing, []

    # A surplus on one day cannot fill a gap on another.
    covered = [min(daily_demand, booked) for _, booked in days]
    staffing.covered_fte_days = float(sum(covered))
    staffing.seats_filled = int(min(covered) // per_seat)
    if min(covered) == daily_demand:
        staffing.state = "fully_staffed"
    elif any(covered):
        staffing.state = "partially_staffed"

    return staffing, uncovered_periods(daily_demand, days)


def uncovered_periods(daily_demand: Decimal, days: Workdays) -> list[UncoveredPeriod]:
    """Group equal gaps on consecutive customer working days for a plan or actual bookings.

    Args:
        daily_demand: FTE needed across all seats.
        days: Ordered working days and the FTE allocated on each day.

    Returns:
        Inclusive date ranges with positive missing FTE.
    """
    gaps = []
    for missing, group in groupby(days, key=lambda row: max(daily_demand - row[1], 0)):
        if missing:
            period = list(group)
            gaps.append(
                UncoveredPeriod(start_date=period[0][0], end_date=period[-1][0], fte=missing)
            )
    return gaps


def request_coverage(lines: list[Staffing]) -> Staffing:
    """Combine line coverage without assuming an unknown volume is zero.

    Args:
        lines: One staffing result per line.

    Returns:
        Total staffing, with unknown totals preserved.
    """
    seats = [line.seats_total for line in lines]
    demand = [line.demand_fte_days for line in lines]
    state = "not_staffed"
    if lines and all(line.state == "fully_staffed" for line in lines):
        state = "fully_staffed"
    elif any(line.covered_fte_days for line in lines):
        state = "partially_staffed"

    # The database stores FTE to three decimal places.
    return Staffing(
        state=state,
        seats_filled=sum(line.seats_filled for line in lines),
        seats_total=None if None in seats else sum(seats),
        covered_fte_days=round(sum(line.covered_fte_days for line in lines), 3),
        demand_fte_days=None if None in demand else round(sum(demand), 3),
    )


def confirmation_coverage(
    lines: list[RequestLine], days: dict[int, Workdays]
) -> ConfirmationCoverage | None:
    """Mirror confirmation, which replaces bookings on lines with a proposal or outdated bookings.

    Args:
        lines: All lines on the request under review.
        days: Confirmed allocations by line, including empty customer working days.

    Returns:
        Projected totals and gaps by need, or None if confirmation would change
        nothing or the demand is unknown. An outdated line without a proposed team
        is projected empty, because confirmation releases its bookings.
    """
    projected = []
    gaps = []
    has_proposal = False
    for line in lines:
        staffing, uncovered = line.staffing, line.uncovered
        team = [a for a in line.assignments if a.status == "proposed"]
        if team or line.outdated_bookings:
            has_proposal = True
            proposed_days = []
            for day, _ in days.get(line.line_id, []):
                daily_fte = Decimal(0)
                for assignment in team:
                    if assignment.start_date <= day <= assignment.end_date:
                        daily_fte += Decimal(str(assignment.fte))
                proposed_days.append((day, daily_fte))
            staffing, uncovered = line_coverage(line, proposed_days)
        projected.append(staffing)
        gaps.extend(ConfirmationGap(line_id=line.line_id, **gap.model_dump()) for gap in uncovered)

    if not has_proposal:
        return None
    total = request_coverage(projected)
    if total.demand_fte_days is None:
        return None
    return ConfirmationCoverage(
        covered_fte_days=total.covered_fte_days,
        remaining_fte_days=round(total.demand_fte_days - total.covered_fte_days, 3),
        gaps=gaps,
    )
