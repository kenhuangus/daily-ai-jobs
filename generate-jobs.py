#!/usr/bin/env python3
"""
Daily Agentic AI Jobs Briefing Generator
Fetches live, direct-apply job postings from official company ATS APIs
(Greenhouse, Ashby, Lever) across Agentic AI, Cybersecurity, FDE Engineering,
Frontier Models, Physical AI/Robotics, AI Science/Healthcare, Enterprise/Finance,
and Personal Agents. Enforces strict 300-day deduplication and generates a
modern job-board HTML site + 300-day archive for GitHub Pages.
"""

from __future__ import annotations

import concurrent.futures
import difflib
import hashlib
import html as html_lib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATE_FILE = ROOT / "templates" / "jobs-template.html"
OUTPUT_FILE = ROOT / "latest.html"
INDEX_FILE = ROOT / "index.html"
ARCHIVE_DIR = ROOT / "archive"
HISTORY_FILE = ROOT / "jobs-history.json"
TODAY_JSON_FILE = ROOT / "today-jobs.json"

RETENTION_DAYS = 300  # Never repeat a job for 300 days; keep 300 days of archives
MAX_PER_CATEGORY = 5
MAX_PER_COMPANY_PER_DAY = 2
TARGET_MIN_TOTAL = 28
TARGET_MAX_TOTAL = 36

# Verified live official ATS company job boards (public JSON APIs, direct official apply URLs)
JOB_BOARDS: list[tuple[str, str, str]] = [
    # Frontier AI, Models & Agentic AI
    ("ashby", "OpenAI", "openai"),
    ("greenhouse", "Anthropic", "anthropic"),
    ("ashby", "Cohere", "cohere"),
    ("ashby", "Perplexity", "perplexity"),
    ("greenhouse", "Scale AI", "scaleai"),
    ("greenhouse", "Together AI", "togetherai"),
    ("ashby", "Baseten", "baseten"),
    ("ashby", "Modal", "modal"),
    ("greenhouse", "Snorkel AI", "snorkelai"),
    ("ashby", "ElevenLabs", "elevenlabs"),
    ("ashby", "LangChain", "langchain"),
    ("ashby", "Cognition", "cognition"),
    ("ashby", "Sierra", "sierra"),
    ("ashby", "Decagon", "decagon"),
    ("ashby", "Harvey", "harvey"),
    ("greenhouse", "Glean", "gleanwork"),
    ("ashby", "Writer", "writer"),
    ("ashby", "Replit", "replit"),
    ("greenhouse", "Vercel", "vercel"),
    ("greenhouse", "Arize AI", "arizeai"),
    ("ashby", "Linear", "linear"),
    ("ashby", "Mercor", "mercor"),
    # FDE & Enterprise AI / Finance
    ("lever", "Palantir", "palantir"),
    ("greenhouse", "Databricks", "databricks"),
    ("ashby", "Snowflake", "snowflake"),
    ("greenhouse", "Stripe", "stripe"),
    ("ashby", "Ramp", "ramp"),
    # Cybersecurity & AI Security
    ("greenhouse", "Cloudflare", "cloudflare"),
    ("greenhouse", "Okta", "okta"),
    ("greenhouse", "Rubrik", "rubrik"),
    ("greenhouse", "Datadog", "datadog"),
    ("greenhouse", "Chainguard", "chainguard"),
    ("greenhouse", "Tailscale", "tailscale"),
    ("greenhouse", "Huntress", "huntress"),
    ("ashby", "1Password", "1password"),
    ("ashby", "Vanta", "vanta"),
    # Physical AI & Robotics
    ("greenhouse", "Figure AI", "figureai"),
    ("ashby", "Physical Intelligence", "physicalintelligence"),
    ("ashby", "1X Technologies", "1x"),
    ("greenhouse", "Apptronik", "apptronik"),
    ("greenhouse", "Agility Robotics", "agilityrobotics"),
    ("greenhouse", "Anduril", "andurilindustries"),
    # AI for Science, Biotech & Healthcare
    ("greenhouse", "Isomorphic Labs", "isomorphiclabs"),
    ("ashby", "Chai Discovery", "chaidiscovery"),
    ("ashby", "Abridge", "abridge"),
    ("greenhouse", "Recursion", "recursionpharmaceuticals"),
    ("lever", "Rigetti", "rigetti"),
]

# Categories in display order (mirrors Agentic AI news + Cybersecurity, FDE, Models)
CATEGORY_ORDER = [
    ("Agentic AI Engineering", "Agentic AI"),
    ("Cybersecurity & AI Security", "Cybersecurity"),
    ("Forward Deployed Engineering (FDE)", "FDE Engineering"),
    ("Foundation & Frontier Models", "Models"),
    ("Physical AI & Robotics", "Physical AI"),
    ("AI Science & Healthcare", "Science & Health"),
    ("Enterprise, Finance & AI Economy", "Enterprise & Finance"),
    ("Personal Agents & Consumer AI", "Personal Agents"),
]

# Companies strongly associated with specific domains (used as gentle tie-breaker)
COMPANY_DOMAIN_HINTS = {
    "Cloudflare": "Cybersecurity & AI Security",
    "Okta": "Cybersecurity & AI Security",
    "Rubrik": "Cybersecurity & AI Security",
    "Chainguard": "Cybersecurity & AI Security",
    "Tailscale": "Cybersecurity & AI Security",
    "Huntress": "Cybersecurity & AI Security",
    "1Password": "Cybersecurity & AI Security",
    "Vanta": "Cybersecurity & AI Security",
    "CrowdStrike": "Cybersecurity & AI Security",
    "Palo Alto Networks": "Cybersecurity & AI Security",
    "Hugging Face": "Foundation & Frontier Models",
    "Snowflake": "Enterprise, Finance & AI Economy",
    "Salesforce": "Agentic AI Engineering",
    "Amazon / AWS": "Foundation & Frontier Models",
    "Microsoft": "Agentic AI Engineering",
    "Apple": "Foundation & Frontier Models",
    "Figure AI": "Physical AI & Robotics",
    "Physical Intelligence": "Physical AI & Robotics",
    "1X Technologies": "Physical AI & Robotics",
    "Apptronik": "Physical AI & Robotics",
    "Agility Robotics": "Physical AI & Robotics",
    "Isomorphic Labs": "AI Science & Healthcare",
    "Chai Discovery": "AI Science & Healthcare",
    "Abridge": "AI Science & Healthcare",
    "Recursion": "AI Science & Healthcare",
    "Rigetti": "AI Science & Healthcare",
    "ElevenLabs": "Personal Agents & Consumer AI",
    "Perplexity": "Personal Agents & Consumer AI",
    "LangChain": "Agentic AI Engineering",
    "Cognition": "Agentic AI Engineering",
    "Sierra": "Agentic AI Engineering",
    "Decagon": "Agentic AI Engineering",
    "Arize AI": "Agentic AI Engineering",
}

AVATAR_PALETTE = [
    "#4f46e5", "#0f766e", "#2563eb", "#7c3aed", "#0284c7",
    "#be123c", "#b45309", "#15803d", "#334155", "#6d28d9",
]

