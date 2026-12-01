
"""
AI Interview Coach — Streamlit Frontend

Run with:
    streamlit run frontend/app.py

Flow:
    1. Upload or paste resume and job description
    2. Select job role and number of questions
    3. Start the interview
    4. Record/upload answers and receive feedback
    5. View the final summary report
"""

import os
import sqlite3
import sys
import tempfile

import streamlit as st
from pypdf import PdfReader

# Make sure project root is on sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.pipeline.orchestrator import InterviewSession
from src.auth import hash_password, verify_password
from src.db import get_db, init_db


st.set_page_config(
    page_title="AI Interview Coach",
    page_icon="🎤",
    layout="centered"
)

init_db()


# ---------------------------------------------------------------------------
# SESSION STATE SETUP
# ---------------------------------------------------------------------------

if "user" not in st.session_state:
    st.session_state.user = None

if "session" not in st.session_state:
    st.session_state.session = None

if "current_question" not in st.session_state:
    st.session_state.current_question = None

if "last_result" not in st.session_state:
    st.session_state.last_result = None

if "finished" not in st.session_state:
    st.session_state.finished = False

if "question_count" not in st.session_state:
    st.session_state.question_count = 0


if st.session_state.user is None:
    st.title("🎤 PrepWise")
    st.caption("Sign in or create an account to start your interview practice.")
    login_tab, register_tab = st.tabs(["Log in", "Create account"])

    with login_tab:
        with st.form("login_form"):
            login_email = st.text_input("Email", key="login_email")
            login_password = st.text_input("Password", type="password", key="login_password")
            login_submitted = st.form_submit_button("Log in", type="primary")

        if login_submitted:
            with get_db() as conn:
                user = conn.execute(
                    "SELECT id, email, password_salt, password_hash FROM users WHERE email = ?",
                    (login_email.strip().lower(),),
                ).fetchone()
            if user and verify_password(
                login_password, user["password_salt"], user["password_hash"]
            ):
                st.session_state.user = {"id": user["id"], "email": user["email"]}
                st.rerun()
            else:
                st.error("Invalid email or password.")

    with register_tab:
        with st.form("register_form"):
            register_email = st.text_input("Email address", key="register_email")
            register_password = st.text_input(
                "Password (at least 8 characters)",
                type="password",
                key="register_password",
            )
            confirm_password = st.text_input(
                "Confirm password", type="password", key="confirm_password"
            )
            register_submitted = st.form_submit_button("Create account", type="primary")

        if register_submitted:
            email = register_email.strip().lower()
            if not email or "@" not in email:
                st.error("Enter a valid email address.")
            elif len(register_password) < 8:
                st.error("Choose a password with at least 8 characters.")
            elif register_password != confirm_password:
                st.error("The passwords do not match.")
            else:
                salt, password_hash = hash_password(register_password)
                try:
                    with get_db() as conn:
                        cursor = conn.execute(
                            "INSERT INTO users(email, password_salt, password_hash) "
                            "VALUES (?, ?, ?)",
                            (email, salt, password_hash),
                        )
                    st.session_state.user = {
                        "id": cursor.lastrowid,
                        "email": email,
                    }
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("An account with this email already exists.")

    st.stop()

with st.sidebar:
    st.caption(f"Signed in as {st.session_state.user['email']}")
    if st.button("Log out"):
        for key in (
            "user",
            "session",
            "current_question",
            "last_result",
            "finished",
            "question_count",
            "target_questions",
        ):
            st.session_state[key] = None
        st.session_state.finished = False
        st.session_state.question_count = 0
        st.rerun()


st.title("🎤 AI Interview Coach")
st.caption(
    "Practice mock interviews with AI-driven questions, evaluation, and feedback."
)


# ---------------------------------------------------------------------------
# SCREEN 1 — SETUP
# ---------------------------------------------------------------------------

