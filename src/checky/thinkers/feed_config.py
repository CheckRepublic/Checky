"""feed.config: what the repo file states by hand. The module map, the architecture rules,
the personas and the saved questions become notes, so every later statement can point to them.

All of these notes hold "always": their valid_from is the fixed start date, not a commit date.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import ALWAYS, subject
from checky.config import config_dir, load_yaml
from checky.runner.manifest import RunContext, Thinker


class FeedConfig(Thinker):
    id = "feed.config"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 1
    frame = "repo"
    sources = ("repo config file",)
    produces = ("module.map", "rule", "persona", "question")

    def fingerprint(self, ctx: RunContext) -> Any:
        return [_module_map(ctx), ctx.repo.rules, _personas(ctx), _saved_questions(ctx)]

    def run(self, ctx: RunContext) -> None:
        cfg = ctx.repo
        repo = [subject("repo", cfg.name)]
        module_map = _module_map(ctx)
        ctx.emit(ctx.note(
            "module.map",
            f"Module map of {cfg.name}: {len(module_map['patterns'])} patterns over "
            f"{len(module_map['source_roots'])} source roots, languages {', '.join(cfg.languages)}",
            repo, module_map, valid_from=ALWAYS))
        for rule in cfg.rules:
            ctx.emit(ctx.note("rule", f"Rule {rule.get('rule_id')}: {rule.get('title')}",
                              [subject("rule", str(rule.get("rule_id") or "?"))], rule, valid_from=ALWAYS))
        for persona in _personas(ctx):
            ctx.emit(ctx.note(
                "persona", f"Persona {persona.get('persona_id')}: {persona.get('implicit_question')}",
                [subject("persona", str(persona.get("persona_id") or "?"))], persona, valid_from=ALWAYS))
        for question in _saved_questions(ctx):
            ctx.emit(ctx.note(
                "question", f"Saved question of persona {question['persona']}: {question['text']}",
                [subject("persona", question["persona"]), *repo], question, valid_from=ALWAYS))


def _module_map(ctx: RunContext) -> dict[str, Any]:
    """Everything that decides the module, the role and the language of a file, and how
    TypeScript imports resolve. resolve.imports works from this note, not from the file."""
    cfg = ctx.repo
    return {
        "patterns": [m.model_dump() for m in cfg.modules],
        "source_roots": [r.model_dump() for r in cfg.source_roots],
        "languages": list(cfg.languages),
        "exclude": list(cfg.exclude),
        "generated": list(cfg.generated),
        "test_patterns": list(cfg.test_patterns),
        "typescript": dict(cfg.typescript),
    }


def _personas(ctx: RunContext) -> list[dict[str, Any]]:
    """The personas of the repo file, or the shared ones of config/personas.yaml."""
    return ctx.repo.personas or load_yaml(config_dir() / "personas.yaml").get("personas", [])


def _saved_questions(ctx: RunContext) -> list[dict[str, Any]]:
    out = []
    for question in ctx.repo.questions:
        if not question.get("saved") or not question.get("text"):
            continue
        out.append({"persona": "cto", "scope": f"repo:{ctx.repo.name}", "intent": "question", **question})
    return out
