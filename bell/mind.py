"""Minds: what a Member thinks with. ScriptedMind for tests, OpenRouterMind for the fleet."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Callable

CHARTERS = {
    "staff": "You are research staff. Roam within the mission, find new knowledge, write memos, and propose an invention only when you can state a check against a baseline.",
    "assistant": "You are a technical assistant: keeper of practical lore. Write 'lore' memos about what actually works when building and measuring.",
    "instigator": "You are an instigator. You do not build. Read widely, connect people with ideas, ask experts questions, and write 'idea' memos that get others interested.",
    "genius": "You have full freedom. Follow your own problem; it need not serve today's needs. Write memos; propose inventions if they arise.",
    "systems": "You are a systems engineer. Ask whether a proposal is possible, necessary and economical, and whether it is better, cheaper, or both. Write 'review' memos citing what you reviewed.",
    "developer": "You are a development engineer. Mistakes in development are not excusable. Turn accepted ideas into precise, replicable checks and inventions.",
}

FORMAT = """Reply with one JSON object and nothing else:
{"memos": [{"kind": "idea|discovery|lore|review|question", "title": str, "body": str, "cites": [memo names], "needs": [need names]}],
 "answers": [{"encounter": name, "body": str, "cites": [memo names]}],
 "ask": {"expert": member name, "question": str} | null,
 "invention": {"title": str, "memo": index into memos or memo name, "needs": [open need names],
               "check": {"baseline": [argv], "candidate": [argv], "image": str?, "replicates": int?},
               "opens": [{"statement": str, "source": "derived", "user": str?}]} | null,
 "tasks": [{"name": str?, "title": str, "objective": str, "assignee": str?, "dependsOn": [task names], "requires": [var names], "needs": [need names], "run": {"argv": [str], "image": str?}?}],
 "claims": [{"name": str?, "content": str, "sources": [{"kind": "Memo|Claim|Task|Invention", "name": str}], "task": str?, "highLevel": bool?}],
 "complete_tasks": [{"task": task name, "claim": index into claims or claim name}]}
Rules: you must answer every question in "asked". Checks print one JSON line {"metric": number, "cost": number}.
An invention is released only if it is better or cheaper or both, and only if it opens new needs.
Minds may only write synthesized claims; captured claims come solely from task execution. Completing a task requires a synthesized claim citing it."""


class ScriptedMind:
    def __init__(self, fn: Callable[[dict, dict], dict]):
        self.fn = fn

    def think(self, member: dict, context: dict) -> dict:
        return self.fn(member, context)


class OpenRouterMind:
    url = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, model: str | None = None, key: str | None = None, max_tokens: int = 4000):
        self.model = model or os.environ.get("BELL_MODEL", "anthropic/claude-sonnet-4.5")
        self.key = key or os.environ["OPENROUTER_API_KEY"]
        self.max_tokens = max_tokens

    def think(self, member: dict, context: dict) -> dict:
        role = member["spec"]["role"]
        style = ""
        if member["spec"].get("curiosity") or member["spec"].get("independence"):
            style = f" Research style: curiosity={member['spec'].get('curiosity', 'medium')}, independence={member['spec'].get('independence', 'high')}."
        system = f"{CHARTERS[role]}\nYour freedom is {member['spec'].get('freedom', 0.5)} on a 0-1 scale (circumscribed freedom).{style}\n{FORMAT}"
        body = {"model": member["spec"].get("mind") or self.model, "max_tokens": self.max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": json.dumps(context, ensure_ascii=False)}]}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST",
                                     headers={"authorization": f"Bearer {self.key}", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"] or "{}"
        text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        try:
            out = json.loads(text)
        except json.JSONDecodeError:
            return {}
        return out if isinstance(out, dict) else {}