if st.session_state.session is None and not st.session_state.finished:

    st.subheader("1. Enter your Resume and Job Description")

    st.write(
    "Upload your resume and job description. "
    "PrepWise will analyze your skills, identify skill gaps, "
    "and generate relevant interview questions."
    )

    # ---------------- RESUME PDF UPLOAD ----------------

    uploaded_resume = st.file_uploader(
        "Upload Resume (PDF)",
        type=["pdf"],
        key="resume_pdf"
    )

    resume_text = ""

    if uploaded_resume is not None:
        try:
            pdf_reader = PdfReader(uploaded_resume)

            resume_text = "\n".join(
                page.extract_text() or ""
                for page in pdf_reader.pages
            ).strip()

            if resume_text:
                st.success(
                    "Resume PDF uploaded and text extracted successfully!"
                )

                with st.expander("Preview extracted resume text"):
                    st.text(resume_text)

            else:
                st.error(
                    "No readable text found in this PDF. "
                    "Please upload a text-based PDF."
                )

        except Exception as e:
            st.error(f"Error reading resume PDF: {e}")

    # ---------------- MANUAL RESUME INPUT ----------------

    manual_resume_text = st.text_area(
        "Or paste your resume text",
        height=150,
        placeholder="Paste your resume text here..."
    )

    # Manual resume text takes priority over PDF text
    if manual_resume_text.strip():
        resume_text = manual_resume_text.strip()

    # ---------------- JOB DESCRIPTION PDF UPLOAD ----------------

    st.divider()
    st.write("Upload your Job Description or paste its text.")

    uploaded_jd = st.file_uploader(
        "Upload Job Description (PDF)",
        type=["pdf"],
        key="jd_pdf"
    )

    jd_text = ""

    if uploaded_jd is not None:
        try:
            jd_reader = PdfReader(uploaded_jd)

            jd_text = "\n".join(
                page.extract_text() or ""
                for page in jd_reader.pages
            ).strip()

            if jd_text:
                st.success(
                    "Job Description PDF uploaded successfully!"
                )

                with st.expander("Preview extracted JD text"):
                    st.text(jd_text)

            else:
                st.error(
                    "No readable text found in this PDF. "
                    "Please upload a text-based PDF."
                )

        except Exception as e:
            st.error(f"Error reading Job Description PDF: {e}")

    # ---------------- MANUAL JD INPUT ----------------

    manual_jd_text = st.text_area(
        "Or paste your Job Description",
        height=150,
        placeholder="Paste your job description here..."
    )

    # Manual JD text takes priority over PDF text
    if manual_jd_text.strip():
        jd_text = manual_jd_text.strip()

  
    # ---------------- INTERVIEW CONFIGURATION ----------------

    st.subheader("2. Start")

    num_questions = st.slider(
        "Number of questions",
        min_value=1,
        max_value=10,
        value=3
    )

    # ---------------- START INTERVIEW BUTTON ----------------

    if st.button("Start Interview", type="primary"):

        if not resume_text.strip():
            st.error("Please upload or enter your resume.")

        elif not jd_text.strip():
            st.error("Please upload or enter the target job description.")

        else:
            with st.spinner(
                "Analyzing your resume and job description..."
            ):

                session = InterviewSession(
                    resume_text=resume_text.strip(),
                    jd_text=jd_text.strip(),
                    job_title="",
                )

                if session.match_info:
                    st.success(
                        f"Resume/JD match score: "
                        f"{session.match_info['match_score']}% — "
                        f"targeting: "
                        f"{', '.join(session.skill_gaps) or 'no specific gaps found'}"
                    )

                st.session_state.session = session
                st.session_state.target_questions = num_questions
                st.session_state.question_count = 0
                st.session_state.current_question = session.next_question()

            st.rerun()


# ---------------------------------------------------------------------------
# SCREEN 2 — ACTIVE INTERVIEW
# ---------------------------------------------------------------------------

