"""Turn the grader's JSON into a score and a Telegram-ready message."""
from __future__ import annotations


def normalise(g: dict) -> dict:
    scores = {k: float(v) for k, v in (g.get("scores") or {}).items() if isinstance(v, (int, float))}
    overall = g.get("overall")
    if not isinstance(overall, (int, float)):
        overall = sum(scores.values()) / len(scores) if scores else 1.0
    overall = max(1.0, min(5.0, float(overall)))
    return {
        "scores": scores,
        "overall": round(overall, 1),
        "strengths": [str(x) for x in g.get("strengths", [])][:5],
        "gaps": [str(x) for x in g.get("gaps", [])][:5],
        "outline": [str(x) for x in g.get("model_answer_outline", [])][:10],
        "next_time": str(g.get("next_time", "")),
    }


def render(g: dict, next_due: str | None = None) -> str:
    lines = [f"Score: {g['overall']}/5"]
    if g["scores"]:
        lines.append(", ".join(f"{k.replace('_', ' ')} {v:g}" for k, v in g["scores"].items()))
    if g["strengths"]:
        lines += ["", "Strengths:"] + [f"+ {s}" for s in g["strengths"]]
    if g["gaps"]:
        lines += ["", "Gaps:"] + [f"- {s}" for s in g["gaps"]]
    if g["outline"]:
        lines += ["", "Model answer outline:"] + [f"{i}. {s}" for i, s in enumerate(g["outline"], 1)]
    if g["next_time"]:
        lines += ["", f"Next time: {g['next_time']}"]
    if next_due:
        lines += ["", f"This one comes back on {next_due}."]
    return "\n".join(lines)
