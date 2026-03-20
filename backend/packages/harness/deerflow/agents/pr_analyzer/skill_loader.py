"""Load pr-diff-analysis Skill content via deerflow.skills (same as lead_agent)."""

from deerflow.skills import load_skills


def get_pr_diff_skill_content() -> str:
    """Load skills, find test-suggestion (pr-diff-analysis), return full SKILL.md content."""
    skills = load_skills(enabled_only=False)
    for s in skills:
        if s.name == "test-suggestion":
            try:
                return s.skill_file.read_text(encoding="utf-8")
            except OSError:
                return ""
    return ""
