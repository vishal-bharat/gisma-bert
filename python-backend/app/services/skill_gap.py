from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Literal

import numpy as np

from ..models import Job, Student
from ..schemas import SkillGapItem, SkillGapResponse


_model = None


def _get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        model_path = Path(__file__).resolve().parents[3] / "gismabert"
        _model = SentenceTransformer(
            str(model_path) if model_path.exists() else "all-MiniLM-L6-v2"
        )
    return _model


COURSE_SKILL_PROFILES: dict[str, list[str]] = {
    "Computer Science": [
        "Python", "JavaScript", "TypeScript", "Java", "React", "Node.js",
        "SQL", "Git", "Docker", "Linux", "AWS", "PostgreSQL", "FastAPI", "CSS",
    ],
    "Data Science": [
        "Python", "SQL", "Machine Learning", "Data Analysis", "Tableau",
        "Power BI", "Excel", "Git", "Statistics", "NumPy", "Pandas",
    ],
    "Business Administration": [
        "Excel", "SAP", "Data Analysis", "Agile", "SQL", "Power BI",
        "CRM", "Business Strategy",
    ],
    "Finance & Accounting": [
        "Excel", "SQL", "Data Analysis", "Power BI", "SAP", "Python",
        "Financial Analysis", "Bloomberg Terminal",
    ],
    "Marketing Management": [
        "Excel", "Data Analysis", "SQL", "Tableau", "SEO",
        "Google Analytics", "Social Media Marketing", "Figma",
    ],
    "International Management": [
        "Excel", "SAP", "Data Analysis", "SQL", "Leadership",
        "Negotiation", "Supply Chain",
    ],
    "Digital Business": [
        "Python", "SQL", "Data Analysis", "Agile", "Figma",
        "React", "UX Design", "JavaScript",
    ],
    "Project Management": [
        "Agile", "Scrum", "Jira", "Risk Management", "Excel",
        "SQL", "Data Analysis", "MS Project",
    ],
    "Human Resource Management": [
        "Excel", "Recruitment", "HRIS", "Payroll",
        "Training and Development", "Performance Management", "Labour Law",
    ],
}


def _infer_domain(student: Student) -> str | None:
    if student.course and student.course in COURSE_SKILL_PROFILES:
        return student.course

    student_set = {s.name.lower() for s in student.skills}
    best_course, best_score = None, 0
    for course, skills in COURSE_SKILL_PROFILES.items():
        score = sum(1 for s in skills if s.lower() in student_set)
        if score > best_score:
            best_score, best_course = score, course

    return best_course if best_score >= 2 else None


def _domain_filter_jobs(student: Student, jobs: list) -> list:
    domain = _infer_domain(student)
    if domain is None:
        return jobs

    domain_skills = {s.lower() for s in COURSE_SKILL_PROFILES[domain]}

    def overlap(job) -> int:
        return sum(1 for s in job.required_skills if s.name.lower() in domain_skills)

    primary = [j for j in jobs if overlap(j) >= 3]
    relaxed = [j for j in jobs if overlap(j) >= 2]

    if len(primary) >= 8:
        return primary
    if len(relaxed) >= 5:
        return relaxed
    return jobs


def analyse_greedy(student: Student, jobs: list) -> SkillGapResponse:
    jobs = _domain_filter_jobs(student, jobs)
    student_set = {s.name.lower() for s in student.skills}

    skill_to_jobs: dict[str, set[int]] = defaultdict(set)
    for job in jobs:
        for skill in job.required_skills:
            if skill.name.lower() not in student_set:
                skill_to_jobs[skill.name].add(job.id)

    if not skill_to_jobs:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="greedy")

    sorted_skills = sorted(skill_to_jobs.items(), key=lambda x: len(x[1]), reverse=True)

    top_missing = [
        SkillGapItem(skill=name, unlocks_jobs=len(ids))
        for name, ids in sorted_skills[:8]
    ]

    learning_path: list[str] = []
    covered: set[int] = set()
    remaining = dict(sorted_skills)

    while remaining and len(learning_path) < 6:
        best = max(remaining, key=lambda s: len(remaining[s] - covered))
        if not remaining[best] - covered:
            break
        learning_path.append(best)
        covered |= remaining[best]
        del remaining[best]

    return SkillGapResponse(top_missing=top_missing, learning_path=learning_path, approach="greedy")


