import os
import io
import json
import base64
import requests
import streamlit as st
from dotenv import load_dotenv
from pdf2image import convert_from_bytes
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from docx import Document
import google.generativeai as genai

# =========================
# CONFIGURATION
# =========================
load_dotenv()
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
JUDGE0_HOST = os.getenv("JUDGE0_HOST", "https://ce.judge0.com")
JUDGE0_RAPIDAPI_KEY = os.getenv("JUDGE0_RAPIDAPI_KEY")

if GOOGLE_API_KEY:
    genai.configure(api_key=GOOGLE_API_KEY)

st.set_page_config(page_title="AI Interview & Coding Coach", page_icon="💻", layout="wide")

# =========================
# MODERN UI STYLING
# =========================
st.markdown("""
<style>
body, .stApp {
    background: radial-gradient(circle at top left, #0f2027, #203a43, #2c5364);
    color: #e0e0e0;
    font-family: 'Inter', sans-serif;
}
.main-title {
    font-size: 2.8rem;
    text-align: center;
    font-weight: 800;
    color: #00e0ff;
    margin-bottom: 0.2rem;
}
.sub-title {
    text-align: center;
    font-size: 1.1rem;
    color: #8ee3f5;
    margin-bottom: 1.5rem;
}
.section-title {
    font-size: 1.3rem;
    font-weight: 600;
    color: #00e0ff;
    margin-top: 1.5rem;
    margin-bottom: 0.8rem;
    border-bottom: 1px solid #00e0ff40;
    padding-bottom: 6px;
}
.stButton>button {
    background: linear-gradient(135deg, #00e0ff, #0077ff);
    color: white;
    border-radius: 8px;
    border: none;
    padding: 8px 18px;
    font-weight: 600;
}
.stButton>button:hover {
    background: linear-gradient(135deg, #66fcf1, #0077ff);
    color: black;
}
.output-box {
    background: rgba(255,255,255,0.05);
    color: #e0e0e0;
    padding: 12px;
    border-radius: 8px;
    height: 25vh;
    overflow-y: auto;
    border: 1px solid #00e0ff33;
}
.question-box, .qa-box {
    background: rgba(255,255,255,0.05);
    padding: 18px;
    border-radius: 8px;
    border: 1px solid #00e0ff33;
    margin-bottom: 10px;
}
.editor-box {
    background: rgba(255,255,255,0.03);
    padding: 10px;
    border-radius: 8px;
    height: 78vh;
    display: flex;
    flex-direction: column;
    border: 1px solid #00e0ff33;
}
.resume-box {
    background: rgba(255,255,255,0.05);
    border: 1px solid #00e0ff33;
    border-radius: 10px;
    padding: 20px;
    margin-top: 10px;
}
</style>
""", unsafe_allow_html=True)

# =========================
# HELPERS
# =========================
def input_pdf_setup(uploaded_file):
    if not uploaded_file:
        return None
    pages = convert_from_bytes(uploaded_file.read())
    img_bytes = io.BytesIO()
    pages[0].save(img_bytes, format="JPEG")
    img_data = img_bytes.getvalue()
    return [{"mime_type": "image/jpeg", "data": base64.b64encode(img_data).decode()}]

def create_docx(text):
    doc = Document()
    for line in text.split("\n"):
        doc.add_paragraph(line)
    bio = io.BytesIO()
    doc.save(bio)
    bio.seek(0)
    return bio

def create_pdf(text):
    bio = io.BytesIO()
    pdf = canvas.Canvas(bio, pagesize=letter)
    width, height = letter
    y = height - 50
    for line in text.split("\n"):
        pdf.drawString(50, y, line[:110])
        y -= 15
        if y < 50:
            pdf.showPage()
            y = height - 50
    pdf.save()
    bio.seek(0)
    return bio

def judge0_headers():
    headers = {"Content-Type": "application/json"}
    if JUDGE0_RAPIDAPI_KEY:
        headers["X-RapidAPI-Host"] = "judge0-ce.p.rapidapi.com"
        headers["X-RapidAPI-Key"] = JUDGE0_RAPIDAPI_KEY
    return headers

