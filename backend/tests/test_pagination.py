"""Server-side pagination: `?page=N&page_size=M` on the list endpoints that back the tables.

Without `page` an endpoint returns the whole list (dropdowns and the pipeline board rely on that); with it, one page
of the SAME ordered, filtered list plus the total count."""
import pytest

LISTS = {  # endpoint -> (query that narrows the list, field to check it with)
    "/api/employees": ({"employment_status": "active"}, lambda r: r["employment_status"] == "active"),
    "/api/candidates": ({"source": "referral"}, lambda r: r["source"] == "referral"),
    "/api/jobs": ({"status": "open"}, lambda r: r["status"] == "open"),
    "/api/departments": ({"search": "eng"}, lambda r: "eng" in (r["name"] + r["code"]).lower()),
    "/api/users": ({"status": "active"}, lambda r: r["status"] == "active"),
}


@pytest.mark.parametrize("path", LISTS)
def test_without_page_the_whole_list_is_returned(client, path):
    body = client.get(path).json()
    assert isinstance(body, list) and body


@pytest.mark.parametrize("path", LISTS)
def test_pages_are_consecutive_slices_of_the_full_list(client, path):
    full = [r["id"] for r in client.get(path).json()]
    size = 2
    seen = []
    for page in range(1, len(full) // size + 2):
        body = client.get(path, params={"page": page, "page_size": size}).json()
        assert body["total"] == len(full) and body["page"] == page and body["page_size"] == size
        assert len(body["items"]) <= size
        seen += [r["id"] for r in body["items"]]
    assert seen == full  # same order, nothing skipped or repeated


@pytest.mark.parametrize("path", LISTS)
def test_total_counts_only_rows_matching_the_filters(client, path):
    query, matches = LISTS[path]
    full = client.get(path, params=query).json()
    body = client.get(path, params={**query, "page": 1, "page_size": 100}).json()
    assert body["total"] == len(full) == len(body["items"])
    assert all(matches(r) for r in body["items"])


def test_sorting_is_applied_before_paging(client):
    params = {"sort": "title", "order": "asc", "page_size": 3}
    first = client.get("/api/jobs", params={**params, "page": 1}).json()["items"]
    second = client.get("/api/jobs", params={**params, "page": 2}).json()["items"]
    titles = [j["title"].lower() for j in first + second]
    assert titles == sorted(titles)


def test_page_past_the_end_is_empty_but_keeps_the_total(client):
    total = len(client.get("/api/employees").json())
    body = client.get("/api/employees", params={"page": 999, "page_size": 25}).json()
    assert body == {"items": [], "total": total, "page": 999, "page_size": 25}


def test_default_page_size(client):
    body = client.get("/api/employees", params={"page": 1}).json()
    assert body["page_size"] == 25 and len(body["items"]) == min(25, body["total"])


@pytest.mark.parametrize("params", [{"page": 0}, {"page": -1}, {"page": "x"}, {"page": 1, "page_size": 0},
                                    {"page": 1, "page_size": 101}, {"page": 1_000_001}])
def test_invalid_paging_values_are_rejected(client, params):
    assert client.get("/api/employees", params=params).status_code == 422


@pytest.mark.parametrize("path", ["/api/employees", "/api/jobs"])
def test_unknown_department_filter_gives_an_empty_page(client, path):
    params = {"department_id": "not-an-id"}
    assert client.get(path, params=params).json() == []
    assert client.get(path, params={**params, "page": 1}).json() == {"items": [], "total": 0, "page": 1, "page_size": 25}


def test_paging_does_not_bypass_permissions(as_role):
    employee = as_role("employee")
    for path in LISTS:
        assert employee.get(path, params={"page": 1}).status_code == 403
