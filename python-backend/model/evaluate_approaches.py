"""
Skill Gap Approach Comparison — standalone evaluation script.
Tests all four approaches: Greedy Set Cover, GISMABERT Semantic, RAG-Inspired,
and Collaborative Filtering against the 36-job seed corpus.

Produces the numbers reported in Table 5.3 of the dissertation.

No running database required. Approach B loads the fine-tuned GISMABERT model
from the path given as a CLI argument, the GISMABERT_PATH environment variable,
or the default python-backend/gismabert/ directory. When the model is absent,
Approach B falls back to TF-IDF and the output is labelled as a proxy run.

Metrics:
  Dom.Precision  -- % of top-5 suggested skills in the student's programme domain
  Dom.Coverage   -- % of domain jobs unlocked by the 6-skill learning path
  Full.Coverage  -- % of all 36 seed jobs unlocked by the 6-skill learning path
  Time (ms)      -- wall-clock response time

Usage:
    python model/evaluate_approaches.py
    python model/evaluate_approaches.py /path/to/gismabert
"""

from __future__ import annotations

import os
import sys
import time
import textwrap
from collections import defaultdict
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------------------
# Lightweight stand-ins for the ORM models used in skill_gap.py
# ---------------------------------------------------------------------------

class _Skill:
    def __init__(self, name: str):
        self.name = name

class _Student:
    _c = 0
    def __init__(self, label: str, course: str, skills: list[str]):
        _Student._c += 1
        self.id     = _Student._c
        self.label  = label
        self.course = course
        self.skills = [_Skill(s) for s in skills]

class _Job:
    _c = 0
    def __init__(self, title: str, skills: list[str], domain: str):
        _Job._c += 1
        self.id              = _Job._c
        self.title           = title
        self.required_skills = [_Skill(s) for s in skills]
        self.domain          = domain


# ---------------------------------------------------------------------------
# 36-job seed corpus
# ---------------------------------------------------------------------------

_RAW = [
    ("Backend Python Developer",    ["Python","FastAPI","PostgreSQL","Docker","Git"],            "Computer Science"),
    ("Full Stack Developer",        ["React","Node.js","TypeScript","SQL","Git"],                "Computer Science"),
    ("Software Engineer Intern",    ["Java","SQL","Git","Agile"],                               "Computer Science"),
    ("DevOps Engineer",             ["Docker","AWS","Git","Python","Linux"],                    "Computer Science"),
    ("Frontend Developer",          ["React","JavaScript","TypeScript","CSS","Git"],            "Computer Science"),
    ("Cloud Engineer",              ["AWS","Docker","Python","Linux","Git"],                    "Computer Science"),
    ("Mobile Developer (Android)",  ["Java","Git","SQL","Agile"],                               "Computer Science"),
    ("Junior Software Developer",   ["Python","JavaScript","SQL","Git"],                        "Computer Science"),
    ("Data Scientist",              ["Python","Machine Learning","SQL","Data Analysis","Git"],  "Data Science"),
    ("Machine Learning Engineer",   ["Python","Machine Learning","Docker","SQL","Git"],         "Data Science"),
    ("Data Analyst",                ["SQL","Python","Excel","Tableau","Data Analysis"],         "Data Science"),
    ("BI Analyst",                  ["SQL","Power BI","Excel","Data Analysis"],                 "Data Science"),
    ("Data Engineer",               ["Python","SQL","Docker","AWS","Git"],                      "Data Science"),
    ("Data Science Intern",         ["Python","Machine Learning","SQL","Data Analysis"],        "Data Science"),
    ("Analytics Engineer",          ["SQL","Python","Data Analysis","Git"],                     "Data Science"),
    ("Business Analyst",            ["Excel","SQL","Data Analysis","Power BI","Agile"],         "Business Administration"),
    ("Management Consultant",       ["Excel","Data Analysis","Agile","SAP"],                   "Business Administration"),
    ("Operations Manager",          ["Excel","SAP","Data Analysis","Agile"],                   "Business Administration"),
    ("Strategy Analyst Intern",     ["Excel","Data Analysis","SQL"],                           "Business Administration"),
    ("Project Manager",             ["Agile","Excel","SAP","Data Analysis"],                   "Business Administration"),
    ("Financial Analyst",           ["Excel","SQL","Data Analysis","Power BI"],                "Finance"),
    ("Investment Banking Analyst",  ["Excel","Data Analysis","SQL"],                           "Finance"),
    ("Finance Intern",              ["Excel","SAP","Data Analysis"],                           "Finance"),
    ("Risk Analyst",                ["SQL","Excel","Python","Data Analysis"],                   "Finance"),
    ("Digital Marketing Analyst",   ["Excel","Data Analysis","SQL","Tableau"],                 "Marketing"),
    ("Marketing Manager",           ["Excel","Data Analysis","Agile"],                         "Marketing"),
    ("Growth Marketing Intern",     ["Excel","Data Analysis","SQL"],                           "Marketing"),
    ("UX Designer",                 ["Figma","JavaScript","Agile","Git"],                      "Digital Business"),
    ("Product Manager",             ["Agile","SQL","Data Analysis","Figma"],                   "Digital Business"),
    ("Product Designer Intern",     ["Figma","Agile"],                                         "Digital Business"),
    ("Supply Chain Analyst",        ["Excel","SAP","Data Analysis","SQL"],                     "International Management"),
    ("Logistics Manager",           ["SAP","Excel","Data Analysis"],                           "International Management"),
    ("International Trade Analyst", ["Excel","SAP","Data Analysis","SQL"],                     "International Management"),
    ("Remote Python Developer",     ["Python","SQL","Docker","Git"],                           "Computer Science"),
    ("Part-time Data Analyst",      ["SQL","Excel","Data Analysis","Tableau"],                 "Data Science"),
    ("Freelance Frontend Dev",      ["React","JavaScript","TypeScript","CSS"],                 "Computer Science"),
]
ALL_JOBS = [_Job(t, s, d) for t, s, d in _RAW]


