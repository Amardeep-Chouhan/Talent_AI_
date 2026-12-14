from datetime import UTC, datetime
from functools import partial

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from .jobs import CURRENCIES, TARGET_PER_SEARCH, jobs_tool, unique_ads
from .model import choose_query, classify, intake, verified_skills
from .report import build_brief
from .schemas import Assessment, Evidence, HiringRequest, MarketBrief, Plan, Posting, ScoutState

MIN_MATCHES, MAX_SEARCHES = 15, 3
BATCH_SIZE, MAX_PARALLEL = 20, 3


def questions(state):
    spec = state["criteria"]
    prompts = []
    if spec.role.casefold() in (    "", "engineer", "developer", "manager",
    "analyst", "consultant", "specialist", "designer"):
        prompts.append("Which role or discipline should I research?")
    if not spec.location or spec.scope == "missing":
        prompts.append("Which city or region and country should I search?")
    elif spec.scope == "region" and not state["dialogue"]:
        prompts.append(f"Should I search all of {spec.location}, or a specific city?")
    if prompts and state["rounds"] >= 2:
        raise RuntimeError("Still unclear after two rounds. Restart with the role and location.")
    return prompts


def clarify(state):
    answers = interrupt(questions(state))
    prompts = questions(state)
    if not isinstance(answers, list) or len(answers) != len(prompts):
        raise RuntimeError("Answer each question before continuing.")
    if any(not isinstance(a, str) or not a.strip() for a in answers):
        raise RuntimeError("Clarification answers cannot be blank.")
    pairs = list(zip(prompts, answers, strict=True))
    return {"dialogue": state["dialogue"] + pairs, "rounds": state["rounds"] + 1}


def plan(state):
    spec = state["criteria"].model_copy()
    spec.country = spec.country.lower()
    if spec.country not in CURRENCIES:
        raise RuntimeError("Unsupported market. Specify a city in a supported country.")
    spec.currency = spec.currency.upper() or CURRENCIES[spec.country]
    titles = {spec.role.casefold(): spec.role}
    words = set(spec.role.casefold().split())
    for variant in spec.variants:
        if words.intersection(variant.casefold().split()):
            titles.setdefault(variant.casefold(), variant)
    search = Plan(titles=list(titles.values())[:3], days=spec.days or 60, target=TARGET_PER_SEARCH)
    return {"criteria": spec, "plan": search, "today": datetime.now(UTC).date(), "halt": False}


def fetch(state, *, model):
    plan, history = state["plan"], state["searches"]
    options = plan["titles"] if history else plan["titles"][:1]
    tool = jobs_tool(state["criteria"], plan, state["today"])
    warnings = []
    try:
        args = choose_query(model, tool, options, [s["title"] for s in history])
        if args is None:
            args = {"query": options[0], "mode": "what"}
            warnings.append(f"Malformed tool call. Used keyword search for {options[0]}.")
        ads, entry = tool.invoke(args)
    except RuntimeError as error:
        if not history:
            raise
        warnings.append(f"Search incomplete. Retained earlier results. {error}")
        return {"halt": True, "pending": [], "warnings": warnings}
    fresh = unique_ads(state["seen"], ads)
    return dict(pending=fresh, seen=fresh, searches=[entry], warnings=warnings)


def fan_out(state):
    ads = state["pending"]
    return [
        Send("classify", {"criteria": state["criteria"], "pending": ads[i : i + BATCH_SIZE]})
        for i in range(0, len(ads), BATCH_SIZE)
    ] or "analyse"


def analyse(state):
    reviews, spec = dict(state["reviews"]), state["criteria"]
    matches, excluded = [], {}
    for ad in state["seen"]:
        result = reviews[ad.id]
        if result and result.fit == "match":
            skills = verified_skills(ad, result.skills, spec.role, spec.location)
            matches.append(Evidence(**ad.model_dump(exclude={"description"}), skills=skills))
        else:
            excluded[ad.id] = result.fit if result else "unprocessed"
    return {"matches": matches, "excluded": excluded}


def route_results(state):
    enough = len(state["matches"]) >= MIN_MATCHES or len(state["searches"]) >= MAX_SEARCHES
    return "report" if enough or state["halt"] else "broaden"


def broaden(state):
    plan, spec = state["plan"], state["criteria"]
    unused = [t for t in plan["titles"] if t != state["searches"][-1]["title"]]
    if unused:
        return {"plan": {**plan, "titles": unused}}
    if spec.days is None and plan["days"] < 90:
        return {"plan": {**plan, "titles": [spec.role], "days": 90}}
    return {"halt": True}


def build_graph(model):
    graph = StateGraph(ScoutState)
    for node in (intake, fetch, classify):
        graph.add_node(node.__name__, partial(node, model=model))
    for node in (clarify, plan, analyse, broaden):
        graph.add_node(node)
    graph.add_node("report", lambda s: {"brief": build_brief(s, MIN_MATCHES)})
    graph.add_edge(START, "intake")
    graph.add_conditional_edges(
        "intake", lambda s: "clarify" if questions(s) else "plan", ["clarify", "plan"]
    )
    graph.add_edge("clarify", "intake")
    graph.add_edge("plan", "fetch")
    graph.add_conditional_edges("fetch", fan_out, ["classify", "analyse"])
    graph.add_edge("classify", "analyse")
    graph.add_conditional_edges("analyse", route_results, ["broaden", "report"])
    graph.add_conditional_edges(
        "broaden", lambda s: "report" if s["halt"] else "fetch", ["report", "fetch"]
    )
    graph.add_edge("report", END)
    allowed = [HiringRequest, Posting, Assessment, Evidence, MarketBrief]
    saver = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=allowed))
    return graph.compile(checkpointer=saver).with_config(max_concurrency=MAX_PARALLEL)