elif st.session_state.session is not None and not st.session_state.finished:

    session = st.session_state.session
    q = st.session_state.current_question

    # ---------------- RESUME-JD SKILL GAP ANALYSIS ----------------

    if session.match_info:

        match_info = session.match_info

        matched_skills = match_info.get("matched_skills", [])
        missing_skills = match_info.get("missing_skills", [])
        match_score = match_info.get("match_score", 0)

        total_required_skills = (
            len(matched_skills) + len(missing_skills)
        )

        if total_required_skills > 0:
            skill_coverage = (
                len(matched_skills) / total_required_skills
            ) * 100
        else:
            skill_coverage = 0

        with st.expander(
            "📊 Resume–JD Skill Gap Analysis",
            expanded=(
                st.session_state.question_count == 0
                and st.session_state.last_result is None
            )
        ):

            st.subheader("Resume–Job Description Match")

            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric(
                    "Semantic Similarity",
                    f"{match_score:.2f}%"
                )

            with col2:
                st.metric(
                    "Matched Skills",
                    len(matched_skills)
                )

            with col3:
                st.metric(
                    "Missing Skills",
                    len(missing_skills)
                )

            st.write("**Required skill coverage**")

            if total_required_skills > 0:
                st.progress(skill_coverage / 100)
                st.write(f"{skill_coverage:.1f}%")
            else:
                st.info(
                    "No recognized skills from the current skill "
                    "dictionary were found in the job description."
                )

            st.divider()

            st.write("**✅ Skills you already have**")

            if matched_skills:
                st.success(", ".join(matched_skills))
            else:
                st.info("No matching skills detected.")

            st.write("**⚠️ Skills you need to improve**")

            if missing_skills:
                for skill in missing_skills:
                    st.write(f"• {skill}")
            else:
                st.success(
                    "All recognized job-description skills "
                    "were found in your resume!"
                )

            if missing_skills:
                st.write("**Recommended preparation areas**")

                for skill in missing_skills:
                    st.write(
                        f"• Revise {skill} and practise "
                        f"interview questions related to it."
                    )

            st.caption(
                "Note: Skill coverage is based on recognized skills "
                "from the current skill dictionary. Semantic similarity "
                "is a separate resume/JD text similarity measure."
            )

    # --------------------------------------------------------------

    st.subheader(
        f"Question {st.session_state.question_count + 1} "
        f"of {st.session_state.target_questions}"
    )

    st.info(f"**[{q['domain']}]** {q['question']}")

    if st.session_state.last_result is None:

        # Waiting for an answer
        st.write("Record your answer:")

        audio_value = st.audio_input("Record your answer")

        st.write("— or upload a .wav file instead:")

        uploaded_file = st.file_uploader(
            "Upload answer audio",
            type=["wav"]
        )

        typed_answer = st.text_area(
            "Or type your answer (skips audio delivery analysis)",
            height=120,
            key=f"typed_answer_{st.session_state.question_count}",
        )

        audio_bytes = None

        if audio_value is not None:
            audio_bytes = audio_value.read()

        elif uploaded_file is not None:
            audio_bytes = uploaded_file.read()

        if (audio_bytes or typed_answer.strip()) and st.button(
            "Submit Answer", type="primary"
        ):

            with st.spinner(
                "Transcribing and evaluating your answer..."
            ):
                if typed_answer.strip():
                    try:
                        result = session.submit_answer(transcript=typed_answer.strip())
                    except RuntimeError as exc:
                        st.error(str(exc))
                        result = None
                elif audio_bytes:
                    with tempfile.NamedTemporaryFile(
                        suffix=".wav",
                        delete=False
                    ) as tmp:
                        tmp.write(audio_bytes)
                        tmp_path = tmp.name

                    try:
                        result = session.submit_answer(audio_path=tmp_path)
                    except RuntimeError as exc:
                        st.error(str(exc))
                        if "GROQ_API_KEY" in str(exc):
                            st.info("Update the key in .env and restart PrepWise.")
                        else:
                            st.info(
                                "You can type your answer to skip Whisper transcription, "
                                "but answer evaluation still requires a valid Groq API key."
                            )
                        result = None
                    finally:
                        if os.path.exists(tmp_path):
                            os.unlink(tmp_path)
                else:
                    result = None

            if result is not None:
                st.session_state.last_result = result
                st.rerun()

    else:

        # Showing feedback for the submitted answer
        result = st.session_state.last_result

        st.write("**Your answer (transcribed):**")
        st.write(result["transcript"])

        col1, col2 = st.columns(2)

        with col1:
            score = result["evaluation_result"].get(
                "content_score"
            )

            st.metric(
                "Content Score",
                f"{score}/10" if score is not None else "N/A"
            )

        with col2:
            if result["confidence_result"]:

                label = result["confidence_result"]["confidence_label"]

                conf_pct = (
                    result["confidence_result"]["confidence_scores"].get(
                        label, 0
                    ) * 100
                )

                st.metric(
                    "Delivery",
                    label.capitalize(),
                    f"{conf_pct:.0f}% confidence"
                )

            else:
                st.metric("Delivery", "N/A")

        st.write("**Feedback:**")
        st.write(result["feedback_result"]["feedback_text"])

        with st.expander("See detailed breakdown"):

            st.json(result["evaluation_result"])

            if result["confidence_result"]:
                st.json(result["confidence_result"])

        st.divider()

        col_a, col_b = st.columns(2)

        with col_a:

            if (
                st.session_state.question_count + 1
                < st.session_state.target_questions
            ):

                if st.button("Next Question →", type="primary"):

                    st.session_state.question_count += 1

                    st.session_state.current_question = (
                        session.next_question()
                    )

                    st.session_state.last_result = None

                    st.rerun()

        with col_b:

            if st.button("End Interview"):

                st.session_state.finished = True

                st.rerun()

        if (
            st.session_state.question_count + 1
            >= st.session_state.target_questions
        ):

            st.info(
                "That was your last question. "
                "Click **End Interview** to see your summary."
            )


# ---------------------------------------------------------------------------
# SCREEN 3 — FINAL SUMMARY REPORT
# ---------------------------------------------------------------------------

elif st.session_state.finished:

    st.subheader("📊 Your Interview Summary")

    summary = st.session_state.session.get_summary()

    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "Average Content Score",
            f"{summary.get('avg_content_score', 'N/A')}/10"
        )

    with col2:

        conf = summary.get("avg_confidence_score")

        st.metric(
            "Average Confidence",
            f"{conf * 100:.0f}%" if conf is not None else "N/A"
        )

    st.write(
        f"**Overall assessment:** "
        f"{summary.get('role_fit_note', '')}"
    )

    if summary.get("strengths"):
        st.success(
            f"**Strengths:** {', '.join(summary['strengths'])}"
        )

    if summary.get("weaknesses"):
        st.warning(
            f"**Areas to improve:** {', '.join(summary['weaknesses'])}"
        )

    st.write("**Score by domain:**")

    st.bar_chart(
        summary.get("domain_breakdown", {})
    )

    if st.session_state.session.match_info:

        st.write("**Resume/JD match info:**")

        st.json(
            st.session_state.session.match_info
        )

    st.divider()

    if st.button("Start New Interview"):

        st.session_state.session = None
        st.session_state.current_question = None
        st.session_state.last_result = None
        st.session_state.finished = False
        st.session_state.question_count = 0

        st.rerun()