# ---------------------------------------------------------------------------
# Domain skill taxonomy — ground truth for Domain Precision metric
# ---------------------------------------------------------------------------

DOMAIN_SKILLS: dict[str, set[str]] = {
    "Computer Science":        {"Python","JavaScript","TypeScript","Java","React","Node.js","Docker","AWS","Git","Linux","SQL","FastAPI","PostgreSQL","CSS"},
    "Data Science":            {"Python","Machine Learning","SQL","Data Analysis","Tableau","Power BI","Excel","NumPy","Pandas","TensorFlow","Statistics"},
    "Business Administration": {"Excel","SAP","Data Analysis","Agile","Power BI","SQL","CRM","Business Strategy"},
    "Finance":                 {"Excel","SQL","Data Analysis","Power BI","SAP","Python","Financial Analysis"},
    "Marketing":               {"Excel","Data Analysis","SQL","Tableau","Agile","Figma","SEO","Google Analytics"},
    "Digital Business":        {"Figma","Agile","SQL","Data Analysis","JavaScript","Python","React","UX Design"},
    "International Management":{"Excel","SAP","Data Analysis","SQL","Supply Chain","Leadership"},
}


# ---------------------------------------------------------------------------
# Test student profiles (4 enrolled students + 1 cold-start edge case)
# ---------------------------------------------------------------------------

TEST_STUDENTS = [
    _Student("Student A -- CS",         "Computer Science",        ["Python", "Git"]),
    _Student("Student B -- DS",         "Data Science",            ["Python", "SQL"]),
    _Student("Student C -- MBA",        "Business Administration", ["Excel", "Agile"]),
    _Student("Student D -- Finance",    "Finance",                 ["Excel"]),
    _Student("Cold-start (no skills)",  "Computer Science",        []),
]


# ---------------------------------------------------------------------------
# GISMA course profiles used by Collaborative Filtering (9x56 binary matrix)
# ---------------------------------------------------------------------------

