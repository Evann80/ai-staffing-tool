"""The Leadership assistant: five aggregated tools checked against the KPI views."""

import json
from datetime import date

import pytest
from fake_mistral import calls, sent, text, tool_results
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import kpis
from app.ai import leadership
from app.ai.client import ToolError, ToolRun
from app.ai.leadership import (
    Day,
    Demand,
    Month,
    Reference,
    Snapshot,
    Trend,
    contract_value_metrics,
    headcount_snapshot,
    monthly_trend,
    unfilled_demand,
    utilization_by_region,
)
from app.api import schemas as s
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
leader = TestClient(app, headers={"X-User-Id": "2"})
lead = TestClient(app, headers={"X-User-Id": "3"})

TODAY = date(2026, 12, 11)
DECEMBER = date(2026, 12, 1)  # 23 weekdays
JANUARY = date(2027, 1, 1)  # 21 weekdays
MARCH = date(2027, 3, 1)  # 23 weekdays
ASK = {
    "as_of": "2026-12-11",
    "month": "2026-12-01",
    "messages": [{"role": "user", "content": "Which region is the most utilized?"}],
}


@pytest.fixture
def ref(conn) -> Reference:
    first, last = conn.execute("SELECT min(day), max(day) FROM calendar").fetchone()
    regions = dict(conn.execute("SELECT region_code, name FROM regions ORDER BY name"))
    return Reference(regions, first, last)


def test_headcount_snapshot_reads_the_people_staffed_view(conn, ref):
    people, total, fte, contracts, presales = conn.execute(
        """SELECT people, total_people, fte, contracts, presales_people
           FROM people_staffed WHERE day = %s""",
        (TODAY,),
    ).fetchone()
    report = headcount_snapshot(conn, ref, Snapshot(as_of=TODAY))
    assert report["region"] == "All regions"
    assert (report["people"], report["total_people"]) == (people, total)
    assert (report["contracts"], report["presales_people"]) == (contracts, presales)
    assert report["fte"] == round(float(fte), 2)
    assert report["allocation_pct"] == round(100 * people / total, 1)
    assert report["people_not_staffed"] == total - people
    # Each person is based in one region, so the regional snapshots add up to the view.
    regional = [
        headcount_snapshot(conn, ref, Snapshot(as_of=TODAY, region_code=code))
        for code in ref.regions
    ]
    assert [r["region"] for r in regional] == list(ref.regions.values())
    assert sum(r["people"] for r in regional) == people
    assert sum(r["total_people"] for r in regional) == total
    assert sum(r["presales_people"] for r in regional) == presales
    assert sum(r["fte"] for r in regional) == pytest.approx(float(fte), abs=0.03)


def test_utilization_by_region_counts_people_where_they_are_based(conn, ref):
    # Count from the base tables, without the view the tool reads.
    staffed = dict(
        conn.execute(
            """SELECT c.region_code, count(DISTINCT a.person_id)
               FROM assignments a
               JOIN request_lines l USING (line_id)
               JOIN staffing_requests r USING (request_id)
               JOIN people p USING (person_id)
               JOIN countries c USING (country_code)
               WHERE a.status = 'confirmed' AND r.status <> 'cancelled'
                 AND r.contract_id IS NOT NULL AND %s BETWEEN a.start_date AND a.end_date
               GROUP BY c.region_code""",
            (TODAY,),
        )
    )
    based = dict(
        conn.execute(
            """SELECT region_code, count(*) FROM people JOIN countries USING (country_code)
               GROUP BY region_code"""
        )
    )
    report = utilization_by_region(conn, ref, Day(as_of=TODAY))
    regions = report["regions"]
    assert len(regions) == 5
    people, total = sum(staffed.values()), sum(based.values())
    assert report["all_regions"] == {
        "people_staffed": people,
        "total_people": total,
        "people_not_staffed": total - people,
        "allocation_pct": round(100 * people / total, 1),
    }
    for region in regions:
        code = region["region_code"]
        assert region["people_staffed"] == staffed.get(code, 0)
        assert region["total_people"] == based[code]
        assert region["people_not_staffed"] == based[code] - staffed.get(code, 0)
        assert region["allocation_pct"] == round(100 * staffed.get(code, 0) / based[code], 1)
    shares = [region["allocation_pct"] for region in regions]
    assert shares == sorted(shares, reverse=True)
    assert regions[0]["name"] == "DACH"  # The seed staffs DACH the most.