NON_TECH_EXCLUSIONS = (
    "recruiter", "recruiting", "talent acquisition", "executive assistant",
    "office manager", "workplace", "facilities", "receptionist", "chef",
    "barista", "janitor", "payroll", "accounts payable", "accounts receivable",
    "legal counsel", "paralegal", "corporate counsel", "tax manager",
    "real estate", "events manager", "brand designer", "copywriter",
    "account executive", "sales development representative", "sdr", "bdr",
    "business development representative", "deal desk", "revenue operations",
    "people partner", "hr business partner", "compensation", "benefits",
    "procurement", "travel coordinator", "video producer",
    "technical support", "support engineer", "account manager", "customer success",
    "customer support", "it support", "help desk", "sales engineer",
)

STOPWORDS = {
    "the", "a", "an", "and", "or", "in", "on", "at", "to", "for", "of", "with",
    "by", "from", "as", "is", "are", "senior", "sr", "staff", "principal",
    "lead", "junior", "jr", "ii", "iii", "iv", "i", "remote", "hybrid", "us",
    "usa", "uk", "eu", "nyc", "sf", "san", "francisco", "new", "york",
}


# ---------------------------------------------------------------------------
# Text & URL helpers
# ---------------------------------------------------------------------------
def canonical_job_url(url: str) -> str:
    """Normalize a job posting URL for reliable 300-day deduplication."""
    if not url:
        return ""
    try:
        p = urllib.parse.urlparse(url.strip())
        # Keep scheme/netloc/path (strip tracking query params except Greenhouse gh_jid)
        qs = urllib.parse.parse_qs(p.query)
        keep_q = f"?gh_jid={qs['gh_jid'][0]}" if "gh_jid" in qs else ""
        return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}{keep_q}"
    except Exception:
        return url.strip().lower()