COURSE_SKILL_PROFILES: dict[str, list[str]] = {
    "Computer Science":         ["Python","JavaScript","TypeScript","Java","React","Node.js","SQL","Git","Docker","Linux","AWS","PostgreSQL","FastAPI","CSS"],
    "Data Science":             ["Python","SQL","Machine Learning","Data Analysis","Tableau","Power BI","Excel","Git","Statistics","NumPy","Pandas"],
    "Business Administration":  ["Excel","SAP","Data Analysis","Agile","SQL","Power BI","CRM","Business Strategy"],
    "Finance & Accounting":     ["Excel","SQL","Data Analysis","Power BI","SAP","Python","Financial Analysis","Bloomberg Terminal"],
    "Marketing Management":     ["Excel","Data Analysis","SQL","Tableau","SEO","Google Analytics","Social Media Marketing","Figma"],
    "International Management": ["Excel","SAP","Data Analysis","SQL","Leadership","Negotiation","Supply Chain"],
    "Digital Business":         ["Python","SQL","Data Analysis","Agile","Figma","React","UX Design","JavaScript"],
    "Project Management":       ["Agile","Scrum","Jira","Risk Management","Excel","SQL","Data Analysis","MS Project"],
    "Human Resource Management":["Excel","Recruitment","HRIS","Payroll","Training and Development","Performance Management","Labour Law"],
}


# ---------------------------------------------------------------------------
# Approach A: Greedy Set Cover (Chvatal, 1979)
# ---------------------------------------------------------------------------

def _greedy(student: _Student, jobs: list[_Job]) -> tuple[list[str], list[str]]:
    have = {s.name.lower() for s in student.skills}
    s2j: dict[str, set[int]] = defaultdict(set)
    for j in jobs:
        for sk in j.required_skills:
            if sk.name.lower() not in have:
                s2j[sk.name].add(j.id)
    if not s2j:
        return [], []
    ss = sorted(s2j.items(), key=lambda x: len(x[1]), reverse=True)
    path, covered, rem = [], set(), dict(ss)
    while rem and len(path) < 6:
        best = max(rem, key=lambda s: len(rem[s] - covered))
        if not (rem[best] - covered):
            break
        path.append(best)
        covered |= rem[best]
        del rem[best]
    return [n for n, _ in ss[:5]], path


# ---------------------------------------------------------------------------
# Encoder: GISMABERT (fine-tuned) or TF-IDF proxy
# ---------------------------------------------------------------------------

def _build_tfidf(docs: list[str]):
    vocab: dict[str, int] = {}
    for doc in docs:
        for w in doc.lower().split():
            if w not in vocab:
                vocab[w] = len(vocab)
    N = len(docs)
    df = np.zeros(len(vocab))
    for doc in docs:
        seen = set(doc.lower().split())
        for w in seen:
            if w in vocab:
                df[vocab[w]] += 1
    idf = np.log((N + 1) / (df + 1)) + 1

    def vectorise(text: str) -> np.ndarray:
        v = np.zeros(len(vocab))
        words = text.lower().split()
        for w in words:
            if w in vocab:
                v[vocab[w]] += 1
        if words:
            v /= len(words)
        v *= idf
        norm = np.linalg.norm(v)
        return v / norm if norm > 0 else v

    return vectorise


def _try_load_model():
    """
    Load the fine-tuned GISMABERT model.
    Search order: CLI argument > GISMABERT_PATH env var > default gismabert/ directory.
    Returns None if the model is not found or sentence-transformers is not installed.
    """
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        print("  [encoder] sentence-transformers not installed — using TF-IDF proxy")
        return None

    if len(sys.argv) > 1:
        candidate = Path(sys.argv[1]).expanduser().resolve()
        source = "CLI argument"
    elif os.getenv("GISMABERT_PATH"):
        candidate = Path(os.environ["GISMABERT_PATH"]).expanduser().resolve()
        source = "GISMABERT_PATH env var"
    else:
        candidate = Path(__file__).resolve().parents[1] / "gismabert"
        source = "default path"

    if not candidate.exists():
        print(f"  [encoder] model not found at {candidate} ({source}) — using TF-IDF proxy")
        return None

    try:
        model = SentenceTransformer(str(candidate))
        print(f"  [encoder] GISMABERT loaded from {candidate} ({source})")
        return model
    except Exception as exc:
        print(f"  [encoder] failed to load model: {exc} — using TF-IDF proxy")
        return None


_MODEL = None
_MODEL_CHECKED = False


