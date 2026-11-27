from fastapi.testclient import TestClient

from jarvis import server


def make_client(monkeypatch, tmp_path):
    monkeypatch.setattr(server.cfg, "web_password", "pw123")
    monkeypatch.setattr(server.cfg, "output_dir", tmp_path)
    c = TestClient(server.app)
    c.delete("/api/quiz/results", headers={"X-Jarvis-Key": "pw123"})
    return c


def test_quiz_submit_ranking_and_reset(monkeypatch, tmp_path):
    c = make_client(monkeypatch, tmp_path)
    page = c.get("/quiz/")
    assert "Protein-Quiz" in page.text and page.headers["cache-control"] == "no-cache"
    r = c.post("/api/quiz/submit", json={"name": " Lea ", "answers": [1, 1, 1, 0, 0], "seconds": 40})
    assert r.status_code == 200 and r.json() == {"score": 5, "total": 5, "counted": True, "place": 1, "players": 1}
    c.post("/api/quiz/submit", json={"name": "Tom", "answers": [1, 0, 1, 0, 0], "seconds": 30})
    c.post("/api/quiz/submit", json={"name": "Mia", "answers": [1, 0, 1, 0, 0], "seconds": 20})
    again = c.post("/api/quiz/submit", json={"name": "lea", "answers": [0, 0, 0, 0, 0]}).json()
    assert again["counted"] is False and again["place"] == 1

    assert c.get("/api/quiz/results").status_code == 401          # Ranking nur mit Passwort
    d = c.get("/api/quiz/results", headers={"X-Jarvis-Key": "pw123"}).json()
    assert [(r["place"], r["name"], r["score"]) for r in d["ranking"]] == [(1, "Lea", 5), (2, "Mia", 4), (3, "Tom", 4)]
    assert d["players"] == 3 and d["correct_percent"] == [100, 33, 100, 100, 100]

    assert c.delete("/api/quiz/results").status_code == 401
    c.delete("/api/quiz/results", headers={"X-Jarvis-Key": "pw123"})
    assert c.get("/api/quiz/results?key=pw123").json()["players"] == 0


def test_quiz_rejects_bad_input(monkeypatch, tmp_path):
    c = make_client(monkeypatch, tmp_path)
    assert c.post("/api/quiz/submit", json={"name": "   ", "answers": [1, 1, 1, 0, 0]}).status_code == 400
    assert c.post("/api/quiz/submit", json={"name": "Ana", "answers": [1, 1]}).status_code == 400
    assert c.post("/api/quiz/submit", json={"name": "Ana", "answers": [1, 1, 1, 0, 7]}).status_code == 400
    assert c.post("/api/quiz/submit", json={"quiz": "x", "name": "Ana", "answers": [1]}).status_code == 404
    assert c.post("/api/quiz/submit", json={"name": "x" * 31, "answers": [1, 1, 1, 0, 0]}).status_code == 422