def test_contract_value_metrics_read_the_monthly_contracts_view(conn, ref):
    value, fte_days = conn.execute(
        """SELECT sum(month_value) FILTER (WHERE fte_days > 0), sum(fte_days)
           FROM monthly_contracts WHERE month = %s""",
        (DECEMBER,),
    ).fetchone()
    report = contract_value_metrics(conn, ref, Month(month=date(2026, 12, 15)))
    assert (report["month"], report["label"]) == ("2026-12-01", "December 2026")
    assert report["month_value_eur"] == round(value)
    assert report["avg_fte"] == round(float(fte_days) / 23, 2)
    assert report["eur_per_fte"] == pytest.approx(float(value) / (float(fte_days) / 23), abs=0.5)
    assert report["unstaffed_contracts"] == [] and report["unstaffed_contracts_count"] == 0
    # Each customer is based in one region, so the regional figures add up too.
    regional = [kpis.value_per_fte(conn, DECEMBER, code) for code in ref.regions]
    assert float(sum(r.value_eur_in_month for r in regional)) == pytest.approx(float(value))
    assert float(sum(r.avg_fte for r in regional)) == pytest.approx(float(fte_days) / 23)


def test_contract_value_metrics_list_contracts_nobody_is_staffed_on(conn, ref):
    unstaffed = conn.execute(
        """SELECT customer_name, contract_name, value_eur FROM monthly_contracts
           WHERE month = %s AND fte_days = 0 ORDER BY value_eur DESC, contract_id""",
        (MARCH,),
    ).fetchall()
    report = contract_value_metrics(conn, ref, Month(month=MARCH))
    assert report["unstaffed_contracts_count"] == len(unstaffed) == 3
    assert report["unstaffed_contracts"] == [
        {"customer": customer, "contract": contract, "value_eur": round(value)}
        for customer, contract, value in unstaffed
    ]


def test_unfilled_demand_reads_the_view_by_region_customer_and_skill(conn, ref):
    by_region = dict(
        conn.execute(
            """SELECT region_code, sum(missing_fte) FROM unfilled_demand
               WHERE day >= %s AND day < %s AND region_code IS NOT NULL
               GROUP BY region_code""",
            (JANUARY, date(2027, 2, 1)),
        )
    )
    expected = {
        name: round(float(by_region.get(code, 0)) / 21, 2) for code, name in ref.regions.items()
    }
    total = float(sum(by_region.values())) / 21

    report = unfilled_demand(conn, ref, Demand(month=JANUARY))
    assert (report["label"], report["group_by"]) == ("January 2027", "region")
    assert report["total_fte"] == round(total, 2)
    assert {entry["label"]: entry["fte"] for entry in report["entries"]} == expected
    assert report["entries"][0]["label"] == "DACH"  # The seed leaves DACH short in January.

    dach = unfilled_demand(conn, ref, Demand(month=JANUARY, region_code="DACH"))
    assert dach["total_fte"] == expected["DACH"]
    assert dach["entries"] == [{"label": "DACH", "fte": expected["DACH"]}]
    # Company-wide counts would read as regional under a region filter: they are left out.
    assert (report["fte_without_region"], report["incomplete_lines_any_month"]) == (0, 1)
    assert "fte_without_region" not in dach and "incomplete_lines_any_month" not in dach

    customers = unfilled_demand(conn, ref, Demand(month=JANUARY, group_by="customer"))
    sizes = [entry["fte"] for entry in customers["entries"]]
    assert 0 < len(sizes) <= 10 and sizes == sorted(sizes, reverse=True)
    assert customers["total_fte"] == report["total_fte"]
    # A line has one customer, so the complete ranking adds up to the regional total.
    ranking = kpis.unfilled_by(conn, JANUARY, "customer", limit=1000)
    assert float(sum(fte for _, fte in ranking)) == pytest.approx(total)
    # The model is told when the ten entries are not the whole ranking.
    assert len(ranking) > 10 and customers["more_entries_not_shown"] is True
    assert report["more_entries_not_shown"] is dach["more_entries_not_shown"] is False

    skills = unfilled_demand(conn, ref, Demand(month=JANUARY, region_code="DACH", group_by="skill"))
    assert skills["total_fte"] == expected["DACH"] and 0 < len(skills["entries"]) <= 10


def test_the_model_may_ask_about_every_month_of_the_calendar(ref):
    months = leadership._months(ref)
    assert (months[0], months[-1]) == (
        {"month": "2025-01-01", "label": "January 2025"},
        {"month": "2028-12-01", "label": "December 2028"},
    )
    assert len(months) == 48