def judge0_run(source_code, language_id, stdin=""):
    url = f"{JUDGE0_HOST}/submissions?base64_encoded=true&wait=true"
    payload = {
        "language_id": language_id,
        "source_code": base64.b64encode(source_code.encode()).decode(),
        "stdin": base64.b64encode(stdin.encode()).decode(),
    }
    r = requests.post(url, headers=judge0_headers(), data=json.dumps(payload), timeout=60)
    res = r.json()
    decode = lambda key: base64.b64decode(res[key]).decode() if res.get(key) else ""
    return {
        "status": res.get("status", {}).get("description", "Unknown"),
        "stdout": decode("stdout"),
        "stderr": decode("stderr"),
        "compile_output": decode("compile_output"),
    }

def gemini_generate(prompt, jd_text, resume_img=None):
    model = genai.GenerativeModel("models/gemini-2.0-flash")
    parts = [prompt, jd_text]
    if resume_img:
        parts.append(resume_img[0])
    response = model.generate_content(parts)
    return response.text.strip() if response and response.text else ""

# =========================
# PROMPTS
# =========================
PROMPT_REVIEW = "Analyze this resume vs job description: strengths, weaknesses, missing keywords, and improvements."
PROMPT_ATS = "Compare resume vs JD. Return ATS score (0-100) and missing keywords."
PROMPT_OPTIMIZE = "Rewrite resume to be 100% ATS-optimized and truthful."
PROMPT_CODING_15_JSON = """
You are an expert coding interviewer.
Generate exactly 15 unique coding challenges based on the job description and resume.
Return JSON:
[{"title":"Two Sum","statement":"...","input_format":"...","output_format":"...","example":{"input":"...","output":"..."}}]
"""
PROMPT_INTERVIEW_QA = """
Generate 10 most likely interview questions based on resume & JD.
Return JSON:
[{"question":"Explain polymorphism","answer":"Polymorphism allows..."}]
"""

