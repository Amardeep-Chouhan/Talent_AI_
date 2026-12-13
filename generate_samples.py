from pathlib import Path
from uuid import uuid4

from langgraph.types import Command

from scout.model import create_model
from scout.render import markdown
from scout.workflow import build_graph


def main():
    graph = build_graph(create_model())
    examples = {"clear": "Data Analyst, Bangalore", "ambiguous": "Engineer, Texas"}
    for name, request in examples.items():
        print(request)
        config = {"configurable": {"thread_id": uuid4().hex}}
        result = graph.invoke({"request": request}, config)
        if bool(result.get("__interrupt__")) != (name == "ambiguous"):
            raise RuntimeError(f"Unexpected routing for {name}. Check the intake result.")
        while result.get("__interrupt__"):
            questions = result["__interrupt__"][0].value
            answers = [input(q + " ").strip() for q in questions]
            result = graph.invoke(Command(resume=answers), config)
        brief = result["brief"]
        if result["warnings"]:
            raise RuntimeError(f"Incomplete {name} sample. {result['warnings']}")
        folder = Path("samples") / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "brief.md").write_text(markdown(brief), encoding="utf-8")
        (folder / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        print(f"Saved {len(brief.evidence)} matches in {folder}")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
