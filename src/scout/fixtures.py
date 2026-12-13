from datetime import UTC, datetime, timedelta
from hashlib import sha256

from . import policy
from .contracts import Posting, ProviderPage, SearchQuery
from .grounding import normalized
from .india import CITIES, CITY_NAMES, METROS, ROLES, title_key
from .models import ModelResult


def _india_page(query: SearchQuery) -> ProviderPage:
    """Illustrative data only. Title expansion must return the same evidence IDs."""
    role = ROLES.get(title_key(query.title))
    location = normalized(query.location.split(",")[0])
    city = CITY_NAMES.get(location)
    if role is None or (not city and location != "india"):
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)
    levels = ("Junior", "Mid", "Senior", "Lead", "Staff", "Principal")
    modes = ("Fully remote role.", "Hybrid schedule.", "On-site role.")
    cities = [city] * (len(levels) * len(modes)) if city else list(CITIES)
    if city in METROS:
        cities = list(METROS[city]) * 3
    today = datetime.now(UTC).date()
    postings = []
    for i, place in enumerate(cities):
        slot = i % (len(levels) * len(modes))
        if city in METROS:
            slot = i // len(METROS[city])
        level, mode = divmod(slot, len(modes))
        identity = sha256(f"{role.title}:{place}:{slot}".encode()).hexdigest()[:20]
        amount = 500_000 + slot * 75_000
        # A deliberately asymmetric synthetic pair for testing signed comparisons.
        variant = place == "Indore" and role.title == "Data Analyst"
        if variant:
            amount += 100_000
        missing = variant and slot == 17
        salary = "" if missing else f"Salary: INR {amount:,} per year. "
        skills = role.skills if slot % 3 != 1 else role.skills[:2]
        required = ", ".join(skills[:-1]) + " and " + skills[-1]
        eligibility = " Work from anywhere in India." if mode == 0 and not city else ""
        postings.append(Posting(
            posting_id=f"fixture:in:{identity}", source_id=f"fixture-{identity}",
            title=f"{levels[level]} {role.title}", locations=[place, CITIES[place], "India"],
            employer=f"Fixture Employer {slot % 5 + 1}",
            posted_at=(today - timedelta(days=slot % 14)).isoformat() + "T00:00:00Z",
            description=(f"{modes[mode]}{eligibility} {salary}"
                         f"Experience with {required} is required."),
            salary_min=None if missing else amount, salary_max=None if missing else amount, salary_currency="INR",
            salary_period="annual", salary_predicted=False,
        ))
    return ProviderPage(postings=postings, total=len(postings), returned_rows=len(postings), exhausted=True)


class FixtureJobs:
    """Small synthetic jobs source for offline pytest only."""

    name = "FixtureJobs"
    countries = frozenset({"us", "in"})

    def fetch_page(self, query: SearchQuery, page: int) -> ProviderPage:
        policy.source_policy("fixture", self.name)
        if page != 1:
            return ProviderPage(postings=[], returned_rows=0, exhausted=True)
        if query.country == "in":
            return _india_page(query)
        date = (datetime.now(UTC) - timedelta(days=3)).date().isoformat() + "T00:00:00Z"
        mechanical = "mechanical" in query.title.lower()
        title = "Mechanical Engineer" if mechanical else "Data Analyst"
        skills = "SolidWorks, AutoCAD and finite element analysis" if mechanical else (
            "SQL, Python and Tableau"
        )
        supported_pay = query.location == "Denver, Colorado" and not mechanical
        amounts = range(60_000, 100_000, 2_000) if supported_pay else range(40_000, 100_000, 10_000)
        postings = [
            Posting(
                posting_id=f"fixture:{query.country}:{i}", source_id=f"fixture-{i}",
                title="Data Analyst II" if supported_pay and i <= 12 else title,
                locations=[query.location], employer=f"Fixture Employer {i % 3 + 1}",
                posted_at=date,
                description=(f"Salary: USD {amount:,} per year. "
                             f"Experience with {skills} is required."),
                salary_min=amount, salary_max=amount, salary_currency="USD",
                salary_period="annual", salary_predicted=False,
            )
            for i, amount in enumerate(amounts, 1)
        ]
        postings.append(Posting(
            posting_id=f"fixture:{query.country}:out", source_id="outside-scope", title=title,
            locations=["Out of scope fixture region"], employer="Fixture Employer",
            posted_at=date,
        ))
        if query.location == "Austin, Texas" and not mechanical:
            postings[0].title = "Senior Data Analyst"
            postings[0].description = "Fully remote role. " + postings[0].description
        return ProviderPage(
            postings=postings, total=len(postings), returned_rows=len(postings), exhausted=True,
        )

    def close(self) -> None:
        pass


def fixture_review(payload: dict) -> ModelResult:
    policy.source_policy("fixture", FixtureJobs.name)
    role = normalized(payload["scope"]["role"])
    records = []
    for row in payload["postings"]:
        clause = row["description"].partition("Experience with ")[2].rstrip(".")
        skills = [
            {"label": label, "quote": clause, "requirement": "required"} for label in row["known_skills"]
        ] if clause.endswith(" is required") else []
        records.append({"posting_id": row["posting_id"], "relevant": role in normalized(row["title"]), "skills": skills})
    return ModelResult({"records": records})