def _encode(texts: list[str]) -> np.ndarray:
    global _MODEL, _MODEL_CHECKED
    if not _MODEL_CHECKED:
        _MODEL = _try_load_model()
        _MODEL_CHECKED = True
    if _MODEL:
        return _MODEL.encode(texts, show_progress_bar=False)
    vec = _build_tfidf(texts)
    return np.array([vec(t) for t in texts])


def _student_text(student: _Student) -> str:
    skills = ", ".join(s.name for s in student.skills) or "no skills"
    return f"{student.course} student. Skills: {skills}"


# ---------------------------------------------------------------------------
# Approach B: GISMABERT Semantic Similarity
# ---------------------------------------------------------------------------

def _semantic(student: _Student, jobs: list[_Job]) -> tuple[list[str], list[str]]:
    valid, texts = [], []
    for j in jobs:
        t = ", ".join(sk.name for sk in j.required_skills)
        if t:
            valid.append(j)
            texts.append(f"{j.title}. {t}")
    if not valid:
        return [], []
    all_texts = [_student_text(student)] + texts
    embs = _encode(all_texts)
    s_emb, j_embs = embs[0], embs[1:]
    s_n = s_emb / (np.linalg.norm(s_emb) + 1e-9)
    j_n = j_embs / (np.linalg.norm(j_embs, axis=1, keepdims=True) + 1e-9)
    sims = j_n @ s_n
    K = min(30, len(valid))
    have = {s.name.lower() for s in student.skills}
    weight: dict[str, float] = defaultdict(float)
    for i in sims.argsort()[::-1][:K]:
        for sk in valid[i].required_skills:
            if sk.name.lower() not in have:
                weight[sk.name] += float(sims[i])
    ss = sorted(weight.items(), key=lambda x: x[1], reverse=True)
    return [n for n, _ in ss[:5]], [n for n, _ in ss[:6]]


# ---------------------------------------------------------------------------
# Approach C: RAG-Inspired Retrieval (Lewis et al., 2020)
# ---------------------------------------------------------------------------

def _rag(student: _Student, jobs: list[_Job]) -> tuple[list[str], list[str]]:
    valid, texts = [], []
    for j in jobs:
        t = ", ".join(sk.name for sk in j.required_skills)
        if t:
            valid.append(j)
            texts.append(f"{j.title}. {t}")
    if not valid:
        return [], []
    all_texts = [_student_text(student)] + texts
    embs = _encode(all_texts)
    q_emb, j_embs = embs[0], embs[1:]
    q_n = q_emb / (np.linalg.norm(q_emb) + 1e-9)
    j_n = j_embs / (np.linalg.norm(j_embs, axis=1, keepdims=True) + 1e-9)
    scores = j_n @ q_n
    K = min(max(int(len(valid) * 0.6), 12), 25)
    retrieved = [valid[i] for i in scores.argsort()[::-1][:K]]
    have = {s.name.lower() for s in student.skills}
    s2j: dict[str, set] = defaultdict(set)
    for j in retrieved:
        for sk in j.required_skills:
            if sk.name.lower() not in have:
                s2j[sk.name].add(id(j))
    if not s2j:
        return [], []
    ss = sorted(s2j.items(), key=lambda x: len(x[1]), reverse=True)
    path, covered, rem = [], set(), dict(ss)
    while rem and len(path) < 6:
        best = max(rem, key=lambda s: len(rem[s] - covered))
        if not (rem[best] - covered):
            break
        path.append(best)
        covered |= rem[best]
        del rem[best]
    return [n for n, _ in ss[:5]], path


# ---------------------------------------------------------------------------
# Approach D: Collaborative Filtering (Koren et al., 2009)
# ---------------------------------------------------------------------------