def analyse_semantic(student: Student, jobs: list) -> SkillGapResponse:
    jobs = _domain_filter_jobs(student, jobs)
    model = _get_model()

    student_text = ", ".join(s.name for s in student.skills) or "graduate student"
    if student.course:
        student_text = f"{student.course} student. Skills: {student_text}"

    student_emb = model.encode(student_text, show_progress_bar=False)

    valid_jobs, job_texts = [], []
    for job in jobs:
        skills_text = ", ".join(s.name for s in job.required_skills)
        if skills_text:
            job_texts.append(f"{getattr(job, 'title', 'Role')}. Required: {skills_text}")
            valid_jobs.append(job)

    if not valid_jobs:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="semantic")

    job_embs = model.encode(job_texts, show_progress_bar=False)

    s_n = student_emb / (np.linalg.norm(student_emb) + 1e-9)
    j_n = job_embs / (np.linalg.norm(job_embs, axis=1, keepdims=True) + 1e-9)
    sims = j_n @ s_n

    sorted_idx = sims.argsort()[::-1]
    top_idx = [i for i in sorted_idx if sims[i] >= 0.20]
    if len(top_idx) < 5:
        top_idx = sorted_idx[:5].tolist()
    top_idx = top_idx[:30]

    student_set = {s.name.lower() for s in student.skills}
    skill_weight: dict[str, float] = defaultdict(float)
    skill_job_count: dict[str, int] = defaultdict(int)

    for i in top_idx:
        sim = float(sims[i])
        for skill in valid_jobs[i].required_skills:
            if skill.name.lower() not in student_set:
                skill_weight[skill.name] += sim
                skill_job_count[skill.name] += 1

    if not skill_weight:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="semantic")

    sorted_skills = sorted(skill_weight.items(), key=lambda x: x[1], reverse=True)

    top_missing = [
        SkillGapItem(skill=name, unlocks_jobs=skill_job_count[name])
        for name, _ in sorted_skills[:8]
    ]
    learning_path = [name for name, _ in sorted_skills[:6]]

    return SkillGapResponse(top_missing=top_missing, learning_path=learning_path, approach="semantic")


def analyse_rag(student: Student, jobs: list) -> SkillGapResponse:
    jobs = _domain_filter_jobs(student, jobs)
    model = _get_model()

    query_text = ", ".join(s.name for s in student.skills) or "graduate student"
    if student.course:
        query_text = f"{student.course} graduate. Skills: {query_text}"

    query_emb = model.encode(query_text, show_progress_bar=False)

    valid_jobs, job_texts = [], []
    for job in jobs:
        skills_text = ", ".join(s.name for s in job.required_skills)
        if skills_text:
            job_texts.append(f"{getattr(job, 'title', 'Role')}. {skills_text}")
            valid_jobs.append(job)

    if not valid_jobs:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="rag")

    job_embs = model.encode(job_texts, show_progress_bar=False)

    q_n = query_emb / (np.linalg.norm(query_emb) + 1e-9)
    j_n = job_embs / (np.linalg.norm(job_embs, axis=1, keepdims=True) + 1e-9)
    scores = j_n @ q_n

    sorted_idx = scores.argsort()[::-1]
    threshold_idx = [i for i in sorted_idx if scores[i] >= 0.20]
    pct_idx = sorted_idx[:min(max(int(len(valid_jobs) * 0.6), 12), 25)].tolist()
    combined = list(dict.fromkeys(threshold_idx + pct_idx))
    K = min(25, max(12, len(threshold_idx)))
    retrieved = [valid_jobs[i] for i in combined[:K]]

    student_set = {s.name.lower() for s in student.skills}
    skill_to_jobs: dict[str, set] = defaultdict(set)

    for job in retrieved:
        for skill in job.required_skills:
            if skill.name.lower() not in student_set:
                skill_to_jobs[skill.name].add(id(job))

    if not skill_to_jobs:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="rag")

    sorted_skills = sorted(skill_to_jobs.items(), key=lambda x: len(x[1]), reverse=True)

    top_missing = [
        SkillGapItem(skill=name, unlocks_jobs=len(ids))
        for name, ids in sorted_skills[:8]
    ]

    learning_path: list[str] = []
    covered: set = set()
    remaining = dict(sorted_skills)

    while remaining and len(learning_path) < 6:
        best = max(remaining, key=lambda s: len(remaining[s] - covered))
        if not remaining[best] - covered:
            break
        learning_path.append(best)
        covered |= remaining[best]
        del remaining[best]

    return SkillGapResponse(top_missing=top_missing, learning_path=learning_path, approach="rag")


