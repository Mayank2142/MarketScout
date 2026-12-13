from scout.contracts import HiringRequest
from scout.fixtures import FixtureJobs
from scout.graph import _scope_questions, fixture_intake
from scout.grounding import pre_extract_skills
from scout.india import CITIES, CITY_NAMES, GROUPS, ROLES, title_key
from scout.runtime import open_runtime
from scout.search import approved_queries


def resolve(text):
    response = fixture_intake({"request": text, "exchanges": []}).payload
    scope = HiringRequest.model_validate(response["scope"])
    assert not _scope_questions(scope, text, [])
    assert scope.country == "in"
    return scope


def test_catalog_titles_aliases_skills_and_stable_expansion_ids():
    provider = FixtureJobs()
    for group in GROUPS.values():
        for role in group:
            scope = resolve(f"{role.title}, Bengaluru, India")
            assert scope.role == role.title
            assert scope.location == "Bengaluru"
            page = provider.fetch_page(approved_queries(scope, 0)[0], 1)
            assert {sk.label for sk in pre_extract_skills(page.postings[0].description)} == set(role.skills)
            assert {row.salary_currency for row in page.postings} == {"INR"}
            for query in approved_queries(scope, 1):
                assert ROLES[title_key(query.title)] == role
                assert provider.fetch_page(query, 1) == page
    for alias, role in ROLES.items():
        assert resolve(f"{alias}, India").role == role.title


def test_cities_state_qualifiers_and_all_india():
    for name, city in CITY_NAMES.items():
        assert resolve(f"QA Engineer in {name}, India").location == city
    assert resolve("SDE, Bangalore, Karnataka, India").location == "Bengaluru"
    scope = resolve("Software Developer across India")
    page = FixtureJobs().fetch_page(approved_queries(scope, 0)[0], 1)
    assert {row.locations[0] for row in page.postings} == set(CITIES)
    assert len({row.posting_id for row in page.postings}) == len(CITIES)


def test_ambiguous_or_unsupported_scopes_require_input():
    for text in (
        "Product Manager, Mumbai and Pune", "Data Analyst or Product Manager, Delhi",
        "Engineer in India", "Developer, Mumbai", "Financial Analyst, London, India",
        "Accountant, Mumbai, Karnataka", "Accountant, Mumbai, remote or hybrid",
        "Senior C++ Developer, Mumbai, past 91 days", "Unknown occupation in India",
    ):
        assert fixture_intake({"request": text, "exchanges": []}).payload["questions"], text


def test_scope_and_filter_survive_role_clarification(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as runs:
        paused = runs.start("Senior engineer, Gurgaon, remote only")
        question, = paused.pending_questions
        done = runs.resume(paused.run_id, paused.interrupt_id, {question.id: "Civil Engineer"})
        assert done.status == "complete"
        assert done.scope.location == "Gurugram"
        assert done.scope.work_mode == "remote"
        assert done.scope.seniority == "senior"
        assert done.progress_counts["accepted_ads"] == 1


def test_india_briefs_ground_role_specific_skills_and_pay(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as runs:
        for text, expected in (
            ("Financial Analyst, Mumbai", "Financial Modeling"),
            ("Product Manager, Pune", "Roadmapping"),
            ("C++ Engineer, Hyderabad", "C++"),
            ("Electrical Engineer, India", "Circuit Design"),
        ):
            done = runs.start(text)
            assert done.status == "complete"
            brief = runs.brief(done.run_id)
            assert expected in brief.recommendations.skills
            assert brief.recommendations.salary_band.currency == "INR"
            assert brief.recommendations.salary_band.observations == (len(CITIES) if text.endswith("India") else 18)