def _cf(student: _Student, _jobs: list[_Job]) -> tuple[list[str], list[str]]:
    all_skills_ordered = sorted({sk for v in COURSE_SKILL_PROFILES.values() for sk in v})
    skill_idx = {s: i for i, s in enumerate(all_skills_ordered)}
    n = len(all_skills_ordered)
    profiles = list(COURSE_SKILL_PROFILES.keys())
    matrix = np.zeros((len(profiles), n))
    for i, course in enumerate(profiles):
        for sk in COURSE_SKILL_PROFILES[course]:
            if sk in skill_idx:
                matrix[i, skill_idx[sk]] = 1.0
    have = {s.name.lower() for s in student.skills}
    sv = np.zeros(n)
    for sk, idx in skill_idx.items():
        if sk.lower() in have:
            sv[idx] = 1.0
    s_norm = np.linalg.norm(sv)
    if s_norm == 0:
        sims = np.ones(len(profiles)) / len(profiles)
    else:
        sv_n = sv / s_norm
        m_n = matrix / (np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-9)
        sims = m_n @ sv_n
    score: dict[str, float] = {}
    for i, course in enumerate(profiles):
        sim = float(sims[i])
        if sim <= 0:
            continue
        for sk in COURSE_SKILL_PROFILES[course]:
            if sk.lower() not in have:
                score[sk] = score.get(sk, 0.0) + sim
    if not score:
        return [], []
    ss = sorted(score.items(), key=lambda x: x[1], reverse=True)
    return [n for n, _ in ss[:5]], [n for n, _ in ss[:6]]


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def _domain_precision(student: _Student, top5: list[str]) -> float:
    if not top5:
        return 0.0
    ds = {s.lower() for s in DOMAIN_SKILLS.get(student.course, set())}
    return round(sum(1 for s in top5 if s.lower() in ds) / len(top5) * 100, 1)

def _domain_coverage(student: _Student, path: list[str], jobs: list[_Job]) -> float:
    domain_jobs = [j for j in jobs if j.domain == student.course]
    if not domain_jobs:
        return 0.0
    have = {s.name.lower() for s in student.skills} | {s.lower() for s in path}
    unlocked = sum(1 for j in domain_jobs if all(sk.name.lower() in have for sk in j.required_skills))
    return round(unlocked / len(domain_jobs) * 100, 1)

def _full_coverage(student: _Student, path: list[str], jobs: list[_Job]) -> float:
    have = {s.name.lower() for s in student.skills} | {s.lower() for s in path}
    unlocked = sum(1 for j in jobs if all(sk.name.lower() in have for sk in j.required_skills))
    return round(unlocked / len(jobs) * 100, 1)


# ---------------------------------------------------------------------------
# Main evaluation
# ---------------------------------------------------------------------------

APPROACHES: dict[str, callable] = {
    "Greedy Set Cover":     _greedy,
    "GISMABERT Semantic":   _semantic,
    "RAG-Inspired":         _rag,
    "Collaborative Filter": _cf,
}

W = 100