def analyse_collaborative_filtering(student: Student, jobs: list) -> SkillGapResponse:
    all_skills_ordered = sorted({
        skill
        for skills in COURSE_SKILL_PROFILES.values()
        for skill in skills
    })
    skill_idx  = {s: i for i, s in enumerate(all_skills_ordered)}
    n_skills   = len(all_skills_ordered)
    profiles   = list(COURSE_SKILL_PROFILES.keys())
    n_profiles = len(profiles)

    matrix = np.zeros((n_profiles, n_skills))
    for i, course in enumerate(profiles):
        for skill in COURSE_SKILL_PROFILES[course]:
            if skill in skill_idx:
                matrix[i, skill_idx[skill]] = 1.0

    student_set = {s.name.lower() for s in student.skills}
    student_vec = np.zeros(n_skills)
    for skill, idx in skill_idx.items():
        if skill.lower() in student_set:
            student_vec[idx] = 1.0

    s_norm = np.linalg.norm(student_vec)
    if s_norm == 0:
        similarities = np.ones(n_profiles) / n_profiles
    else:
        s_n    = student_vec / s_norm
        m_norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        m_norms[m_norms == 0] = 1.0
        similarities = (matrix / m_norms) @ s_n

    skill_score: dict[str, float] = {}
    skill_profile_count: dict[str, int] = {}

    for i, course in enumerate(profiles):
        sim = float(similarities[i])
        if sim <= 0:
            continue
        for skill in COURSE_SKILL_PROFILES[course]:
            if skill.lower() not in student_set:
                skill_score[skill]         = skill_score.get(skill, 0.0) + sim
                skill_profile_count[skill] = skill_profile_count.get(skill, 0) + 1

    if not skill_score:
        return SkillGapResponse(top_missing=[], learning_path=[], approach="cf")

    sorted_skills = sorted(skill_score.items(), key=lambda x: x[1], reverse=True)

    top_missing = [
        SkillGapItem(skill=name, unlocks_jobs=skill_profile_count.get(name, 0))
        for name, _ in sorted_skills[:8]
    ]
    learning_path = [name for name, _ in sorted_skills[:6]]

    return SkillGapResponse(top_missing=top_missing, learning_path=learning_path, approach="cf")


Approach = Literal["greedy", "semantic", "rag", "cf"]


def analyse(student: Student, jobs: list, approach: Approach = "semantic") -> SkillGapResponse:
    if approach == "greedy":
        return analyse_greedy(student, jobs)
    if approach == "rag":
        return analyse_rag(student, jobs)
    if approach == "cf":
        return analyse_collaborative_filtering(student, jobs)
    return analyse_semantic(student, jobs)
