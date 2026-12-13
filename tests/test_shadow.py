from datetime import date, timedelta

import pytest

from scout.shadow import Example, Study, evaluate


def study():
    rows = []
    for i in range(90):
        test = i >= 60
        label = bool(i % 2)
        rows.append(Example(
            key=str(i), employer=f"employer{i}", cluster=f"group{i}", city="a" if test else "b",
            sector="software", language="hi" if i < 63 else "en",
            day=date(2025, 1, 1) + timedelta(days=i), split="holdout" if test else "train",
            label=label, baseline=False, title_overlap=float(label), text_overlap=.9 if label else .1,
            skill_overlap=.4,
        ))
    return Study(task="duplicate", source="Adzuna", authorization="test", reviewer="review",
                 expires=date(2099, 1, 1), adjudicated=True, examples=rows)


@pytest.mark.parametrize("task", ["duplicate", "relevance"])
def test_shadow_metrics_only_and_no_small_slices(task):
    data = study()
    data.task = task
    result = evaluate(Study.model_validate_json(data.model_dump_json(), strict=True))
    assert result["overall"]["current"]["precision"] is None
    assert result["overall"]["shadow"]["recall"] == 1
    assert result["overall"]["shadow"]["precision"] == 1
    assert result["overall"]["shadow"]["brier"] < .1
    assert result["provider_calls"] == 0 and result["mode"] == "offline-only"
    assert "weights" not in result
    assert list(result["slices"]["language"]) == ["en"]


@pytest.mark.parametrize("field", ["city", "day", "cluster", "employer", "key"])
def test_refuse_leaky_groups(field):
    data = study()
    setattr(data.examples[-1], field, getattr(data.examples[0], field))
    with pytest.raises(ValueError):
        evaluate(data)


def test_refuse_expired_unreviewed_or_thin_training_and_unexpected_data():
    data = study()
    with pytest.raises(ValueError):
        Study.model_validate({**data.model_dump(), "description": "unapproved"})
    with pytest.raises(ValueError):
        Example.model_validate({**data.examples[0].model_dump(), "title_overlap": 1.2})
    for change in ({"expires": date(2020, 1, 1)}, {"adjudicated": False}, {"examples": data.examples[1:]}):
        with pytest.raises(ValueError):
            evaluate(data.model_copy(update=change))