def run():
    print(f"\n{'='*W}")
    print("  GISMA Career Connect -- Skill Gap Approach Comparison")
    print(f"  Corpus: {len(ALL_JOBS)} jobs  |  Students: {len(TEST_STUDENTS)}  |  Approaches: {len(APPROACHES)}")
    print(f"{'='*W}\n")

    agg: dict[str, dict] = {a: {"dp": [], "fc": [], "dc": [], "ms": []} for a in APPROACHES}

    for student in TEST_STUDENTS:
        print(f"  Student : {student.label}")
        print(f"  Course  : {student.course}")
        print(f"  Skills  : {', '.join(s.name for s in student.skills) or '(none)'}")
        print(f"  {'-'*96}")
        print(f"  {'Approach':<24} {'Top-5 Missing Skills':<42} {'Dom%':>5} {'Full%':>6} {'DomCov%':>8} {'ms':>6}")
        print(f"  {'-'*96}")

        for name, fn in APPROACHES.items():
            t0 = time.perf_counter()
            top5, path = fn(student, ALL_JOBS)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            dp = _domain_precision(student, top5)
            fc = _full_coverage(student, path, ALL_JOBS)
            dc = _domain_coverage(student, path, ALL_JOBS)
            agg[name]["dp"].append(dp)
            agg[name]["fc"].append(fc)
            agg[name]["dc"].append(dc)
            agg[name]["ms"].append(ms)
            s_str = textwrap.shorten(", ".join(top5) if top5 else "-", 41, placeholder="...")
            print(f"  {name:<24} {s_str:<42} {dp:>4}% {fc:>5}% {dc:>7}% {ms:>5}")

        print()

    print(f"\n{'='*W}")
    print("  SUMMARY -- Averages across 4 student profiles (cold-start excluded)")
    print(f"{'='*W}")
    print(f"  {'Approach':<24} {'Avg Dom.Precision':>19} {'Avg Full.Cov':>13} {'Avg Dom.Cov':>12} {'Avg ms':>8}")
    print(f"  {'-'*80}")

    for name, v in agg.items():
        dp_vals = v["dp"][:-1]
        fc_vals = v["fc"][:-1]
        dc_vals = v["dc"][:-1]
        ms_vals = v["ms"][:-1]
        adp = round(sum(dp_vals) / len(dp_vals), 1)
        afc = round(sum(fc_vals) / len(fc_vals), 1)
        adc = round(sum(dc_vals) / len(dc_vals), 1)
        ams = round(sum(ms_vals) / len(ms_vals), 1)
        print(f"  {name:<24} {adp:>18}% {afc:>12}% {adc:>11}% {ams:>7}")

    print(f"  {'-'*80}")
    print()
    print("  Dom.Precision : % of suggested skills in the student's own programme domain")
    print("  Full.Cov      : % of all 36 jobs the 6-skill learning path unlocks")
    print("  Dom.Cov       : % of domain-specific jobs the learning path unlocks")
    print("  ms            : wall-clock response time")
    print()

    # Table 5.3 expected values (4 students, cold-start excluded):
    #   Greedy Set Cover       45.0 %   19.4 %   11.1 %
    #   GISMABERT Semantic     55.0 %   64.4 %   37.5 %   (selected)
    #   RAG-Inspired           65.0 %   13.1 %    6.3 %
    #   Collaborative Filter   65.0 %   55.6 %   36.8 %
    TABLE_5_3 = {
        "Greedy Set Cover":     {"dp": 45.0, "dc": 19.4, "fc": 11.1},
        "GISMABERT Semantic":   {"dp": 55.0, "dc": 64.4, "fc": 37.5},
        "RAG-Inspired":         {"dp": 65.0, "dc": 13.1, "fc":  6.3},
        "Collaborative Filter": {"dp": 65.0, "dc": 55.6, "fc": 36.8},
    }
    TOL = 2.0  # tolerance in percentage points

    encoder_label = "GISMABERT" if _MODEL is not None else "TF-IDF proxy"
    print(f"{'='*W}")
    print(f"  TABLE 5.3 VALIDATION  (encoder: {encoder_label})")
    print(f"{'='*W}")
    print(f"  {'Approach':<24} {'Dom.Prec':>10} {'Dom.Cov':>9} {'Full.Cov':>10}  {'Result':>8}")
    print(f"  {'-'*68}")

    all_ok = True
    for name, expected in TABLE_5_3.items():
        v = agg.get(name)
        if v is None:
            continue
        adp = round(sum(v["dp"][:-1]) / 4, 1)
        adc = round(sum(v["dc"][:-1]) / 4, 1)
        afc = round(sum(v["fc"][:-1]) / 4, 1)
        ok = (abs(adp - expected["dp"]) <= TOL and
              abs(adc - expected["dc"]) <= TOL and
              abs(afc - expected["fc"]) <= TOL)
        if not ok:
            all_ok = False
        result = "PASS" if ok else "FAIL"
        print(
            f"  {name:<24}"
            f"  {adp:>5}% (exp {expected['dp']:>4}%)"
            f"  {adc:>5}% (exp {expected['dc']:>4}%)"
            f"  {afc:>5}% (exp {expected['fc']:>4}%)"
            f"  {result:>8}"
        )

    print(f"  {'-'*68}")
    if _MODEL is not None:
        if all_ok:
            print("  All approaches match Table 5.3 within +/-2 pp tolerance.")
        else:
            print("  One or more approaches deviate from Table 5.3.")
            print("  Verify that gismabert/ contains the fine-tuned checkpoint.")
    else:
        print("  TF-IDF proxy active -- results above are not the thesis figures.")
        print("  Run with the fine-tuned model to reproduce Table 5.3:")
        print("    python model/evaluate_approaches.py /path/to/gismabert")
    print()


if __name__ == "__main__":
    run()
