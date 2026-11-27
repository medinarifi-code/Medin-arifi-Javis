"""Schul-Quiz unter /quiz/: Schüler senden ohne Passwort ihre Antworten, die Lehrkraft sieht das Ranking
(mit JARVIS-Passwort, über den normalen Passwortschutz von /api/)."""

from __future__ import annotations

import json
import threading

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from .db import quiz_results
from .server import PUBLIC, app, core

# Richtige Antworten (0 = A, 1 = B, 2 = C). Die Fragen selbst stehen in static/quiz/index.html.
ANSWER_KEYS = {"protein": [1, 1, 1, 0, 0]}
MAX_ENTRIES = 300          # pro Quiz, schützt vor Spam
PUBLIC.add("/api/quiz/submit")
_lock = threading.Lock()


class QuizSubmit(BaseModel):
    quiz: str = Field(default="protein", max_length=40)
    name: str = Field(min_length=1, max_length=30)
    answers: list[int] = Field(min_length=1, max_length=20)
    seconds: float = Field(default=0, ge=0, le=36000)


def _key(quiz: str) -> list[int]:
    if quiz not in ANSWER_KEYS:
        raise HTTPException(404, "Unbekanntes Quiz")
    return ANSWER_KEYS[quiz]


def _clean(name: str) -> str:
    name = " ".join("".join(ch for ch in name if ch.isprintable()).split())
    if not name:
        raise HTTPException(400, "Bitte gib einen Namen ein")
    return name


def _ranked(quiz: str) -> list[dict]:
    db = core().db
    rows = db.q(select(quiz_results).where(quiz_results.c.quiz == quiz)
                .order_by(quiz_results.c.score.desc(), quiz_results.c.seconds, quiz_results.c.created))
    out, place = [], 0
    for i, r in enumerate(rows):
        if i == 0 or (r["score"], r["seconds"]) != (rows[i - 1]["score"], rows[i - 1]["seconds"]):
            place = i + 1
        out.append({"place": place, "name": r["name"], "score": r["score"], "total": r["total"],
                    "seconds": round(r["seconds"], 1), "answers": json.loads(r["answers"] or "[]"),
                    "created": r["created"]})
    return out


@app.post("/api/quiz/submit")
def quiz_submit(body: QuizSubmit):
    key = _key(body.quiz)
    if len(body.answers) != len(key) or any(a not in (0, 1, 2) for a in body.answers):
        raise HTTPException(400, "Ungültige Antworten")
    name = _clean(body.name)
    score = sum(a == k for a, k in zip(body.answers, key))
    db = core().db
    with _lock:
        taken = db.one(select(quiz_results.c.id).where(quiz_results.c.quiz == body.quiz,
                                                       func.lower(quiz_results.c.name) == name.lower()))
        counted = taken is None
        if counted:
            count = db.one(select(func.count()).select_from(quiz_results).where(quiz_results.c.quiz == body.quiz))
            if count and list(count.values())[0] >= MAX_ENTRIES:
                raise HTTPException(429, "Das Ranking ist voll")
            db.add(quiz_results, quiz=body.quiz, name=name, score=score, total=len(key),
                   answers=json.dumps(body.answers), seconds=round(body.seconds, 1))
    ranking = _ranked(body.quiz)
    mine = next((r for r in ranking if r["name"].lower() == name.lower()), None)
    return {"score": score, "total": len(key), "counted": counted,
            "place": mine["place"] if mine else None, "players": len(ranking)}


@app.get("/api/quiz/results")
def quiz_results_list(quiz: str = "protein"):
    key = _key(quiz)
    ranking = _ranked(quiz)
    n = len(ranking)
    per_question = [round(100 * sum(r["answers"][i] == k for r in ranking if len(r["answers"]) > i) / n) if n else 0
                    for i, k in enumerate(key)]
    return {"quiz": quiz, "players": n, "ranking": ranking, "correct_percent": per_question,
            "average": round(sum(r["score"] for r in ranking) / n, 1) if n else 0}


@app.delete("/api/quiz/results")
def quiz_reset(quiz: str = "protein"):
    _key(quiz)
    core().db.run(delete(quiz_results).where(quiz_results.c.quiz == quiz))
    return {"ok": True}
