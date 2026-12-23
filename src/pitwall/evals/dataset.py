from pathlib import Path

from pydantic import BaseModel, model_validator


class EvalQuestion(BaseModel):
    id: str
    question: str
    in_scope: bool
    expected_article_ids: list[str]
    document: str | None = None
    reference_answer: str = ""
    must_say: list[str] = []  # the facts an answer has to state: see completeness.py
    ci: bool = False
    reviewed: bool = False

    @model_validator(mode="after")
    def _expected_ids_match_scope(self) -> "EvalQuestion":
        if self.in_scope and not self.expected_article_ids:
            raise ValueError(f"{self.id}: in-scope question needs expected_article_ids")
        if not self.in_scope and self.expected_article_ids:
            raise ValueError(f"{self.id}: out-of-scope question must not expect articles")
        if not self.in_scope and self.must_say:
            raise ValueError(f"{self.id}: out-of-scope question has no facts to state")
        return self


def load_questions(path: Path, subset: str = "all") -> list[EvalQuestion]:
    """subset: 'all' or 'ci' (the questions flagged for the CI run)."""
    with path.open() as fh:
        questions = [EvalQuestion.model_validate_json(line) for line in fh if line.strip()]
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate question ids")
    if subset == "ci":
        return [q for q in questions if q.ci]
    if subset != "all":
        raise ValueError(f"unknown subset {subset!r}")
    return questions