# =========================
# SIDEBAR NAVIGATION
# =========================
with st.sidebar:
    st.header("📄 Upload Inputs")
    jd_text = st.text_area("🧾 Job Description", height=160)
    uploaded_resume = st.file_uploader("📁 Upload Resume (PDF)", type=["pdf"])

    st.markdown("---")
    st.subheader("🧠 Resume Tools")
    if st.button("📊 Analyze Resume"):
        if jd_text and uploaded_resume:
            with st.spinner("Analyzing resume..."):
                resume_img = input_pdf_setup(uploaded_resume)
                st.session_state.view = "resume"
                st.session_state.resume_analysis = gemini_generate(PROMPT_REVIEW, jd_text, resume_img)
        else:
            st.warning("Please upload resume and JD.")

    if st.button("🎯 Get ATS Score"):
        if jd_text and uploaded_resume:
            with st.spinner("Calculating ATS score..."):
                resume_img = input_pdf_setup(uploaded_resume)
                st.session_state.view = "ats"
                st.session_state.ats_score = gemini_generate(PROMPT_ATS, jd_text, resume_img)
        else:
            st.warning("Please upload resume and JD.")

    if st.button("💯 Optimize Resume"):
        if jd_text and uploaded_resume:
            with st.spinner("Optimizing resume..."):
                resume_img = input_pdf_setup(uploaded_resume)
                st.session_state.view = "optimized"
                st.session_state.optimized_resume = gemini_generate(PROMPT_OPTIMIZE, jd_text, resume_img)
        else:
            st.warning("Please upload resume and JD.")

    st.markdown("---")
    st.subheader("🎤 Interview Tools")
    if st.button("💬 Generate Interview Q&A"):
        if jd_text and uploaded_resume:
            resume_img = input_pdf_setup(uploaded_resume)
            with st.spinner("Generating interview questions..."):
                res = gemini_generate(PROMPT_INTERVIEW_QA, jd_text, resume_img)
            try:
                st.session_state.interview_qa = json.loads(res)
                st.session_state.view = "interview_qa"
                st.success("✅ AI-generated questions ready!")
            except Exception:
                st.warning("⚠️ Could not parse AI response. Showing top 50 common interview questions instead.")
                jd_keywords = jd_text.lower()
                tech_stack = []
                if "python" in jd_keywords: tech_stack.append("Python")
                if "java" in jd_keywords: tech_stack.append("Java")
                if "react" in jd_keywords or "angular" in jd_keywords: tech_stack.append("Frontend")
                if "sql" in jd_keywords or "database" in jd_keywords: tech_stack.append("Database")
                if "api" in jd_keywords or "microservice" in jd_keywords: tech_stack.append("Backend")

                common_questions = [
                    {"question": "Tell me about yourself.", "answer": "Provide a concise summary of your professional background and achievements."},
                    {"question": "What are your strengths and weaknesses?", "answer": "Focus on job-relevant strengths and show awareness of areas of improvement."},
                    {"question": "Explain a project you’re proud of.", "answer": "Highlight measurable impact and your technical contribution."},
                    {"question": "How do you handle pressure or deadlines?", "answer": "Discuss prioritization, teamwork, and communication."},
                    {"question": "Why do you want to work here?", "answer": "Align your goals with the company’s mission and growth."},
                ]

                if "Python" in tech_stack:
                    common_questions += [
                        {"question": "What are decorators in Python?", "answer": "They modify behavior of functions without changing their code."},
                        {"question": "Explain GIL.", "answer": "Global Interpreter Lock allows one thread at a time in Python bytecode."},
                        {"question": "What is difference between list and tuple?", "answer": "Lists are mutable, tuples are immutable."},
                        {"question": "Explain Python’s garbage collection.", "answer": "Uses reference counting and generational collection."},
                    ]
                if "Java" in tech_stack:
                    common_questions += [
                        {"question": "Explain OOP principles in Java.", "answer": "Encapsulation, Inheritance, Polymorphism, Abstraction."},
                        {"question": "What is JVM, JRE, JDK?", "answer": "JVM runs, JRE supports runtime, JDK is development kit."},
                        {"question": "Difference between HashMap and Hashtable?", "answer": "HashMap is non-synchronized; Hashtable is synchronized."},
                    ]
                if "Frontend" in tech_stack:
                    common_questions += [
                        {"question": "Explain Virtual DOM in React.", "answer": "A lightweight copy of real DOM used for efficient updates."},
                        {"question": "What are React hooks?", "answer": "Functions to manage state and side effects."},
                        {"question": "What is Angular Dependency Injection?", "answer": "Provides dependencies automatically at runtime."},
                    ]
                if "Database" in tech_stack:
                    common_questions += [
                        {"question": "What is normalization?", "answer": "Organizing data to reduce redundancy."},
                        {"question": "Difference between INNER and LEFT JOIN?", "answer": "INNER matches rows, LEFT includes all left table."},
                        {"question": "What is ACID property?", "answer": "Atomicity, Consistency, Isolation, Durability."},
                    ]
                if "Backend" in tech_stack:
                    common_questions += [
                        {"question": "What is REST API?", "answer": "Architectural style for distributed systems."},
                        {"question": "What is JWT?", "answer": "A compact token format for authentication."},
                        {"question": "Explain microservices vs monolith.", "answer": "Microservices are modular; monolith is single deployable unit."},
                    ]

                st.session_state.interview_qa = common_questions[:50]
                st.session_state.view = "interview_qa"
        else:
            st.warning("Please upload resume and JD.")

    if st.button("💻 Generate Coding Challenges"):
        if jd_text and uploaded_resume:
            resume_img = input_pdf_setup(uploaded_resume)
            with st.spinner("Generating coding questions..."):
                res = gemini_generate(PROMPT_CODING_15_JSON, jd_text, resume_img)
            try:
                start, end = res.find("["), res.rfind("]")
                st.session_state.questions = json.loads(res[start:end + 1])
                st.session_state.view = "coding"
                st.success("✅ Coding challenges ready!")
            except Exception:
                st.error("⚠️ Could not parse JSON.")
        else:
            st.warning("Please upload resume and JD.")

