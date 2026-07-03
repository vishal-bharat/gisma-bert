from __future__ import annotations

import io
import re
from pathlib import Path


SKILL_TAXONOMY: list[str] = [
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go",
    "Rust", "Kotlin", "Swift", "PHP", "Ruby", "Scala", "R", "MATLAB",
    "React", "Vue", "Angular", "Next.js", "HTML", "CSS", "Tailwind",
    "Redux", "GraphQL", "REST API", "Node.js", "Svelte", "jQuery",
    "FastAPI", "Django", "Flask", "Spring Boot", "Express.js",
    "Docker", "Kubernetes", "Linux", "Git", "CI/CD", "GitHub Actions",
    "Jenkins", "Terraform", "AWS", "Azure", "GCP", "Microservices",
    "DevOps", "Ansible", "Nginx", "PostgreSQL", "MySQL", "MongoDB",
    "Redis", "Elasticsearch", "RabbitMQ", "Kafka",
    "Machine Learning", "Deep Learning", "NLP", "Computer Vision",
    "TensorFlow", "PyTorch", "Scikit-learn", "Pandas", "NumPy",
    "Matplotlib", "Seaborn", "Tableau", "Power BI", "SQL",
    "Data Analysis", "Data Science", "Statistics", "Big Data",
    "Apache Spark", "Hadoop", "Airflow", "dbt",
    "LangChain", "RAG", "LLM", "Hugging Face", "BERT",
    "Prompt Engineering", "Vector Database", "FAISS",
    "Excel", "PowerPoint", "SAP", "CRM", "ERP",
    "Business Analysis", "Financial Modeling", "Accounting",
    "Auditing", "Bloomberg Terminal", "Stakeholder Management",
    "Business Development", "Consulting", "Market Research",
    "Business Strategy", "Operations Management",
    "Agile", "Scrum", "Kanban", "Jira", "MS Project", "PMP",
    "Risk Management", "Project Planning", "PRINCE2", "Confluence",
    "SEO", "SEM", "Google Analytics", "Social Media Marketing",
    "Content Marketing", "Email Marketing", "Copywriting",
    "Adobe Creative Suite", "Figma", "UX Design", "UI Design",
    "Brand Strategy", "Google Ads", "Facebook Ads", "HubSpot",
    "Financial Analysis", "Investment Analysis", "Risk Analysis",
    "Tax Planning", "IFRS", "Controlling", "Treasury", "Valuation",
    "Excel Modeling", "QuickBooks",
    "Recruitment", "Talent Acquisition", "HRIS", "Payroll",
    "Performance Management", "Training and Development",
    "Labour Law", "Onboarding", "Compensation and Benefits",
    "Leadership", "Communication", "Negotiation", "Teamwork",
    "Problem Solving", "Critical Thinking",
    "Cross-cultural Communication", "Presentation Skills",
    "English", "German", "French", "Spanish", "Mandarin", "Arabic",
]

_TAXONOMY_LOWER: dict[str, str] = {s.lower(): s for s in SKILL_TAXONOMY}


def extract_text_from_pdf(file_bytes: bytes) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise ImportError("pdfplumber is required: pip install pdfplumber>=0.11") from exc

    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                pages.append(text)
    return "\n".join(pages)


def extract_skills_regex(cv_text: str) -> list[str]:
    found: list[str] = []
    text_lower = cv_text.lower()

    for skill_lower, skill_canonical in _TAXONOMY_LOWER.items():
        if len(skill_lower) <= 2:
            pattern = r'(?<![a-z\d])' + re.escape(skill_lower) + r'(?![a-z\d])'
        else:
            pattern = r'(?<![a-z])' + re.escape(skill_lower) + r'(?![a-z])'

        if re.search(pattern, text_lower):
            found.append(skill_canonical)

    return found


def extract_skills_semantic(cv_text: str, threshold: float = 0.52) -> list[str]:
    try:
        from sentence_transformers import SentenceTransformer, util as st_util
    except ImportError:
        return []

    model_path = Path(__file__).resolve().parents[3] / "gismabert"
    model = SentenceTransformer(str(model_path) if model_path.exists() else "all-MiniLM-L6-v2")

    sentences = [
        s.strip()
        for s in re.split(r'[\n.;]', cv_text)
        if len(s.strip()) > 25
    ]
    if not sentences:
        return []

    cv_embeddings    = model.encode(sentences,      convert_to_tensor=True, show_progress_bar=False)
    skill_embeddings = model.encode(SKILL_TAXONOMY, convert_to_tensor=True, show_progress_bar=False)
    cos_scores       = st_util.cos_sim(skill_embeddings, cv_embeddings)

    return [skill for i, skill in enumerate(SKILL_TAXONOMY)
            if float(cos_scores[i].max()) >= threshold]


def parse_cv(file_bytes: bytes) -> dict:
    cv_text = extract_text_from_pdf(file_bytes)

    regex_skills    = set(extract_skills_regex(cv_text))
    semantic_skills = set(extract_skills_semantic(cv_text))
    all_skills      = sorted(regex_skills | semantic_skills)

    return {
        "cv_text":         cv_text[:2000],
        "regex_skills":    sorted(regex_skills),
        "semantic_skills": sorted(semantic_skills - regex_skills),
        "all_skills":      all_skills,
        "total_found":     len(all_skills),
    }