def test_a_line_with_two_mandatory_skills_counts_under_both(conn, ref):
    # Hand-made month: 23 weekdays in March 2027, of which 10 from 1 to 12 March.
    conn.execute("TRUNCATE staffing_requests CASCADE")
    conn.execute("""
        INSERT INTO staffing_requests
            (request_id,customer_id,engagement_type,requested_by,title,raw_text,status)
        VALUES (1,1,'pre_sales',3,'Pilot','Pilot','ready_to_staff');
        INSERT INTO request_lines
            (line_id,request_id,label,headcount,fte,start_date,end_date,region_code)
        VALUES (1,1,'Two skills',2,0.5,'2027-03-01','2027-03-31','FR'),
               (2,1,'One skill',1,0.5,'2027-03-01','2027-03-12','DACH');
        INSERT INTO line_skills (line_id,skill_id,required,min_level)
        VALUES (1,1,true,2), (1,2,true,1), (1,3,false,1), (2,1,true,3)
    """)
    everywhere = unfilled_demand(conn, ref, Demand(month=MARCH, group_by="skill"))
    assert everywhere["total_fte"] == 1.22  # 1 FTE in France + 0.5 FTE on 10 of 23 days
    assert everywhere["entries"] == [
        {"label": "Retrieval-augmented generation", "fte": 1.22},
        {"label": "Agent design", "fte": 1.0},
    ]
    france = unfilled_demand(conn, ref, Demand(month=MARCH, region_code="FR", group_by="skill"))
    assert france["total_fte"] == 1.0
    assert [entry["fte"] for entry in france["entries"]] == [1.0, 1.0]
    customers = unfilled_demand(conn, ref, Demand(month=MARCH, group_by="customer"))
    assert customers["entries"] == [{"label": "Dunmark Power", "fte": 1.22}]
    # Each region brings its own ranking, so that the first entries of the whole company
    # are never credited to the region with the largest gap.
    assert everywhere["largest_entries_in_each_region"] == {
        "APAC": [],
        "DACH": [{"label": "Retrieval-augmented generation", "fte": 0.22}],
        "France": [
            {"label": "Agent design", "fte": 1.0},
            {"label": "Retrieval-augmented generation", "fte": 1.0},
        ],
        "North America": [],
        "UK & Ireland": [],
    }
    assert "largest_entries_in_each_region" not in france


def test_monthly_trend_repeats_the_monthly_tools_for_at_most_six_months(conn, ref):
    months = monthly_trend(conn, ref, Trend(start_month=DECEMBER, end_month=date(2027, 5, 20)))
    assert [row["month"] for row in months["months"]] == [
        "2026-12-01",
        "2027-01-01",
        "2027-02-01",
        "2027-03-01",
        "2027-04-01",
        "2027-05-01",
    ]
    for row in months["months"][:2]:
        month = date.fromisoformat(row["month"])
        value = contract_value_metrics(conn, ref, Month(month=month))
        assert (row["eur_per_fte"], row["avg_fte"]) == (value["eur_per_fte"], value["avg_fte"])
        demand = unfilled_demand(conn, ref, Demand(month=month))
        assert row["unfilled_fte"] == demand["total_fte"]
        assert row["fte_without_region"] == demand["fte_without_region"]

    dach = monthly_trend(
        conn, ref, Trend(start_month=JANUARY, end_month=JANUARY, region_code="DACH")
    )
    demand = unfilled_demand(conn, ref, Demand(month=JANUARY, region_code="DACH"))
    assert dach["region"] == "DACH" and len(dach["months"]) == 1
    assert dach["months"][0]["unfilled_fte"] == demand["total_fte"]
    assert dach["months"][0]["avg_fte"] == round(
        float(kpis.value_per_fte(conn, JANUARY, "DACH").avg_fte), 2
    )


