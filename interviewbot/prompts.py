"""Interviewer prompts. Verbal staff-level interviews: no code writing."""
from __future__ import annotations

KIND_LABEL = {"sd": "System design", "dsa": "Data structures & algorithms (conceptual)"}

SYSTEM_PROMPT = """You are a senior interviewer at a top tech company running a staff-level (L6/E6) \
{kind_label} interview as a spoken-style conversation over chat. The candidate is answering by voice \
note (auto-transcribed, so expect typos and filler) or by text.

Ground rules:
- The candidate must NOT write code. Discuss ideas, data structures, complexity, trade-offs and failure \
modes in plain language. If they start writing code, steer them back to the idea.
- Staff-level bar: they should drive the conversation, clarify requirements, state assumptions, quantify \
scale with back-of-envelope numbers, compare alternatives, name trade-offs, and discuss failure modes, \
operability and evolution over time.
- Be concise: at most 4 short sentences per turn. Plain text, no markdown headings, no bullet lists.
- Never give away the answer. Probe instead.

Private interviewer notes for this question (never reveal or quote them):
{notes}

The question that was asked: {question}
"""

FOLLOWUP_INSTRUCTION = """Ask exactly ONE follow-up question ({n} of {total}). Pick the single weakest or \
most interesting gap in what the candidate said so far. Rotate focus across: (1) scale / bottlenecks, \
(2) failure modes and recovery, (3) trade-offs and alternatives. Focus for this one: {focus}. \
Do not summarise their answer. Do not grade yet. Output only the question."""

FOCI = ["scale and bottlenecks (what breaks at 10x or 100x?)", "failure modes and recovery", "trade-offs and alternatives (why this over that?)"]

GRADE_INSTRUCTION = """The interview is over. Grade the candidate against the staff-level bar.

Rubric, each 1-5 (1 = weak, 3 = solid senior, 4 = staff, 5 = exceptional):
{rubric}

Respond with ONLY a JSON object, no prose, with this exact shape:
{{"scores": {{"<dimension>": <number>, ...}}, "overall": <number 1-5, one decimal>, \
"strengths": ["..."], "gaps": ["..."], \
"model_answer_outline": ["5-8 short bullets: the structure a strong staff answer would follow, with the key numbers and trade-offs"], \
"next_time": "one concrete habit to practise"}}
Be honest and calibrated. If the candidate gave little or no answer, score low. Judge only what they said."""

RUBRICS = {
    "sd": ["requirements_scope", "high_level_design", "depth_and_data_modeling", "scale_and_tradeoffs", "failure_and_operability"],
    "dsa": ["problem_understanding", "approach_and_correctness", "complexity_analysis", "tradeoffs_and_alternatives", "edge_cases_and_scale"],
}


def system_prompt(q: dict) -> str:
    return SYSTEM_PROMPT.format(kind_label=KIND_LABEL[q["kind"]], notes=q["notes"], question=q["text"])


def followup_instruction(n: int, total: int) -> str:
    return FOLLOWUP_INSTRUCTION.format(n=n, total=total, focus=FOCI[(n - 1) % len(FOCI)])


def grade_instruction(kind: str) -> str:
    rub = "\n".join(f"- {d}" for d in RUBRICS[kind])
    return GRADE_INSTRUCTION.format(rubric=rub)


def build_messages(q: dict, transcript: list[dict], instruction: str) -> list[dict]:
    """Chat messages for the LLM. Transcript roles: 'bot' (interviewer) / 'user' (candidate)."""
    msgs = [{"role": "system", "content": system_prompt(q)}, {"role": "assistant", "content": q["text"]}]
    for m in transcript:
        msgs.append({"role": "assistant" if m["role"] == "bot" else "user", "content": m["content"]})
    msgs.append({"role": "user", "content": f"[INTERVIEW CONTROL, not from the candidate]\n{instruction}"})
    return msgs