def strip_html(raw: str) -> str:
    """Convert HTML job descriptions cleanly to plain text."""
    if not raw:
        return ""
    txt = raw
    for _ in range(3):
        unesc = html_lib.unescape(txt)
        if unesc == txt:
            break
        txt = unesc
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", txt, flags=re.I | re.S)
    txt = re.sub(r"<(br|p|div|li|h[1-6])[^>]*>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


def extract_brief_description(raw_text: str, company: str, title: str, max_chars: int = 235) -> str:
    """Extract a crisp 1-3 sentence role description, skipping generic 'About Us' boilerplate."""
    plain = strip_html(raw_text)
    if not plain:
        return f"Join {company} as a {title} working on high-impact AI, engineering, and production systems."

    lines = [ln.strip(" •-*–—\t") for ln in plain.splitlines() if ln.strip()]

    # Look for role-specific sections first ("About the Role", "What you'll do", "The Role", "Responsibilities")
    role_markers = (
        "about the role", "the role", "what you'll do", "what you will do",
        "in this role", "as a ", "as an ", "responsibilities", "your impact",
        "overview", "job description", "about the team", "the opportunity",
    )
    boilerplate_starts = (
        "about us", "who we are", "our mission", "about " + company.lower(),
        "equal opportunity", "we are an equal", "base salary", "compensation",
        "benefits", "perks", "apply for", "location:", "department:",
        "employment type", "privacy notice", "notice to", "e-verify",
        "special note", "please note", "note:", "we are open to candidates",
        "this role can be", "this position is", "workplace:", "hybrid:",
    )

    candidate_paras: list[str] = []
    start_idx = 0
    for i, ln in enumerate(lines[:20]):
        low = ln.lower().rstrip(":")
        if any(low == m or low.startswith(m) for m in role_markers) and len(ln) < 70:
            start_idx = i + 1
            break

    for ln in lines[start_idx:]:
        low = ln.lower()
        if len(ln) < 35:
            continue
        if any(low.startswith(bp) for bp in boilerplate_starts):
            continue
        if "equal opportunity employer" in low or "regardless of race" in low:
            continue
        # Skip pure salary range lines
        if re.match(r"^\$[\d,]+\s*[-–—]\s*\$[\d,]+", ln):
            continue
        candidate_paras.append(ln)
        if sum(len(p) for p in candidate_paras) >= max_chars + 80:
            break

    if not candidate_paras:
        # Fallback to first substantial non-legal paragraph
        for ln in lines:
            low = ln.lower()
            if len(ln) >= 40 and "equal opportunity" not in low and not re.match(r"^\$[\d,]+", ln):
                candidate_paras.append(ln)
                if sum(len(p) for p in candidate_paras) >= max_chars:
                    break

    joined = re.sub(r"\s+", " ", " ".join(candidate_paras)).strip()
    if not joined:
        return f"Join {company} as a {title} working on high-impact AI, engineering, and production systems."

    if len(joined) <= max_chars:
        return joined

    cut = joined[:max_chars]
    # Prefer ending cleanly at a sentence boundary
    m = re.search(r"^(.{90,}[.!?])\s", cut)
    if m:
        return m.group(1).strip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-—") + "..."


def normalize_title_words(title: str) -> list[str]:
    t = re.sub(r"[^a-z0-9\s]", " ", (title or "").lower())
    return [w for w in t.split() if w not in STOPWORDS and len(w) > 1]


def title_similarity(words_a: list[str], words_b: list[str]) -> float:
    if not words_a or not words_b:
        return 0.0
    sa, sb = set(words_a), set(words_b)
    jacc = len(sa & sb) / len(sa | sb)
    seq = difflib.SequenceMatcher(None, " ".join(words_a), " ".join(words_b)).ratio()
    return max(jacc, seq)


def parse_iso_dt(raw: str | int | None) -> datetime:
    if isinstance(raw, (int, float)) and raw > 0:
        # Lever timestamps are epoch ms
        ts = raw / 1000.0 if raw > 1e12 else float(raw)
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except Exception:
            pass
    if isinstance(raw, str) and raw.strip():
        s = raw.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            pass
    return datetime(2020, 1, 1, tzinfo=timezone.utc)


def company_initials(company: str) -> str:
    parts = [p for p in re.split(r"[\s&/\-]+", company.strip()) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return company.strip()[:2].upper() or "AI"


def company_color(company: str) -> str:
    h = int(hashlib.md5(company.lower().encode("utf-8")).hexdigest()[:8], 16)
    return AVATAR_PALETTE[h % len(AVATAR_PALETTE)]


# ---------------------------------------------------------------------------
# ATS Fetchers (Greenhouse, Ashby, Lever)
# ---------------------------------------------------------------------------
def _http_get_json(url: str, timeout: int = 18, method: str = "GET", body: dict | None = None) -> dict | list | None:
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return None


# Direct Career Site Parsers for Big Tech & Major AI/Security Companies
WORKDAY_SITES: list[tuple[str, str, str, str, list[str]]] = [
    ("CrowdStrike", "crowdstrike.wd5.myworkdayjobs.com", "crowdstrike", "crowdstrikecareers", ["AI security", "agentic"]),
    ("Salesforce", "salesforce.wd12.myworkdayjobs.com", "salesforce", "External_Career_Site", ["Agentforce", "AI engineer"]),
    ("Adobe", "adobe.wd5.myworkdayjobs.com", "adobe", "external_experienced", ["generative AI", "AI security"]),
    ("Intel", "intel.wd1.myworkdayjobs.com", "intel", "External", ["AI engineer", "LLM"]),
    ("NVIDIA", "nvidia.wd5.myworkdayjobs.com", "nvidia", "NVIDIAExternalCareerSite", ["AI agent", "LLM"]),
]


def fetch_amazon_jobs() -> list[dict]:
    jobs: list[dict] = []
    seen: set[str] = set()
    for q in ("agentic AI", "AI security", "foundation model", "robotics engineer"):
        url = "https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(
            {"base_query": q, "result_limit": 15, "sort": "recent"}
        )
        data = _http_get_json(url, timeout=16)
        if not isinstance(data, dict):
            continue
        for j in data.get("jobs") or []:
            jp = (j.get("job_path") or "").strip()
            title = (j.get("title") or "").strip()
            if not title or not jp or jp in seen:
                continue
            seen.add(jp)
            dt = datetime(2020, 1, 1, tzinfo=timezone.utc)
            pd = (j.get("posted_date") or "").strip()
            if pd:
                try:
                    dt = datetime.strptime(pd, "%B %d, %Y").replace(tzinfo=timezone.utc)
                except Exception:
                    pass
            desc = " ".join(filter(None, [j.get("description_short") or "", j.get("basic_qualifications") or ""]))
            jobs.append({
                "company": "Amazon / AWS",
                "title": title,
                "url": f"https://www.amazon.jobs{jp}",
                "location": (j.get("location") or "Multiple Locations").strip(),
                "department": (j.get("business_category") or j.get("job_category") or "").strip(),
                "updated_at": dt,
                "description_raw": desc,
                "ats": "Amazon Careers",
            })
    return jobs


def fetch_apple_jobs() -> list[dict]:
    jobs: list[dict] = []
    seen: set[str] = set()
    for q in ("machine learning", "security engineer", "LLM", "robotics"):
        data = _http_get_json(
            "https://jobs.apple.com/api/v1/search",
            timeout=16,
            method="POST",
            body={"query": q, "filters": {}, "page": 1, "locale": "en-us", "sort": "newest"},
        )
        results = ((data or {}).get("res") or {}).get("searchResults") or [] if isinstance(data, dict) else []
        for j in results[:12]:
            pid = str(j.get("positionId") or "").strip()
            title = (j.get("postingTitle") or "").strip()
            slug = (j.get("transformedPostingTitle") or "").strip()
            if not pid or not title or pid in seen:
                continue
            seen.add(pid)
            locs = [loc.get("name", "") for loc in (j.get("locations") or []) if isinstance(loc, dict) and loc.get("name")]
            dt = datetime(2020, 1, 1, tzinfo=timezone.utc)
            pd = (j.get("postingDate") or "").strip()
            for fmt in ("%b %d, %Y", "%B %d, %Y"):
                try:
                    dt = datetime.strptime(pd, fmt).replace(tzinfo=timezone.utc)
                    break
                except Exception:
                    pass
            jobs.append({
                "company": "Apple",
                "title": title,
                "url": f"https://jobs.apple.com/en-us/details/{pid}/{slug}" if slug else f"https://jobs.apple.com/en-us/details/{pid}",
                "location": ", ".join(locs[:2]) or "Cupertino, CA",
                "department": ((j.get("team") or {}).get("teamName") or "").strip(),
                "updated_at": dt,
                "description_raw": j.get("jobSummary") or "",
                "ats": "Apple Jobs",
            })
    return jobs


def fetch_microsoft_jobs() -> list[dict]:
    jobs: list[dict] = []
    seen: set[str] = set()
    for q in ("agentic AI", "AI security"):
        url = "https://apply.careers.microsoft.com/api/pcsx/search?" + urllib.parse.urlencode(
            {"domain": "microsoft.com", "query": q, "start": 0}
        )
        data = _http_get_json(url, timeout=16)
        positions = ((data or {}).get("data") or {}).get("positions") or [] if isinstance(data, dict) else []
        for p in positions[:12]:
            pid = str(p.get("id") or "").strip()
            title = (p.get("name") or "").strip()
            purl = (p.get("positionUrl") or "").strip()
            if not title or not pid or pid in seen:
                continue
            seen.add(pid)
            if purl and not purl.startswith("http"):
                purl = "https://apply.careers.microsoft.com" + purl
            elif not purl:
                purl = f"https://apply.careers.microsoft.com/careers/job/{pid}"
            locs = p.get("locations") or []
            loc_str = ", ".join(str(x) for x in locs[:2]) if isinstance(locs, list) else str(locs or "Redmond, WA")
            jobs.append({
                "company": "Microsoft",
                "title": title,
                "url": purl,
                "location": loc_str or "Redmond, WA",
                "department": (p.get("department") or "").strip(),
                "updated_at": parse_iso_dt(p.get("postedTs")),
                "description_raw": p.get("description") or f"Build production {title} capabilities at Microsoft across {p.get('department') or 'AI engineering'}.",
                "ats": "Microsoft Careers",
            })
    return jobs


def fetch_huggingface_jobs() -> list[dict]:
    data = _http_get_json(
        "https://apply.workable.com/api/v3/accounts/huggingface/jobs",
        timeout=16,
        method="POST",
        body={"query": "", "location": [], "department": [], "worktype": [], "remote": []},
    )
    if not isinstance(data, dict):
        return []
    jobs: list[dict] = []
    for j in data.get("results") or []:
        sc = (j.get("shortcode") or "").strip()
        title = (j.get("title") or "").strip()
        if not sc or not title:
            continue
        loc_obj = j.get("location") or {}
        loc_parts = [loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")]
        loc_str = ", ".join(p for p in loc_parts if p) or "Remote"
        if j.get("remote") and "remote" not in loc_str.lower():
            loc_str = f"{loc_str} (Remote)"
        depts = j.get("department") or []
        jobs.append({
            "company": "Hugging Face",
            "title": title,
            "url": f"https://apply.workable.com/huggingface/j/{sc}/",
            "location": loc_str,
            "department": ", ".join(depts) if isinstance(depts, list) else str(depts),
            "updated_at": parse_iso_dt(j.get("published")),
            "description_raw": "",
            "_detail_url": f"https://apply.workable.com/api/v2/accounts/huggingface/jobs/{sc}",
            "_detail_type": "workable",
            "ats": "Hugging Face Careers",
        })
    return jobs


def fetch_smartrecruiters_jobs(company: str, slug: str, queries: list[str]) -> list[dict]:
    jobs: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?" + urllib.parse.urlencode({"q": q, "limit": 15})
        data = _http_get_json(url, timeout=16)
        if not isinstance(data, dict):
            continue
        for j in data.get("content") or []:
            jid = str(j.get("id") or "").strip()
            title = (j.get("name") or "").strip()
            if not jid or not title or jid in seen:
                continue
            seen.add(jid)
            loc_obj = j.get("location") or {}
            loc_parts = [loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")]
            loc_str = ", ".join(p for p in loc_parts if p) or "Multiple Locations"
            if loc_obj.get("remote") and "remote" not in loc_str.lower():
                loc_str = f"{loc_str} (Remote)"
            dept = ((j.get("department") or {}).get("label") or "").strip()
            jobs.append({
                "company": company,
                "title": title,
                "url": f"https://jobs.smartrecruiters.com/{slug}/{jid}",
                "location": loc_str,
                "department": dept,
                "updated_at": parse_iso_dt(j.get("releasedDate")),
                "description_raw": "",
                "_detail_url": j.get("ref") or f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{jid}",
                "_detail_type": "smartrecruiters",
                "ats": f"{company} Careers",
            })
    return jobs


def fetch_workday_site(company: str, host: str, tenant: str, site: str, queries: list[str]) -> list[dict]:
    jobs: list[dict] = []
    seen: set[str] = set()
    base_api = f"https://{host}/wday/cxs/{tenant}/{site}"
    for q in queries[:1]:  # Single focused query per company to respect rate limits
        data = _http_get_json(
            f"{base_api}/jobs",
            timeout=16,
            method="POST",
            body={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q},
        )
        if not isinstance(data, dict):
            continue
        for j in data.get("jobPostings") or []:
            title = (j.get("title") or "").strip()
            ep = (j.get("externalPath") or "").strip()
            if not title or not ep or ep in seen:
                continue
            seen.add(ep)
            posted_txt = (j.get("postedOn") or "").lower()
            now_utc = datetime.now(timezone.utc)
            if "today" in posted_txt:
                dt = now_utc
            elif "yesterday" in posted_txt:
                dt = now_utc - timedelta(days=1)
            else:
                m = re.search(r"(\d+)\s+day", posted_txt)
                dt = now_utc - timedelta(days=int(m.group(1))) if m else now_utc - timedelta(days=14)
            jobs.append({
                "company": company,
                "title": title,
                "url": f"https://{host}/en-US/{site}{ep}",
                "location": (j.get("locationsText") or "Multiple Locations").strip(),
                "department": "",
                "updated_at": dt,
                "description_raw": "",
                "_detail_url": f"{base_api}{ep}",
                "_detail_type": "workday",
                "ats": f"{company} Careers",
            })
    return jobs


def hydrate_selected_descriptions(categories: dict[str, list[dict]]) -> None:
    """Fetch full descriptions ONLY for selected jobs from detail-on-demand career sites (polite, fast)."""
    for items in categories.values():
        for j in items:
            durl = j.get("_detail_url")
            dtype = j.get("_detail_type")
            if not durl or j.get("description_raw"):
                continue
            det = _http_get_json(durl, timeout=14)
            if not isinstance(det, dict):
                continue
            raw = ""
            if dtype == "workday":
                info = det.get("jobPostingInfo") or {}
                raw = info.get("jobDescription") or ""
                if info.get("externalUrl"):
                    j["url"] = info["externalUrl"]
            elif dtype == "workable":
                raw = det.get("description") or ""
            elif dtype == "smartrecruiters":
                sections = ((det.get("jobAd") or {}).get("sections") or {})
                raw = " ".join(
                    (sections.get(k) or {}).get("text") or ""
                    for k in ("jobDescription", "companyDescription", "qualifications")
                )
            if raw:
                j["description_raw"] = raw
                j["brief_description"] = extract_brief_description(raw, j["company"], j["title"])


def fetch_board(ats: str, company: str, slug: str) -> list[dict]:
    jobs: list[dict] = []
    if ats == "greenhouse":
        data = _http_get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", timeout=22)
        if not isinstance(data, dict):
            return []
        for j in data.get("jobs") or []:
            title = (j.get("title") or "").strip()
            url = (j.get("absolute_url") or "").strip()
            if not title or not url:
                continue
            loc = ((j.get("location") or {}).get("name") or "").strip() or "Multiple Locations"
            depts = [d.get("name", "") for d in (j.get("departments") or []) if d.get("name")]
            dt = parse_iso_dt(j.get("updated_at") or j.get("first_published"))
            jobs.append({
                "company": company,
                "title": title,
                "url": url,
                "location": loc,
                "department": ", ".join(depts),
                "updated_at": dt,
                "description_raw": j.get("content") or "",
                "ats": "Greenhouse",
            })
    elif ats == "ashby":
        data = _http_get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=22)
        if not isinstance(data, dict):
            return []
        for j in data.get("jobs") or []:
            title = (j.get("title") or "").strip()
            url = (j.get("jobUrl") or j.get("applyUrl") or "").strip()
            if not title or not url:
                continue
            loc = (j.get("location") or "").strip()
            if not loc:
                sec = j.get("secondaryLocations") or []
                loc = sec[0].get("location", "") if sec and isinstance(sec[0], dict) else "Multiple Locations"
            is_rem = bool(j.get("isRemote")) or ("remote" in loc.lower())
            if is_rem and "remote" not in loc.lower():
                loc = f"{loc} (Remote)" if loc else "Remote"
            dept = (j.get("department") or j.get("team") or "").strip()
            dt = parse_iso_dt(j.get("publishedAt") or j.get("updatedAt"))
            jobs.append({
                "company": company,
                "title": title,
                "url": url,
                "location": loc or "Multiple Locations",
                "department": dept,
                "updated_at": dt,
                "description_raw": j.get("descriptionPlain") or j.get("descriptionHtml") or "",
                "ats": "Ashby",
            })
    elif ats == "lever":
        data = _http_get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json", timeout=22)
        if not isinstance(data, list):
            return []
        for j in data:
            title = (j.get("text") or "").strip()
            url = (j.get("hostedUrl") or j.get("applyUrl") or "").strip()
            if not title or not url:
                continue
            cats = j.get("categories") or {}
            loc = (cats.get("location") or "").strip() or "Multiple Locations"
            if (j.get("workplaceType") or "").lower() == "remote" and "remote" not in loc.lower():
                loc = f"{loc} (Remote)"
            dept = (cats.get("team") or cats.get("department") or "").strip()
            dt = parse_iso_dt(j.get("createdAt"))
            jobs.append({
                "company": company,
                "title": title,
                "url": url,
                "location": loc,
                "department": dept,
                "updated_at": dt,
                "description_raw": j.get("descriptionPlain") or j.get("description") or "",
                "ats": "Lever",
            })
    return jobs


def fetch_all_jobs() -> list[dict]:
    all_jobs: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(fetch_board, ats, comp, slug): (ats, comp) for ats, comp, slug in JOB_BOARDS}
        # Direct career site parsers (Big Tech + major AI/Security portals)
        futs[ex.submit(fetch_amazon_jobs)] = ("direct", "Amazon / AWS")
        futs[ex.submit(fetch_apple_jobs)] = ("direct", "Apple")
        futs[ex.submit(fetch_microsoft_jobs)] = ("direct", "Microsoft")
        futs[ex.submit(fetch_huggingface_jobs)] = ("workable", "Hugging Face")
        futs[ex.submit(fetch_smartrecruiters_jobs, "Palo Alto Networks", "PaloAltoNetworks2", ["AI", "security"])] = ("smartrecr", "Palo Alto Networks")
        for comp, host, tenant, site, qs in WORKDAY_SITES:
            futs[ex.submit(fetch_workday_site, comp, host, tenant, site, qs)] = ("workday", comp)

        for fut in concurrent.futures.as_completed(futs):
            ats, comp = futs[fut]
            try:
                batch = fut.result()
                if batch:
                    all_jobs.extend(batch)
                    print(f"  [{ats:10}] {comp:22} -> {len(batch):4d} postings")
            except Exception as exc:
                print(f"  [{ats:10}] {comp:22} -> skipped ({exc})")
    return all_jobs


# ---------------------------------------------------------------------------
# 300-Day History & Strict Deduplication
# ---------------------------------------------------------------------------
def load_history() -> list[dict]:
    entries: list[dict] = []
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            entries = data.get("entries", [])
        except Exception:
            entries = []

    cutoff = datetime.now() - timedelta(days=RETENTION_DAYS)
    fresh: list[dict] = []
    for e in entries:
        try:
            d = datetime.strptime(e.get("date", ""), "%Y-%m-%d")
        except Exception:
            continue
        if d >= cutoff:
            e["_url_key"] = canonical_job_url(e.get("url", ""))
            e["_company_low"] = (e.get("company") or "").strip().lower()
            e["_words"] = normalize_title_words(e.get("title", ""))
            fresh.append(e)
    return fresh


def save_history(entries: list[dict]) -> None:
    cutoff = datetime.now() - timedelta(days=RETENTION_DAYS)
    keep = []
    for e in entries:
        clean = {k: v for k, v in e.items() if not k.startswith("_")}
        try:
            if datetime.strptime(clean.get("date", ""), "%Y-%m-%d") >= cutoff:
                keep.append(clean)
        except Exception:
            pass
    HISTORY_FILE.write_text(
        json.dumps({"version": 1, "retention_days": RETENTION_DAYS, "entries": keep}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def is_duplicate_job(job: dict, seen_urls: set[str], seen_by_company: dict[str, list[list[str]]]) -> bool:
    ukey = canonical_job_url(job["url"])
    if ukey and ukey in seen_urls:
        return True
    comp = job["company"].strip().lower()
    words = normalize_title_words(job["title"])
    for prev_words in seen_by_company.get(comp, []):
        if words == prev_words or title_similarity(words, prev_words) >= 0.78:
            return True
    return False


# ---------------------------------------------------------------------------
# Categorization & Selection
# ---------------------------------------------------------------------------
def is_excluded_non_tech(title: str) -> bool:
    tl = title.lower()
    if any(ex in tl for ex in NON_TECH_EXCLUSIONS):
        if not any(ok in tl for ok in ("security", "fde", "forward deployed", "research scientist", "machine learning", "ai agent")):
            return True
    return False


def classify_job(job: dict) -> tuple[str, int] | None:
    """Return (category_name, relevance_score 1..3) or None if not relevant."""
    title = job["title"]
    if is_excluded_non_tech(title):
        return None

    tl = title.lower()
    dl = (job.get("department") or "").lower()
    desc_head = strip_html(job.get("description_raw") or "")[:700].lower()
    td = f"{tl} {dl}"
    full = f"{td} {desc_head}"

    # 1. Forward Deployed Engineering (FDE)
    fde_kws = (
        "forward deployed", "fde", "deployment strategist", "field engineer",
        "field ai", "solutions architect", "applied ai engineer",
        "deployment engineer", "technical deployment", "solutions engineer",
    )
    if any(k in tl for k in fde_kws):
        return ("Forward Deployed Engineering (FDE)", 3)
    if any(k in dl for k in ("forward deployed", "fde", "field engineering", "solutions engineering")):
        return ("Forward Deployed Engineering (FDE)", 2)

    # 2. Cybersecurity & AI Security
    sec_kws = (
        "security", "cyber", "red team", "appsec", "infosec", "threat", "detection",
        "vulnerability", "zero trust", "cryptograph", "penetration", "trust & safety",
        "trust and safety", "adversarial", "safeguard", "soc ", "iam ", "identity",
        "malware", "incident response", "devsecops", "secops",
    )
    if any(k in tl for k in sec_kws):
        return ("Cybersecurity & AI Security", 3)
    if any(k in dl for k in ("security", "trust & safety", "cyber")):
        return ("Cybersecurity & AI Security", 2)

    # 3. Physical AI & Robotics
    phys_kws = (
        "robot", "humanoid", "embodied", "manipulation", "kinematics", "locomotion",
        "sim-to-real", "actuator", "mechatronic", "autonomy", "autonomous", "perception",
        "control systems", "motion planning", "lidar", "firmware", "embedded",
    )
    if any(k in tl for k in phys_kws):
        return ("Physical AI & Robotics", 3)
    if any(k in dl for k in ("robot", "autonomy", "hardware", "embodied")):
        return ("Physical AI & Robotics", 2)

    # 4. Foundation & Frontier Models
    model_kws = (
        "post-training", "pre-training", "pretraining", "posttraining", "rlhf",
        "foundation model", "frontier model", "large language model", "llm",
        "diffusion", "world model", "reasoning", "alignment", "interpretability",
        "research scientist", "research engineer", "inference", "kernel", "cuda",
        "triton", "gpu", "distributed training", "model eval", "evals", "multimodal",
        "machine learning engineer", "ml engineer", "ai researcher",
    )
    if any(k in tl for k in model_kws):
        return ("Foundation & Frontier Models", 3)
    if any(k in dl for k in ("research", "post-training", "pre-training", "models", "inference")):
        return ("Foundation & Frontier Models", 2)

    # 5. Agentic AI Engineering
    agent_kws = (
        "agentic", "ai agent", "agents", "agent ", "multi-agent", "mcp",
        "orchestration", "copilot", "workflow", "tool use", "coding agent",
        "developer tools", "dev tools", "sdk", "ai platform", "ai engineer",
        "ai infrastructure", "ai systems", "context engineering",
    )
    if any(k in tl for k in agent_kws):
        return ("Agentic AI Engineering", 3)
    if any(k in dl for k in ("agent", "applied ai", "ai platform", "developer")):
        return ("Agentic AI Engineering", 2)

    # 6. AI Science & Healthcare
    sci_kws = (
        "biotech", "biology", "computational", "protein", "molecular", "drug discovery",
        "clinical", "healthcare", "medical", "genomic", "chemistry", "pharma",
        "quantum", "scientific", "bioinformatics", "life science",
    )
    if any(k in tl for k in sci_kws):
        return ("AI Science & Healthcare", 3)
    if any(k in dl for k in ("science", "bio", "health", "clinical", "quantum")):
        return ("AI Science & Healthcare", 2)

    # 7. Personal Agents & Consumer AI
    pers_kws = (
        "voice", "speech", "audio", "assistant", "consumer", "personal",
        "realtime", "real-time", "conversational", "mobile", "ios", "android",
        "creative", "avatar",
    )
    if any(k in tl for k in pers_kws):
        return ("Personal Agents & Consumer AI", 3)

    # 8. Enterprise, Finance & AI Economy
    ent_kws = (
        "enterprise", "fintech", "finance", "payment", "billing", "risk", "fraud",
        "compliance", "commerce", "banking", "ledger", "treasury", "data platform",
        "lakehouse", "spark", "sql", "analytics",
    )
    if any(k in tl for k in ent_kws):
        return ("Enterprise, Finance & AI Economy", 3)

    # Second-pass: technical engineering roles using description + company domain hint
    is_tech_role = any(k in tl for k in ("engineer", "developer", "scientist", "architect", "research", "technical"))
    if not is_tech_role:
        return None

    if any(k in full for k in ("agentic", "ai agent", "multi-agent", "tool calling", "mcp")):
        return ("Agentic AI Engineering", 1)
    if any(k in full for k in ("forward deployed", "customer deployment")):
        return ("Forward Deployed Engineering (FDE)", 1)
    if any(k in full for k in ("cybersecurity", "threat detection", "zero trust", "vulnerability")):
        return ("Cybersecurity & AI Security", 1)
    if any(k in full for k in ("llm", "foundation model", "reinforcement learning", "fine-tuning")):
        return ("Foundation & Frontier Models", 1)

    hint = COMPANY_DOMAIN_HINTS.get(job["company"])
    if hint:
        return (hint, 1)
    return ("Enterprise, Finance & AI Economy", 1)


def select_curated_jobs(all_jobs: list[dict], history: list[dict]) -> dict[str, list[dict]]:
    """Select fresh, diverse, strictly non-repeating jobs across all 8 categories."""
    seen_urls: set[str] = {e["_url_key"] for e in history if e.get("_url_key")}
    seen_by_company: dict[str, list[list[str]]] = {}
    for e in history:
        if e.get("_company_low") and e.get("_words"):
            seen_by_company.setdefault(e["_company_low"], []).append(e["_words"])

    # Bucket all valid non-duplicate jobs by category
    buckets: dict[str, list[tuple[int, dict]]] = {name: [] for name, _ in CATEGORY_ORDER}
    for job in all_jobs:
        classified = classify_job(job)
        if not classified:
            continue
        cat, rel_score = classified
        if cat not in buckets:
            continue
        if is_duplicate_job(job, seen_urls, seen_by_company):
            continue
        buckets[cat].append((rel_score, job))

    # Sort each bucket: highest title/domain relevance first, then recent (last 30d), then rich desc & newest date
    now_utc = datetime.now(timezone.utc)
    for cat, items in buckets.items():
        items.sort(
            key=lambda pair: (
                pair[0],
                1 if (now_utc - pair[1]["updated_at"]).days <= 30 else 0,
                1 if len(pair[1].get("description_raw") or "") > 300 else 0,
                pair[1]["updated_at"],
                pair[1]["company"],
                pair[1]["title"],
            ),
            reverse=True,
        )

    selected: dict[str, list[dict]] = {name: [] for name, _ in CATEGORY_ORDER}
    company_day_counts: dict[str, int] = {}
    total_selected = 0

    # Round-robin fill across categories so every category gets top fresh roles & diverse companies
    for round_idx in range(MAX_PER_CATEGORY):
        for cat_name, _ in CATEGORY_ORDER:
            if total_selected >= TARGET_MAX_TOTAL:
                break
            if len(selected[cat_name]) >= MAX_PER_CATEGORY:
                continue
            cat_companies = {j["company"].lower() for j in selected[cat_name]}
            for _rel, job in buckets[cat_name]:
                comp_low = job["company"].strip().lower()
                if comp_low in cat_companies:
                    continue  # max 1 per company inside the same category
                if company_day_counts.get(comp_low, 0) >= MAX_PER_COMPANY_PER_DAY:
                    continue
                if is_duplicate_job(job, seen_urls, seen_by_company):
                    continue
                # Pick it!
                job["brief_description"] = extract_brief_description(
                    job.get("description_raw") or "", job["company"], job["title"]
                )
                job["is_remote"] = "remote" in (job.get("location") or "").lower()
                age_days = max(0, (now_utc - job["updated_at"]).days)
                if job["updated_at"].year >= 2025:
                    job["posted_label"] = (
                        "Posted today" if age_days == 0
                        else f"Updated {job['updated_at'].strftime('%b %d, %Y')}"
                    )
                else:
                    job["posted_label"] = f"Verified active · {job['ats']}"
                selected[cat_name].append(job)
                company_day_counts[comp_low] = company_day_counts.get(comp_low, 0) + 1
                seen_urls.add(canonical_job_url(job["url"]))
                seen_by_company.setdefault(comp_low, []).append(normalize_title_words(job["title"]))
                total_selected += 1
                break

    # Remove empty categories
    return {k: v for k, v in selected.items() if v}


# ---------------------------------------------------------------------------
# Optional Env-Driven LLM Description Polish: local Qwen preferred, Spark fallback
# ---------------------------------------------------------------------------
# Endpoint URLs and model names are NEVER hardcoded — resolved at runtime from
# Windows User env vars (process env -> HKCU\Environment):
#   Primary : ANTHROPIC_BASE_URL / ANTHROPIC_MODEL (or LOCAL_LLM_BASE_URL / LOCAL_LLM_MODEL)
#   Fallback: DGX_LLM_URL / DGX_LLM_MODEL (OpenAI-compatible chat/completions)
def _read_env(name: str) -> str:
    val = (os.environ.get(name) or "").strip()
    if val:
        return val
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                v, _ = winreg.QueryValueEx(key, name)
                return str(v).strip()
        except Exception:
            pass
    return ""


def _llm_candidates() -> list[tuple[str, str, str, str]]:
    """Return ordered list of (protocol, url, model, api_key): local Qwen first, Spark fallback."""
    api_key = _read_env("LOCAL_LLM_API_KEY") or _read_env("ANTHROPIC_API_KEY") or ""
    cands: list[tuple[str, str, str, str]] = []

    base = _read_env("ANTHROPIC_BASE_URL").rstrip("/")
    model = _read_env("ANTHROPIC_MODEL")
    if not base or not model:
        lan_base = _read_env("LOCAL_LLM_BASE_URL").rstrip("/")
        if lan_base.endswith("/chat/completions"):
            lan_base = lan_base[: -len("/chat/completions")]
        base = base or lan_base
        model = model or _read_env("LOCAL_LLM_MODEL")
    if base and model:
        if base.endswith("/messages"):
            msg_url = base
        elif base.endswith("/v1"):
            msg_url = base + "/messages"
        else:
            msg_url = base + "/v1/messages"
        cands.append(("anthropic", msg_url, model, api_key))

    dgx_url = _read_env("DGX_LLM_URL").rstrip("/")
    dgx_model = _read_env("DGX_LLM_MODEL")
    if dgx_url and dgx_model:
        chat_url = dgx_url if dgx_url.endswith("/chat/completions") else (
            dgx_url + "/chat/completions" if dgx_url.endswith("/v1") else dgx_url + "/v1/chat/completions"
        )
        cands.append(("openai", chat_url, dgx_model, _read_env("DGX_API_KEY") or api_key))
    return cands


def resolve_local_llm():
    """Return primary (url, model) purely from env vars, or (None, None) if unset."""
    cands = _llm_candidates()
    return (cands[0][1], cands[0][2]) if cands else (None, None)


def polish_descriptions_with_qwen(categories: dict[str, list[dict]]) -> None:
    """Best-effort polish of brief job descriptions (local Qwen preferred, DGX Spark fallback)."""
    cands = _llm_candidates()
    if not cands:
        print("  Local LLM polish skipped (set ANTHROPIC_BASE_URL/ANTHROPIC_MODEL or DGX_LLM_URL/DGX_LLM_MODEL)")
        return
    flat = [j for items in categories.values() for j in items]
    if not flat:
        return
    need = [(idx, j) for idx, j in enumerate(flat) if j["brief_description"].endswith("...") or len(j["brief_description"]) < 90]
    if not need:
        return
    batch = need[:20]
    lines = []
    for idx, j in batch:
        snippet = strip_html(j.get("description_raw") or "")[:650].replace("\n", " ")
        lines.append(f"[{idx}] {j['company']} — {j['title']}: {snippet}")
    prompt = (
        "Rewrite each job below into ONE crisp, factual 1-2 sentence job card description (140-210 characters). "
        "Focus strictly on what the engineer/researcher will build or own, using ONLY facts from the snippet. "
        "No fluff, no 'Join us', no invented compensation or requirements.\n"
        "Return ONLY a JSON object mapping string index to description string, e.g. {\"0\": \"...\"}.\n\n"
        + "\n".join(lines)
    )
    for proto, api_url, model, api_key in cands:
        payload = json.dumps({
            "model": model,
            "max_tokens": 3000,
            "messages": [{"role": "user", "content": prompt}],
        })
        if proto == "anthropic":
            headers = ["-H", "Content-Type: application/json", "-H", "anthropic-version: 2023-06-01"]
            if api_key:
                headers += ["-H", f"x-api-key: {api_key}"]
        else:
            headers = ["-H", "Content-Type: application/json"]
            if api_key:
                headers += ["-H", f"Authorization: Bearer {api_key}"]
        try:
            r = subprocess.run(
                ["curl", "-s", "--connect-timeout", "5", "--max-time", "90", api_url] + headers + ["-d", payload],
                capture_output=True, timeout=100,
            )
            if r.returncode != 0 or not r.stdout:
                continue
            resp = json.loads(r.stdout.decode("utf-8", errors="ignore"))
            if proto == "anthropic":
                text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text").strip()
            else:
                choices = resp.get("choices") or []
                text = ((choices[0].get("message") or {}).get("content", "") if choices else "").strip()
                text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            m = re.search(r"\{.*\}", text, re.S)
            if not m:
                continue
            mapping = json.loads(m.group(0))
            polished = 0
            for idx, j in batch:
                val = mapping.get(str(idx))
                if isinstance(val, str) and 60 <= len(val.strip()) <= 280:
                    j["brief_description"] = re.sub(r"\s+", " ", val.strip())
                    polished += 1
            print(f"LLM ({model}) polished {polished}/{len(batch)} job card descriptions")
            return
        except Exception as exc:
            print(f"  LLM polish attempt failed on {model} ({exc}); trying fallback if any")
    print("  LLM polish skipped (all endpoints unavailable); using deterministic extracts")


# ---------------------------------------------------------------------------
# HTML Generation & 300-Day Archive
# ---------------------------------------------------------------------------
def generate_html(categories: dict[str, list[dict]]) -> str:
    if not TEMPLATE_FILE.exists():
        print(f"Error: Template file not found: {TEMPLATE_FILE}")
        sys.exit(1)

    template = TEMPLATE_FILE.read_text(encoding="utf-8")
    today = datetime.now().strftime("%B %d, %Y")
    short_labels = dict(CATEGORY_ORDER)

    nav_links = []
    sections_html = ""
    all_companies: set[str] = set()
    total_jobs = 0

    for idx, (cat_name, jobs) in enumerate(categories.items(), 1):
        if not jobs:
            continue
        short = short_labels.get(cat_name, cat_name)
        nav_links.append(f'<a href="#section-{idx}">{html_lib.escape(short)}</a>')

        cards_html = ""
        for j in jobs:
            total_jobs += 1
            all_companies.add(j["company"])
            e_company = html_lib.escape(j["company"])
            e_title = html_lib.escape(j["title"])
            e_url = html_lib.escape(j["url"], quote=True)
            e_loc = html_lib.escape(j["location"])
            e_desc = html_lib.escape(j["brief_description"])
            e_posted = html_lib.escape(j.get("posted_label") or f"Verified · {today}")
            initials = html_lib.escape(company_initials(j["company"]))
            color = company_color(j["company"])
            remote_pill = '<span class="remote-pill">Remote</span>' if j.get("is_remote") else ""
            search_blob = html_lib.escape(
                f"{j['company']} {j['title']} {j['location']} {cat_name} {j['brief_description']}",
                quote=True,
            )

            cards_html += f"""
      <article class="job-card" data-search="{search_blob}" data-remote="{'1' if j.get('is_remote') else '0'}">
        <div class="job-top">
          <div class="company-avatar" style="background: {color};">{initials}</div>
          <div class="company-meta">
            <div class="company-name">{e_company}</div>
            <div class="job-location-row">
              <span class="location-text">{e_loc}</span>
              {remote_pill}
            </div>
          </div>
        </div>
        <h3 class="job-title"><a href="{e_url}" target="_blank" rel="noopener noreferrer">{e_title}</a></h3>
        <p class="job-desc">{e_desc}</p>
        <div class="job-footer">
          <span class="job-date">{e_posted}</span>
          <a href="{e_url}" target="_blank" rel="noopener noreferrer" class="apply-btn">View &amp; Apply &rarr;</a>
        </div>
      </article>"""

        role_word = "role" if len(jobs) == 1 else "roles"
        sections_html += f"""
  <section class="section-block" id="section-{idx}">
    <div class="section-header">
      <h2><span class="category-num">{idx}</span>{html_lib.escape(cat_name)}</h2>
      <span class="section-count">{len(jobs)} {role_word}</span>
    </div>
    <div class="jobs-grid">{cards_html}
    </div>
  </section>"""

    html = template.replace("{{DATE}}", today)
    html = html.replace("{{TOTAL_JOBS}}", str(total_jobs))
    html = html.replace("{{TOTAL_COMPANIES}}", str(len(all_companies)))
    html = html.replace("{{NAV_LINKS}}", "\n      ".join(nav_links))
    html = html.replace("{{SECTIONS}}", sections_html)
    return html


def save_to_archive(html: str, date_short: str) -> Path:
    ARCHIVE_DIR.mkdir(exist_ok=True)
    # Fix archive self-link from archive/jobs-YYYY-MM-DD.html
    archive_html = html.replace('href="archive/index.html"', 'href="index.html"')
    archive_file = ARCHIVE_DIR / f"jobs-{date_short}.html"
    archive_file.write_text(archive_html, encoding="utf-8")
    print(f"Archived: {archive_file}")
    return archive_file


def generate_archive_index() -> None:
    if not ARCHIVE_DIR.exists():
        return
    archive_files = sorted(ARCHIVE_DIR.glob("jobs-*.html"), reverse=True)
    if not archive_files:
        return

    nav_html = ""
    if len(archive_files) > 1:
        newest, oldest = archive_files[0], archive_files[-1]
        nav_html = f"""
  <div class="nav-row">
    <a href="{newest.name}" class="nav-btn primary">Latest Jobs</a>
    <a href="{oldest.name}" class="nav-btn secondary">Oldest Archived</a>
  </div>"""

    items_html = ""
    for af in archive_files:
        date_str = af.stem.replace("jobs-", "")
        try:
            display_date = datetime.strptime(date_str, "%Y-%m-%d").strftime("%B %d, %Y")
        except Exception:
            display_date = date_str
        # Count job cards in archive file
        try:
            cnt = af.read_text(encoding="utf-8", errors="ignore").count('class="job-card"')
            cnt_label = f" &middot; {cnt} curated roles" if cnt else ""
        except Exception:
            cnt_label = ""
        items_html += f"""
    <div class="archive-item">
      <a href="{af.name}">Daily Agentic AI Jobs &mdash; {display_date}</a>
      <div class="archive-date">Published: {display_date}{cnt_label}</div>
    </div>"""

    index_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Agentic AI Jobs Archive</title>
<style>
  :root {{
    --ink: #0f172a;
    --body: #334155;
    --muted: #64748b;
    --primary: #4f46e5;
    --line: #e2e8f0;
    --bg: #f8fafc;
    --card: #ffffff;
  }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, Arial, sans-serif;
    background: var(--bg);
    color: var(--body);
    line-height: 1.6;
    font-size: 16px;
  }}
  .container {{ max-width: 960px; margin: 0 auto; padding: 0 20px; }}
  .hero {{
    background: linear-gradient(135deg, #0f172a 0%, #312e81 100%);
    color: #fff;
    padding: 40px 0 32px;
  }}
  .hero h1 {{ font-size: 36px; font-weight: 800; letter-spacing: -0.5px; }}
  .hero p {{ font-size: 17px; color: #c7d2fe; margin-top: 8px; }}
  .back-link {{
    display: inline-block;
    margin: 22px 0 12px;
    color: var(--primary);
    text-decoration: none;
    font-weight: 700;
  }}
  .back-link:hover {{ text-decoration: underline; }}
  .nav-row {{ display: flex; gap: 14px; margin: 16px 0 24px; }}
  .nav-btn {{
    flex: 1; padding: 13px; border-radius: 8px; text-align: center;
    text-decoration: none; font-weight: 700; color: white;
  }}
  .nav-btn.primary {{ background: var(--primary); }}
  .nav-btn.secondary {{ background: #475569; }}
  .archive-list {{ margin: 16px 0 40px; display: flex; flex-direction: column; gap: 12px; }}
  .archive-item {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 18px 22px;
    transition: border-color .15s, transform .15s;
  }}
  .archive-item:hover {{ border-color: #c7d2fe; transform: translateY(-2px); }}
  .archive-item a {{
    color: var(--ink);
    text-decoration: none;
    font-size: 18px;
    font-weight: 700;
  }}
  .archive-item a:hover {{ color: var(--primary); }}
  .archive-date {{ color: var(--muted); font-size: 14px; margin-top: 4px; }}
</style>
</head>
<body>
<header class="hero">
  <div class="container">
    <h1>Daily Agentic AI Jobs Archive</h1>
    <p>Browse past daily AI, Cybersecurity, FDE &amp; Frontier Model job briefings</p>
  </div>
</header>
<main class="container">
  <a href="../index.html" class="back-link">&larr; Back to Today's Jobs</a>
  {nav_html}
  <div class="archive-list">{items_html}
  </div>
  {nav_html}
</main>
</body>
</html>
"""
    (ARCHIVE_DIR / "index.html").write_text(index_html, encoding="utf-8")
    print(f"Archive index generated: {ARCHIVE_DIR / 'index.html'}")


def cleanup_old_archives() -> None:
    cutoff = datetime.now() - timedelta(days=RETENTION_DAYS)
    removed = 0
    if ARCHIVE_DIR.exists():
        for af in ARCHIVE_DIR.glob("jobs-*.html"):
            date_str = af.stem.replace("jobs-", "")
            try:
                if datetime.strptime(date_str, "%Y-%m-%d") < cutoff:
                    af.unlink()
                    removed += 1
            except Exception:
                pass
    print(f"Cleanup done ({removed} archive files older than {RETENTION_DAYS} days removed)")


def main() -> None:
    print("Generating daily Agentic AI jobs board...")
    all_jobs = fetch_all_jobs()
    print(f"Total live postings fetched across ATS boards: {len(all_jobs)}")
    if not all_jobs:
        print("ERROR: No live job postings fetched. Aborting.")
        sys.exit(1)

    print(f"Loading {RETENTION_DAYS}-day dedup history ({HISTORY_FILE.name})...")
    history = load_history()
    print(f"History loaded: {len(history)} jobs tracked in last {RETENTION_DAYS} days")

    categories = select_curated_jobs(all_jobs, history)
    total_selected = sum(len(v) for v in categories.values())
    print(f"Selected {total_selected} fresh non-duplicate roles across {len(categories)} categories:")
    for cat, items in categories.items():
        print(f"  - {cat}: {len(items)} roles")

    if total_selected == 0:
        print("ERROR: Zero fresh non-duplicate roles found. Aborting.")
        sys.exit(1)

    hydrate_selected_descriptions(categories)
    polish_descriptions_with_qwen(categories)

    print("Generating HTML...")
    html = generate_html(categories)
    OUTPUT_FILE.write_text(html, encoding="utf-8")
    INDEX_FILE.write_text(html, encoding="utf-8")
    print(f"Jobs page generated: {OUTPUT_FILE} (+ {INDEX_FILE.name})")

    today_str = datetime.now().strftime("%Y-%m-%d")
    save_to_archive(html, today_str)
    generate_archive_index()
    cleanup_old_archives()

    # Record today's published jobs in 300-day dedup history
    today_export = []
    for cat, items in categories.items():
        for j in items:
            rec = {
                "date": today_str,
                "category": cat,
                "company": j["company"],
                "title": j["title"],
                "location": j["location"],
                "url": j["url"],
            }
            history.append(rec)
            today_export.append({**rec, "description": j["brief_description"]})
    save_history(history)
    TODAY_JSON_FILE.write_text(json.dumps(today_export, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"History updated: {len(history)} jobs tracked (last {RETENTION_DAYS} days)")
    print("Done.")


if __name__ == "__main__":
    main()
