from fastapi.testclient import TestClient


def test_aml_rules_page_is_served(client: TestClient) -> None:
    r = client.get("/aml-rules")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
