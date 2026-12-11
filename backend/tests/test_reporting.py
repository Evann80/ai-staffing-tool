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
    assert demand(conn, MARCH).by_region[0].fte == 1.5
    conn.execute("UPDATE assignments SET status='released'")
    assert value_per_fte(conn, MARCH).eur_per_fte is None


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