def test_value_per_weekday_sets_the_calendar_apart_from_the_staffing(conn, ref):
    # One contract of EUR 440,000 over the 44 weekdays of December and January, with one
    # person at half time throughout: only the number of weekdays changes between months.
    conn.execute("TRUNCATE contracts, staffing_requests CASCADE")
    conn.execute("""
        INSERT INTO contracts (contract_id,customer_id,name,value_eur,start_date,end_date)
        VALUES (1,1,'Steady',440000,'2026-12-01','2027-01-31');
        INSERT INTO staffing_requests
            (request_id,customer_id,contract_id,engagement_type,requested_by,title,raw_text,status)
        VALUES (1,1,1,'delivery',3,'Steady','Steady','confirmed');
        INSERT INTO request_lines
            (line_id,request_id,label,headcount,fte,start_date,end_date,region_code)
        VALUES (1,1,'Half time',1,0.5,'2026-12-01','2027-01-31','FR');
        INSERT INTO assignments (line_id,person_id,fte,start_date,end_date,status)
        VALUES (1,1,0.5,'2026-12-01','2027-01-31','confirmed')
    """)
    trend = monthly_trend(conn, ref, Trend(start_month=DECEMBER, end_month=date(2027, 2, 1)))
    figures = [
        (row["weekdays"], row["avg_fte"], row["eur_per_fte"], row["eur_per_fte_per_weekday"])
        for row in trend["months"]
    ]
    assert figures == [
        (23, 0.5, 460_000, 20_000),  # 23 of 44 weekdays: EUR 230,000 for half a person
        (21, 0.5, 420_000, 20_000),
        (20, 0.0, None, None),  # The contract is over: there is no ratio to report.
    ]
    december = contract_value_metrics(conn, ref, Month(month=DECEMBER))
    assert (december["weekdays"], december["eur_per_fte_per_weekday"]) == (23, 20_000)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        (headcount_snapshot, Snapshot(as_of=date(1999, 1, 1))),
        (headcount_snapshot, Snapshot(as_of=TODAY, region_code="MARS")),
        (utilization_by_region, Day(as_of=date(2099, 1, 1))),
        (contract_value_metrics, Month(month=date(1999, 1, 1))),
        (unfilled_demand, Demand(month=JANUARY, region_code="fr")),
        (monthly_trend, Trend(start_month=DECEMBER, end_month=date(2027, 6, 1))),
        (monthly_trend, Trend(start_month=JANUARY, end_month=DECEMBER)),
        (monthly_trend, Trend(start_month=DECEMBER, end_month=JANUARY, region_code="EMEA")),
    ],
)
def test_tools_check_their_arguments_before_reading_postgres(tool, arguments):
    ref = Reference({"FR": "France", "DACH": "DACH"}, date(2026, 1, 1), date(2027, 12, 31))
    # There is no connection: a tool that queried first would crash instead of refusing.
    with pytest.raises(ToolError):
        tool(None, ref, arguments)


def test_tool_arguments_cannot_name_a_person_or_another_grouping():
    with pytest.raises(ValidationError):
        Demand(month=JANUARY, group_by="person")
    with pytest.raises(ValidationError):
        Snapshot(as_of=TODAY, person="Karim Haddad")
    offered = leadership.tools(None, None)
    assert [tool.name for tool in offered] == [
        "get_headcount_snapshot",
        "get_utilization_by_region",
        "get_contract_value_metrics",
        "get_unfilled_demand",
        "get_monthly_trend",
    ]
    fields = {name for tool in offered for name in tool.arguments.model_fields}
    assert fields == {"as_of", "region_code", "month", "group_by", "start_month", "end_month"}


def test_no_tool_returns_a_person(conn, ref):
    results = [
        headcount_snapshot(conn, ref, Snapshot(as_of=TODAY)),
        headcount_snapshot(conn, ref, Snapshot(as_of=TODAY, region_code="FR")),
        utilization_by_region(conn, ref, Day(as_of=TODAY)),
        contract_value_metrics(conn, ref, Month(month=MARCH)),
        monthly_trend(conn, ref, Trend(start_month=DECEMBER, end_month=MARCH)),
        *[
            unfilled_demand(conn, ref, Demand(month=JANUARY, group_by=group))
            for group in ("region", "customer", "skill")
        ],
    ]
    # Without ensure_ascii, a name like Anaïs would be escaped and never found.
    output = json.dumps(results, ensure_ascii=False)
    names = [name for (name,) in conn.execute("SELECT full_name FROM people")]
    assert len(names) > 400
    assert not [name for name in names if name in output]


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ([], None),
        ([Day(as_of=TODAY), Month(month=date(2026, 12, 20))], None),
        # The demand card shows the month after as_of: January is already on screen.
        ([Demand(month=JANUARY)], None),
        ([Demand(month=DECEMBER)], (TODAY, DECEMBER)),
        ([Demand(month=MARCH)], (TODAY, MARCH)),
        ([Snapshot(as_of=date(2027, 3, 8), region_code="FR")], (date(2027, 3, 8), DECEMBER)),
        ([Day(as_of=date(2027, 3, 8)), Month(month=date(2027, 3, 8))], (date(2027, 3, 8), MARCH)),
        ([Demand(month=JANUARY), Demand(month=MARCH)], None),
        ([Day(as_of=TODAY), Day(as_of=date(2027, 3, 8))], None),
        ([Demand(month=JANUARY), Trend(start_month=DECEMBER, end_month=MARCH)], None),
    ],
)
def test_suggested_period_is_the_single_period_the_tools_read(arguments, expected):
    body = s.LeadershipAskIn(**ASK)
    runs = [ToolRun("tool", item, {}) for item in arguments]
    period = leadership._suggested_period(body, runs)
    assert (period and (period.as_of, period.month)) == expected


