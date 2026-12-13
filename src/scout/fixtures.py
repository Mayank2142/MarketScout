from datetime import UTC, datetime, timedelta

from .contracts import Posting, ProviderPage, SearchQuery
from .grounding import normalized
from .models import ModelResult


class FixtureJobs:
    """Small synthetic jobs source for smoke runs without provider credentials."""

    name = "FixtureJobs"
    countries = frozenset({"us", "in"})

    def fetch_page(self, query: SearchQuery, page: int) -> ProviderPage:
        if page != 1:
            return ProviderPage(postings=[], returned_rows=0, exhausted=True)
        date = (datetime.now(UTC) - timedelta(days=3)).date().isoformat() + "T00:00:00Z"
        mechanical = "mechanical" in query.title.lower()
        title = "Mechanical Engineer" if mechanical else "Data Analyst"
        skills = "SolidWorks, AutoCAD and finite element analysis" if mechanical else (
            "SQL, Python and Tableau"
        )
        currency = "INR" if query.country == "in" else "USD"
        scale = 10 if currency == "INR" else 1
        supported_pay = query.location == "Denver, Colorado" and not mechanical
        amounts = range(60_000, 100_000, 2_000) if supported_pay else range(40_000, 100_000, 10_000)
        postings = [
            Posting(
                posting_id=f"fixture:{query.country}:{i}", source_id=f"fixture-{i}",
                title="Data Analyst II" if supported_pay and i <= 12 else title,
                locations=[query.location], employer=f"Fixture Employer {i % 3 + 1}",
                posted_at=date,
                description=(f"Salary: {currency} {amount * scale:,} per year. "
                             f"Experience with {skills} is required."),
                salary_min=amount * scale, salary_max=amount * scale, salary_currency=currency,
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
    role = normalized(payload["scope"]["role"])
    records = []
    for row in payload["postings"]:
        clause = row["description"].partition("Experience with ")[2].rstrip(".")
        skills = [
            {"label": label, "quote": clause, "requirement": "required"} for label in row["known_skills"]
        ] if clause.endswith(" is required") else []
        records.append({"posting_id": row["posting_id"], "relevant": role in normalized(row["title"]), "skills": skills})
    return ModelResult({"records": records})
