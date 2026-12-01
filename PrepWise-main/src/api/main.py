import json
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, EmailStr

from src.auth import create_token, get_current_user, hash_password, verify_password
from src.db import get_db, init_db


app = FastAPI(title="PrepWise API", version="1.0.0")


class AuthRequest(BaseModel):
    email: EmailStr
    password: str


class InterviewCreate(BaseModel):
    resume_text: str
    jd_text: str
    job_title: str = "Uploaded role"


class AnswerRequest(BaseModel):
    session_id: int
    question_text: str
    answer_text: str


FALLBACK_QUESTIONS = [
    "Tell me about a challenging project and how you delivered it.",
    "Which skill in this role would you need to develop most, and how would you start?",
    "Describe a time you resolved a disagreement in a team.",
    "Explain the most important technical decision you made recently.",
]


@app.on_event("startup")
def startup():
    init_db()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/register")
def register(payload: AuthRequest):
    salt, password_hash = hash_password(payload.password)
    try:
        with get_db() as conn:
            cursor = conn.execute(
                "INSERT INTO users(email, password_salt, password_hash) VALUES (?, ?, ?)",
                (payload.email.lower(), salt, password_hash),
            )
            user_id = cursor.lastrowid
    except Exception as exc:
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    return {"access_token": create_token(user_id), "token_type": "bearer"}


@app.post("/auth/login")
def login(payload: AuthRequest):
    with get_db() as conn:
        user = conn.execute(
            "SELECT id, password_salt, password_hash FROM users WHERE email = ?",
            (payload.email.lower(),),
        ).fetchone()
    if user is None or not verify_password(payload.password, user["password_salt"], user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"access_token": create_token(user["id"]), "token_type": "bearer"}


@app.post("/interviews")
def create_interview(payload: InterviewCreate, user=Depends(get_current_user)):
    if not payload.resume_text.strip() or not payload.jd_text.strip():
        raise HTTPException(status_code=422, detail="Resume and job description are required")
    try:
        from src.agents.resume_jd_matcher import match_texts
        match = match_texts(payload.resume_text, payload.jd_text, payload.job_title)
    except Exception:
        match = {"match_score": 0, "matched_skills": [], "missing_skills": []}
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO interview_sessions(user_id, resume_text, jd_text) VALUES (?, ?, ?)",
            (user["id"], payload.resume_text, payload.jd_text),
        )
        session_id = cursor.lastrowid
    return {"session_id": session_id, "match": match, "question": FALLBACK_QUESTIONS[0]}


@app.post("/interviews/answer")
def submit_answer(payload: AnswerRequest, user=Depends(get_current_user)):
    with get_db() as conn:
        session = conn.execute(
            "SELECT id FROM interview_sessions WHERE id = ? AND user_id = ?",
            (payload.session_id, user["id"]),
        ).fetchone()
    if session is None:
        raise HTTPException(status_code=404, detail="Interview session not found")
    try:
        from src.agents.evaluation_agent import evaluate_answer
        evaluation = evaluate_answer(payload.question_text, payload.answer_text)
    except Exception as exc:
        evaluation = {
            "content_score": None,
            "strengths": None,
            "missing_points": "Automatic evaluation is unavailable.",
            "structure_feedback": None,
            "error": str(exc),
        }
    with get_db() as conn:
        conn.execute(
            "INSERT INTO interview_answers(session_id, question_text, answer_text, evaluation_json) "
            "VALUES (?, ?, ?, ?)",
            (payload.session_id, payload.question_text, payload.answer_text, json.dumps(evaluation)),
        )
        count = conn.execute(
            "SELECT COUNT(*) AS count FROM interview_answers WHERE session_id = ?",
            (payload.session_id,),
        ).fetchone()["count"]
    next_question = FALLBACK_QUESTIONS[count % len(FALLBACK_QUESTIONS)]
    return {"evaluation": evaluation, "next_question": next_question}