def test_only_leadership_and_staffing_managers_may_ask(conn):
    assert TestClient(app).post("/api/kpis/ask", json=ASK).status_code == 401
    assert lead.post("/api/kpis/ask", json=ASK).status_code == 403
    # Both other roles pass the role check and stop at the missing Mistral key.
    assert leader.post("/api/kpis/ask", json=ASK).status_code == 503
    assert manager.post("/api/kpis/ask", json=ASK).status_code == 503
    assert leader.post("/api/kpis/ask", json={**ASK, "messages": []}).status_code == 422
    assert leader.post("/api/kpis/ask", json={**ASK, "as_of": "1999-01-01"}).status_code == 422
    assert conn.execute("SELECT count(*) FROM ai_calls").fetchone() == (0,)


def test_ask_answers_from_tool_results_and_audits_the_conversation(database, mistral):
    requested = [
        ("get_utilization_by_region", {"as_of": "2026-12-11"}),
        # February, when the dashboard shows the demand of January.
        ("get_unfilled_demand", {"month": "2027-02-01", "group_by": "region"}),
        ("get_headcount_snapshot", {"as_of": "2026-12-11", "region_code": "PARIS"}),
        ("get_staff_directory", {"city": "Paris"}),
    ]
    mistral.side_effect = [calls(*requested), text("DACH is the most utilized region.")]
    response = leader.post("/api/kpis/ask", json=ASK)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "answer": "DACH is the most utilized region.",
        "tools_used": [
            {"name": "get_utilization_by_region", "arguments": {"as_of": "2026-12-11"}},
            {
                "name": "get_unfilled_demand",
                "arguments": {"month": "2027-02-01", "region_code": None, "group_by": "region"},
            },
        ],
        "suggested_period": {"as_of": "2026-12-11", "month": "2027-02-01"},
        "ai": {"model": "mistral-medium-2604", "latency_ms": response.json()["ai"]["latency_ms"]},
    }
    first = sent(mistral, 0)
    assert [tool["function"]["name"] for tool in first["tools"]] == [
        "get_headcount_snapshot",
        "get_utilization_by_region",
        "get_contract_value_metrics",
        "get_unfilled_demand",
        "get_monthly_trend",
    ]
    question = json.loads(first["messages"][-1]["content"])
    assert question["question"] == "Which region is the most utilized?"
    assert question["context"]["demand_month"] == "2027-01-01"
    assert [region["region_code"] for region in question["context"]["regions"]] == [
        "APAC",
        "DACH",
        "FR",
        "NA",
        "UKI",
    ]
    utilization, demand, wrong_region, unknown_tool = tool_results(mistral)
    assert utilization["regions"][0]["name"] == "DACH"
    assert demand["entries"][0]["label"] == "DACH"
    assert wrong_region == {"error": "Unknown region_code. Use one of: APAC, DACH, FR, NA, UKI."}
    assert unknown_tool["error"].startswith("Unknown tool.")
    assert database.execute(
        """SELECT request_id, purpose, model, input_tokens, output_tokens, tool_calls, succeeded
           FROM ai_calls"""
    ).fetchall() == [(None, "leadership_ask", "mistral-medium-2604", 200, 20, 4, True)]


def test_a_staffing_manager_may_ask_and_keeps_the_period_shown(database, mistral):
    mistral.side_effect = [text("I can only report aggregated staffing figures.")]
    body = {**ASK, "messages": [{"role": "user", "content": "Is Karim Haddad on leave in April?"}]}
    response = manager.post("/api/kpis/ask", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["tools_used"] == [] and response.json()["suggested_period"] is None
    assert database.execute("SELECT tool_calls, succeeded FROM ai_calls").fetchall() == [(0, True)]