# =========================
# MAIN HEADER
# =========================
st.markdown("<div class='main-title'>💻 AI Interview & Coding Coach</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-title'>Resume Intelligence + Personalized Practice</div>", unsafe_allow_html=True)

# =========================
# MAIN CONTENT SECTIONS
# =========================
view = st.session_state.get("view", None)

if view == "resume" and "resume_analysis" in st.session_state:
    st.markdown("<div class='section-title'>📊 Resume Analysis</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='resume-box'>{st.session_state.resume_analysis}</div>", unsafe_allow_html=True)

elif view == "ats" and "ats_score" in st.session_state:
    st.markdown("<div class='section-title'>🎯 ATS Match Score</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='resume-box'>{st.session_state.ats_score}</div>", unsafe_allow_html=True)

elif view == "optimized" and "optimized_resume" in st.session_state:
    st.markdown("<div class='section-title'>💯 Optimized Resume</div>", unsafe_allow_html=True)
    st.text_area("Optimized Resume Preview", st.session_state.optimized_resume, height=400)
    col1, col2 = st.columns(2)
    with col1:
        st.download_button("📥 Download PDF", create_pdf(st.session_state.optimized_resume), "Optimized_Resume.pdf")
    with col2:
        st.download_button("📄 Download DOCX", create_docx(st.session_state.optimized_resume), "Optimized_Resume.docx")

elif view == "interview_qa" and "interview_qa" in st.session_state:
    st.markdown("<div class='section-title'>🗣️ Smart Interview Q&A</div>", unsafe_allow_html=True)
    for i, qa in enumerate(st.session_state.interview_qa):
        with st.expander(f"🧠 Q{i+1}: {qa['question']}"):
            st.write(f"**Answer:** {qa['answer']}")

elif view == "coding" and "questions" in st.session_state:
    st.markdown("<div class='section-title'>💻 Coding Challenges</div>", unsafe_allow_html=True)
    q_list = st.session_state.questions
    selected_title = st.selectbox("Select a Challenge", [q["title"] for q in q_list])
    q = next(item for item in q_list if item["title"] == selected_title)

    left, right = st.columns([1.2, 1.8])
    with left:
        st.markdown(f"<div class='question-box'>", unsafe_allow_html=True)
        st.markdown(f"### 🧠 {q['title']}")
        st.markdown(f"**Problem:** {q['statement']}")
        st.markdown(f"**Input:** {q['input_format']}")
        st.markdown(f"**Output:** {q['output_format']}")
        st.markdown(f"**Example Input:** `{q['example']['input']}`")
        st.markdown(f"**Example Output:** `{q['example']['output']}`")
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        lang_map = {"Python": 71, "C++": 54, "Java": 62, "JavaScript": 63}
        selected_lang = st.selectbox("Language", list(lang_map.keys()))
        default_code = {
            "Python": "def solve():\n    # Write your code here\n    pass\n\nif __name__ == '__main__':\n    solve()",
            "C++": "#include <bits/stdc++.h>\nusing namespace std;\nint main(){\n    // code here\n    return 0;\n}",
            "Java": "public class Main {\n    public static void main(String[] args) {\n        // code here\n    }\n}",
            "JavaScript": "function main(){\n    // code here\n}\nmain();",
        }[selected_lang]

        code = st.text_area("💻 Code Editor", value=default_code, height=350)
        stdin = st.text_area("🧪 Input", value=q['example']['input'], height=80)
        if st.button("▶️ Run Code"):
            with st.spinner("Running..."):
                res = judge0_run(code, lang_map[selected_lang], stdin)
            st.markdown("<div class='output-box'>", unsafe_allow_html=True)
            st.markdown(f"**Status:** {res['status']}")
            if res["stdout"]:
                st.markdown(f"**Output:**\n```\n{res['stdout']}\n```")
            if res["stderr"]:
                st.markdown(f"**Error:**\n```\n{res['stderr']}\n```")
            st.markdown("</div>", unsafe_allow_html=True)

else:
    st.info("👈 Select a tool from the sidebar to get started!")
