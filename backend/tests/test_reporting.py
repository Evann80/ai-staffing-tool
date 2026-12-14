"""Hand-calculated reporting, independent of the generated staffing plan."""

from datetime import date

import pytest

from app.api.routes.leadership import demand, value_per_fte

MARCH = date(2027, 3, 1)


def test_contract_value_and_gap(conn):
    # Reuse reference ids only. Two contracts, one staffed by a single half-time person.
    conn.execute("TRUNCATE contracts CASCADE")
    conn.execute("""
        INSERT INTO contracts (contract_id,customer_id,name,value_eur,start_date,end_date)
        VALUES (1,1,'One',45000,'2027-03-01','2027-04-30'),
               (2,1,'Two',80000,'2027-03-01','2027-03-31');
        INSERT INTO staffing_requests
            (request_id,customer_id,contract_id,engagement_type,requested_by,title,raw_text,status)
        VALUES (1,1,1,'delivery',3,'Pilot','Pilot','confirmed');
        INSERT INTO request_lines
            (line_id,request_id,label,headcount,fte,start_date,end_date,region_code)
        VALUES (1,1,'Pilot',2,1,'2027-03-01','2027-04-30','FR');
        INSERT INTO assignments (line_id,person_id,start_date,end_date,fte,status)
        VALUES (1,1,'2027-03-01','2027-04-30',0.5,'confirmed'),
               (1,2,'2027-03-01','2027-04-30',1,'proposed')
    """)
    report = value_per_fte(conn, MARCH)
    assert report.value_eur_in_month == 23000  # 23 of 45 weekdays
    assert report.avg_fte == 0.5
    assert report.eur_per_fte == 46000
    assert [r.contract_name for r in report.unstaffed_contracts] == ["Two"]
    france = demand(conn, MARCH).by_region[0]
    assert france.fte == 1.5
    assert [(d.request_id, d.title, d.fte) for d in france.drivers] == [(1, "Pilot", 1.5)]
    conn.execute("UPDATE assignments SET status='released'")
    assert value_per_fte(conn, MARCH).eur_per_fte is None


def test_unfilled_demand_moves_to_france_when_the_region_is_set(conn):
    conn.execute("TRUNCATE staffing_requests CASCADE")
    conn.execute("""
        INSERT INTO staffing_requests
            (request_id,customer_id,engagement_type,requested_by,title,raw_text,status)
        VALUES (1,1,'pre_sales',3,'Pilot','Pilot','needs_info'),
               (2,1,'pre_sales',3,'Cancelled','Cancelled','cancelled');
        INSERT INTO request_lines (line_id,request_id,label,headcount,fte,start_date,end_date)
        VALUES (1,1,'March',1,1,'2027-03-01','2027-03-31'),
               (2,1,'No dates',1,1,NULL,NULL),
               (3,1,'No volume',1,NULL,'2027-03-01','2027-03-31'),
               (4,1,'April',1,1,'2027-04-01','2027-04-30'),
               (5,2,'Cancelled',1,1,'2027-03-01','2027-03-31');
        INSERT INTO assignments (line_id,person_id,start_date,end_date,fte,status)
        VALUES (1,1,'2027-03-01','2027-03-31',1,'proposed'),
               (4,2,'2027-04-01','2027-04-30',0.5,'confirmed')
    """)
    before = demand(conn, MARCH)
    assert before.fte_without_region == 1  # 23 uncovered FTE-days / 23 weekdays
    assert len(before.by_region) == 5
    assert all(region.fte == 0 for region in before.by_region)
    assert before.lines_without_volume == 2
    assert demand(conn, date(2027, 4, 1)).fte_without_region == 0.5

    conn.execute("UPDATE request_lines SET region_code='FR' WHERE line_id=1")
    after = demand(conn, MARCH)
    assert after.fte_without_region == 0
    assert (after.by_region[0].region_code, after.by_region[0].fte) == ("FR", 1)
    assert len(after.by_region[0].drivers) == 1
    assert after.by_region[0].drivers[0].title == "Pilot"
    assert all(region.fte == 0 and not region.drivers for region in after.by_region[1:])
    assert after.lines_without_volume == 2


def test_reporting_permission_and_seed(conn):
    from fastapi import HTTPException

    from app.api.routes.leadership import get_kpis

    with pytest.raises(HTTPException) as exc:
        get_kpis(3)
    assert exc.value.status_code == 403
    result = get_kpis(2)
    assert result.people_staffed.people == 312
    assert result.people_staffed.fte == 288
    assert result.unfilled_demand.by_region[0].region_code == "DACH"
    assert result.unfilled_demand.lines_without_volume == 1
