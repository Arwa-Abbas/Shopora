"""Evaluate Shopora against the seven criteria in the project proposal.

    python -m backend.pipelines.evaluation.run                 # deterministic, no LLM
    python -m backend.pipelines.evaluation.run --llm           # router/response use Gemini
    python -m backend.pipelines.evaluation.run --k 5 --output docs/evaluation/results.md

It needs a migrated PostgreSQL with the catalog loaded (the same database the app uses).
Every section that touches the database runs inside a transaction that is rolled back, so an
evaluation leaves no users, carts, saved items or preferences behind.

Criteria (proposal section 5) -> section here:

1. Product retrieval relevance      Precision@K / Recall@K on labelled queries
2. Recommendation quality           hard constraints (budget, rating) hold for every pick
3. Routing accuracy                 right route and only the agents that route needs
4. Tool execution accuracy          MCP tools succeed on valid calls and refuse invalid ones
5. Memory consistency               stated preferences are kept, reused, overridden, forgotten
6. Task completion rate             end-to-end shopping tasks, including approval-gated cart
7. Response time                    per-turn and per-agent latency
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

load_dotenv()

import anyio
from langgraph.checkpoint.memory import MemorySaver
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agentic.models.factory import get_provider
from agentic.tools.registry import AgentDeps, build_deps
from agentic.workflows.shopping import resume_turn, run_turn
from backend.app.db.models import Product, User
from backend.app.db.session import engine
from backend.app.services import cart as cart_service
from backend.app.services import preferences as preference_service
from backend.app.services import saved as saved_service
from backend.mcp import server as mcp_server
from backend.pipelines.evaluation import cases

SESSION = "evaluation-session"


def set_llm_trace_context(
    provider: Any,
    *,
    route: str,
    run_id: str,
    agent: str = "gemini",
) -> None:
    setter = getattr(provider, "set_trace_context", None)
    if setter is not None:
        setter(run_id=run_id, route=route, agent=agent)


# ---------------------------------------------------------------------------- plumbing


@contextmanager
def scratch_session() -> Iterator[Session]:
    """A session whose work (including commits) is rolled back when the block ends."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


def make_user(db: Session) -> str:
    user = User(id=str(uuid.uuid4()), email=f"eval-{uuid.uuid4().hex[:8]}@evaluation.local")
    db.add(user)
    db.flush()
    return user.id


def fraction(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return round(ordered[index], 1)


def nodes_activated(state: dict[str, Any]) -> set[str]:
    return {event["node"] for event in state.get("trace", []) if event["node"] != "graph"}


def stub_deps() -> AgentDeps:
    """Deps for routing only: fixed catalog rows and a web stub, so no database is needed."""
    rows = [
        {"parent_asin": f"STUB00000{i}", "title": f"Stub item {i}", "historical_price": 20.0 + i,
         "average_rating": 4.0, "rating_number": 10, "store": "Stub", "score": 1 / i,
         "price_unknown": False, "match_reasons": []}
        for i in range(1, 4)
    ]  # fmt: skip
    return AgentDeps(
        search_catalog=lambda query, constraints, limit: (rows[:limit], len(rows)),
        search_web=lambda query, limit: [],
    )


# --------------------------------------------------------------------------- 1. retrieval


def evaluate_retrieval(db: Session, k: int) -> dict[str, Any]:
    deps = build_deps(db, max_results=max(k, 10))
    rows = []
    for case in cases.RETRIEVAL_CASES:
        keywords = [word.lower() for word in case["keywords"]]
        returned, total = deps.search_catalog(case["query"], {}, k)
        hits = sum(1 for item in returned if any(w in item["title"].lower() for w in keywords))
        universe = db.scalar(
            select(func.count())
            .select_from(Product)
            .where(or_(*[Product.title.ilike(f"%{word}%") for word in keywords]))
        )
        rows.append(
            {
                "query": case["query"],
                "returned": len(returned),
                "relevant_in_top_k": hits,
                "catalog_relevant": int(universe or 0),
                "precision_at_k": round(hits / k, 4),
                # Capped recall: the best possible top-k holds min(k, universe) relevant items.
                "recall_at_k": fraction(hits, min(k, int(universe or 0))),
            }
        )
    scored = [r for r in rows if r["recall_at_k"] is not None]
    return {
        "k": k,
        "queries": rows,
        "mean_precision_at_k": round(statistics.mean(r["precision_at_k"] for r in rows), 4),
        "mean_recall_at_k": (
            round(statistics.mean(r["recall_at_k"] for r in scored), 4) if scored else None
        ),
        "path": "Catalog agent -> MCP search_products (lexical full-text search)",
    }


# ---------------------------------------------------------------- 2. recommendation quality


def violations(
    item: dict[str, Any], max_price: float | None, min_rating: float | None
) -> list[str]:
    found = []
    price, rating = item.get("historical_price"), item.get("average_rating")
    if max_price is not None and (price is None or price > max_price):
        found.append(f"price {price} over {max_price}")
    if min_rating is not None and (rating is None or rating < min_rating):
        found.append(f"rating {rating} under {min_rating}")
    return found


def evaluate_recommendations(db: Session, provider: Any) -> dict[str, Any]:
    deps = build_deps(db, provider=provider, top_k=5)
    rows = []
    for case in cases.RECOMMENDATION_CASES:
        set_llm_trace_context(
            provider,
            run_id=f"evaluation-recommendation-{len(rows)}",
            route="recommend",
            agent="recommendation",
        )
        state = run_turn(deps, message=case["message"], session_id=SESSION, history=[])
        picks = state.get("ranked_candidates", []) or []
        bad = [
            {
                "title": p["title"][:60],
                "why": violations(p, case.get("max_price"), case.get("min_rating")),
            }
            for p in picks
            if violations(p, case.get("max_price"), case.get("min_rating"))
        ]
        rows.append(
            {
                "message": case["message"],
                "route": state.get("route"),
                "picks": len(picks),
                "violations": bad,
                "constraints_seen_by_router": state.get("constraints", {}),
            }
        )

    # A stored budget must apply when the shopper states none.
    user = make_user(db)
    preference_service.set_preference(db, user, "max_price", cases.PREFERENCE_BUDGET)
    set_llm_trace_context(
        provider,
        run_id="evaluation-recommendation-stored-budget",
        route="recommend",
        agent="recommendation",
    )
    state = run_turn(
        deps,
        message=cases.PREFERENCE_MESSAGE,
        session_id=SESSION,
        user_id=user,
        history=[],
        preferences=preference_service.get_preferences(db, user),
    )
    picks = state.get("ranked_candidates", []) or []
    bad = [p for p in picks if violations(p, cases.PREFERENCE_BUDGET, None)]
    rows.append(
        {
            "message": f"{cases.PREFERENCE_MESSAGE} (stored budget ${cases.PREFERENCE_BUDGET:.0f})",
            "route": state.get("route"),
            "picks": len(picks),
            "violations": [{"title": p["title"][:60], "why": ["over stored budget"]} for p in bad],
            "constraints_seen_by_router": state.get("constraints", {}),
        }
    )

    total_picks = sum(r["picks"] for r in rows)
    total_bad = sum(len(r["violations"]) for r in rows)
    with_picks = [r for r in rows if r["picks"]]
    return {
        "cases": rows,
        "total_picks": total_picks,
        "constraint_satisfaction": fraction(total_picks - total_bad, total_picks),
        "cases_without_violations": fraction(
            sum(1 for r in with_picks if not r["violations"]), len(with_picks)
        ),
        "cases_with_no_picks": sum(1 for r in rows if not r["picks"]),
    }


# --------------------------------------------------------------------------- 3. routing


def evaluate_routing(provider: Any) -> dict[str, Any]:
    deps = AgentDeps(
        search_catalog=stub_deps().search_catalog,
        search_web=stub_deps().search_web,
        provider=provider,
    )
    rows = []
    for case in cases.ROUTING_CASES:
        set_llm_trace_context(
            provider,
            run_id=f"evaluation-routing-{len(rows)}",
            route=case["route"],
            agent="router",
        )
        state = run_turn(
            deps,
            message=case["message"],
            session_id=SESSION,
            history=case.get("history", []),
            previous_candidates=stub_deps().search_catalog("", {}, 3)[0],
        )
        route = state.get("route")
        expected = cases.EXPECTED_NODES[case["route"]]
        activated = nodes_activated(state)
        missing = expected["required"] - activated
        extra = activated - expected["required"] - expected["optional"]
        rows.append(
            {
                "message": case["message"],
                "expected": case["route"],
                "actual": route,
                "route_correct": route == case["route"],
                "agents_correct": not missing and not extra,
                "missing_agents": sorted(missing),
                "extra_agents": sorted(extra),
            }
        )
    n = len(rows)
    by_route: dict[str, list[bool]] = {}
    for row in rows:
        by_route.setdefault(row["expected"], []).append(row["route_correct"])
    return {
        "cases": rows,
        "route_accuracy": fraction(sum(r["route_correct"] for r in rows), n),
        "agent_activation_accuracy": fraction(
            sum(r["route_correct"] and r["agents_correct"] for r in rows), n
        ),
        "over_activations": sum(len(r["extra_agents"]) for r in rows),
        "per_route": {route: fraction(sum(v), len(v)) for route, v in sorted(by_route.items())},
        "router": "Gemini + rule fallback" if provider else "deterministic rules (no LLM)",
    }


# ------------------------------------------------------------------------ 4. tool calls


def evaluate_tools(db: Session) -> dict[str, Any]:
    user = make_user(db)
    asin = db.scalar(select(Product.parent_asin).where(Product.historical_price.is_not(None)))
    if asin is None:
        asin = db.scalar(select(Product.parent_asin))
    if asin is None:
        raise SystemExit("The catalog is empty: load products before evaluating.")

    @contextmanager
    def factory() -> Iterator[Session]:
        yield db  # one scratch transaction; the server's commit only releases a savepoint

    server = mcp_server.create_server(factory, identity=lambda: user)
    context: dict[str, str] = {"asin": asin}
    rows: list[dict[str, Any]] = []

    async def go() -> None:
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            for case in cases.TOOL_CASES:
                args = {
                    key: value.format(**context) if isinstance(value, str) else value
                    for key, value in case["args"].items()
                }
                started = time.perf_counter()
                try:
                    result = await client.call_tool(case["name"], args)
                    refused, crashed = bool(result.isError), False
                except Exception:  # a protocol-level failure is a crash, not a clean refusal
                    result, refused, crashed = None, True, True
                outcome = "refused" if refused else "ok"
                if (
                    result is not None
                    and not refused
                    and case.get("save") == "prepared"
                    and result.structuredContent is not None
                ):
                    data = result.structuredContent
                    data = data.get("result", data)
                    context["action_id"], context["token"] = (
                        data["action_id"],
                        data["approval_token"],
                    )
                rows.append(
                    {
                        "tool": case["name"],
                        "expect": case["expect"],
                        "outcome": outcome,
                        "correct": outcome == case["expect"] and not crashed,
                        "ms": round((time.perf_counter() - started) * 1000, 1),
                    }
                )

    anyio.run(go)
    valid = [r for r in rows if r["expect"] == "ok"]
    invalid = [r for r in rows if r["expect"] == "refused"]
    return {
        "calls": rows,
        "tool_execution_accuracy": fraction(sum(r["correct"] for r in rows), len(rows)),
        "valid_call_success": fraction(sum(r["correct"] for r in valid), len(valid)),
        "invalid_call_refused": fraction(sum(r["correct"] for r in invalid), len(invalid)),
        "tools_exercised": sorted({r["tool"] for r in rows}),
    }


# ------------------------------------------------------------------------- 5. memory


def evaluate_memory(db: Session) -> dict[str, Any]:
    user = make_user(db)
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    def turn(message: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        # A fresh deps bundle and a preference reload per turn, exactly as each chat request does.
        deps = build_deps(db, with_cart=True)
        return run_turn(
            deps,
            message=message,
            session_id=SESSION,
            user_id=user,
            history=history or [],
            preferences=preference_service.get_preferences(db, user),
        )

    stored = lambda: preference_service.get_preferences(db, user)  # noqa: E731

    state = turn("I wear size M")
    check("size said in chat is stored", stored().get("sizes") == ["M"], str(stored()))
    check("the statement was routed to the Memory agent", state.get("route") == "remember")
    turn("I wear size M")
    check("repeating a statement does not duplicate it", stored().get("sizes") == ["M"])
    turn("I'm a size L")
    check("a second size is added, not overwritten", stored().get("sizes") == ["M", "L"])

    turn("my budget is usually $60")
    check("budget said in chat is stored", stored().get("max_price") == 60.0)
    state = turn("show me jackets from the catalog")
    check(
        "stored budget is applied to a search that states none",
        state.get("constraints", {}).get("max_price") == 60.0,
        str(state.get("constraints")),
    )
    state = turn("show me jackets under $25 from the catalog")
    check(
        "an explicit budget overrides the stored one",
        state.get("constraints", {}).get("max_price") == 25.0,
        str(state.get("constraints")),
    )

    first = turn("show me sneakers from the catalog")
    history = [
        {"role": "user", "content": "show me sneakers from the catalog", "route": None},
        {"role": "assistant", "content": first.get("reply", ""), "route": first.get("route")},
    ]
    follow = turn("cheaper ones", history)
    check(
        "conversation context resolves a follow-up",
        follow.get("route") == "search" and "sneaker" in follow.get("search_query", "").lower(),
        f"route={follow.get('route')} query={follow.get('search_query')!r}",
    )

    persisted = preference_service.get_preferences(db, user)
    check("preferences persist across turns and sessions", persisted.get("sizes") == ["M", "L"])

    turn("forget my budget")
    check("a forget request removes the preference", "max_price" not in stored())
    state = turn("show me jackets from the catalog")
    check(
        "a forgotten budget is no longer applied",
        "max_price" not in state.get("constraints", {}),
        str(state.get("constraints")),
    )
    anonymous = run_turn(
        build_deps(db), message="I wear size XL", session_id=SESSION, user_id=None, history=[]
    )
    check("an anonymous user's statement is never stored", "Sign in" in anonymous.get("reply", ""))
    check("other keys survive a forget", stored().get("sizes") == ["M", "L"])

    passed = sum(c["passed"] for c in checks)
    return {"checks": checks, "memory_consistency": fraction(passed, len(checks))}


# ------------------------------------------------------------------- 6. task completion


def evaluate_tasks(db: Session, provider: Any, include_web: bool) -> dict[str, Any]:
    user = make_user(db)
    checkpointer = MemorySaver()
    tasks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str = "", skipped: bool = False) -> None:
        tasks.append({"task": name, "completed": bool(ok), "detail": detail, "skipped": skipped})

    def deps() -> AgentDeps:
        return build_deps(db, provider=provider, with_cart=True, top_k=5)

    def turn(message: str, previous: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        lowered = message.lower()
        if "add " in lowered or "remove " in lowered or "save " in lowered:
            route = "cart"
        elif "which " in lowered or "should i buy" in lowered or "recommend" in lowered:
            route = "recommend"
        elif "compare " in lowered:
            route = "compare"
        elif lowered.startswith("hi"):
            route = "smalltalk"
        else:
            route = "search"
        set_llm_trace_context(
            provider,
            run_id=f"evaluation-task-{uuid.uuid4().hex}",
            route=route,
            agent="gemini",
        )
        return run_turn(
            deps(),
            message=message,
            session_id=SESSION,
            user_id=user,
            history=[],
            previous_candidates=previous,
            checkpointer=checkpointer,
        )

    found = turn("show me dresses from the catalog")
    shown = found.get("candidates", [])
    record("Search the catalog", bool(shown) and bool(found.get("reply")), f"{len(shown)} results")

    ranked = turn("which dress should I buy from the catalog?")
    record(
        "Recommend with budget and review analysis",
        bool(ranked.get("ranked_candidates")) and bool(ranked.get("reply")),
        f"{len(ranked.get('ranked_candidates', []))} picks",
    )

    compared = turn("compare the first and second", shown)
    record(
        "Compare two shown products",
        (compared.get("comparison") or {}).get("status") == "ok",
        (compared.get("comparison") or {}).get("status", "no comparison"),
    )

    proposed = turn("add the first one to my cart", shown)
    pending = proposed.get("pending_approval")
    record("Cart: change is proposed and the run pauses", bool(pending), "pending approval")
    cart_before = cart_service.get_cart_view(db, user)
    record("Cart: nothing changes before approval", not cart_before["items"])
    if pending:
        resumed = resume_turn(
            deps(),
            session_id=SESSION,
            run_id=proposed["run_id"],
            decision="approve",
            checkpointer=checkpointer,
        )
        items = cart_service.get_cart_view(db, user)["items"]
        record(
            "Cart: approving applies the change",
            any(i["parent_asin"] == shown[0]["parent_asin"] for i in items),
            (resumed.get("cart_outcome") or {}).get("kind", ""),
        )

    declined = turn("add the second one to my cart", shown)
    if declined.get("pending_approval"):
        resume_turn(
            deps(), session_id=SESSION, run_id=declined["run_id"], decision="reject",
            checkpointer=checkpointer,
        )  # fmt: skip
        items = cart_service.get_cart_view(db, user)["items"]
        record(
            "Cart: declining leaves the cart unchanged",
            all(i["parent_asin"] != shown[1]["parent_asin"] for i in items),
        )

    turn("save the first one", shown)
    saved = saved_service.list_saved(db, user)
    record(
        "Save an item from chat",
        any(s["parent_asin"] == shown[0]["parent_asin"] for s in saved) if shown else False,
    )

    turn("I wear size L")
    record(
        "Remember a preference from chat",
        preference_service.get_preferences(db, user).get("sizes") == ["L"],
    )
    hello = turn("hi")
    record("Smalltalk gets a reply without searching", bool(hello.get("reply")))

    if include_web:
        set_llm_trace_context(
            provider,
            run_id="evaluation-task-web",
            route="web",
            agent="gemini",
        )
        web = run_turn(
            build_deps(db, provider=provider, search_web=_live_web()),
            message="search the web for red dresses",
            session_id=SESSION,
            history=[],
        )
        record(
            "Live web discovery returns store links",
            bool(web.get("web_results")),
            web.get("web_status", ""),
        )
    else:
        record("Live web discovery returns store links", False, "skipped (use --web)", True)

    attempted = [t for t in tasks if not t["skipped"]]
    return {
        "tasks": tasks,
        "task_completion_rate": fraction(sum(t["completed"] for t in attempted), len(attempted)),
        "attempted": len(attempted),
    }


def _live_web() -> Any:
    from agentic.tools.web_tools import make_ddgs_search

    return make_ddgs_search()


# ------------------------------------------------------------------------ 7. latency


def evaluate_latency(db: Session, provider: Any, repeats: int) -> dict[str, Any]:
    deps = build_deps(db, provider=provider)
    per_route: dict[str, Any] = {}
    node_ms: dict[str, list[float]] = {}
    for route, messages in cases.LATENCY_MESSAGES.items():
        timings: list[float] = []
        for message in messages:
            for _ in range(repeats):
                set_llm_trace_context(
                    provider,
                    run_id=f"evaluation-latency-{uuid.uuid4().hex}",
                    route=route,
                    agent="gemini",
                )
                started = time.perf_counter()
                state = run_turn(deps, message=message, session_id=SESSION, history=[])
                timings.append((time.perf_counter() - started) * 1000)
                for event in state.get("trace", []):
                    if event["event_type"] == "node_completed" and event.get("duration_ms"):
                        node_ms.setdefault(event["node"], []).append(event["duration_ms"])
        per_route[route] = {
            "turns": len(timings),
            "mean_ms": round(statistics.mean(timings), 1),
            "p50_ms": percentile(timings, 50),
            "p95_ms": percentile(timings, 95),
            "max_ms": round(max(timings), 1),
        }
    return {
        "per_route": per_route,
        "per_agent_mean_ms": {n: round(statistics.mean(v), 1) for n, v in sorted(node_ms.items())},
        "llm": "enabled" if provider else "disabled (deterministic)",
    }


# --------------------------------------------------------------------------- report


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _why(task: dict[str, Any]) -> str:
    if task["completed"] or task["skipped"] or not task["detail"]:
        return ""
    return f" · {task['detail']}"


def _langfuse_section(summary: dict[str, Any]) -> list[str]:
    lines = ["", "## Langfuse LLM usage and cost", ""]
    if not summary.get("configured"):
        lines.append("Langfuse not configured; cost not measured")
        return lines

    lines += [
        "| Route | Calls | Input tokens | Output tokens | Estimated cost (Langfuse) |",
        "|---|---|---|---|---|",
    ]
    routes = summary.get("routes", {}) or {}
    for route in sorted(routes):
        item = routes[route]
        cost = item.get("estimated_cost")
        cost_text = "not reported" if cost is None else f"${float(cost):.8f}"
        lines.append(
            f"| {route} | {item['calls']} | {item['input_tokens']} | "
            f"{item['output_tokens']} | {cost_text} |"
        )
    total_cost = summary.get("estimated_cost")
    total_cost_text = "not reported" if total_cost is None else f"${float(total_cost):.8f}"
    lines.append(
        f"| **Total** | {summary['calls']} | {summary['input_tokens']} | "
        f"{summary['output_tokens']} | {total_cost_text} |"
    )
    return lines


def render(report: dict[str, Any]) -> str:
    r, rec, rt = report["retrieval"], report["recommendation"], report["routing"]
    tl, mem, tk, lat = report["tools"], report["memory"], report["tasks"], report["latency"]
    lines = [
        "# Evaluation results",
        "",
        f"Generated {report['generated_at']} · catalog of {report['catalog_products']:,} products "
        f"· {report['mode']}",
        "",
        "## Summary against the proposal's criteria",
        "",
        "| Criterion | Result |",
        "|---|---|",
        f"| Product retrieval relevance | Precision@{r['k']} {pct(r['mean_precision_at_k'])}, "
        f"Recall@{r['k']} (capped) {pct(r['mean_recall_at_k'])} |",
        f"| Recommendation quality | {pct(rec['constraint_satisfaction'])} of "
        f"{rec['total_picks']} picks satisfy every stated constraint |",
        f"| Routing accuracy | route {pct(rt['route_accuracy'])}, route and agents "
        f"{pct(rt['agent_activation_accuracy'])} ({rt['over_activations']} over-activations) |",
        f"| Tool execution accuracy | {pct(tl['tool_execution_accuracy'])} "
        f"({len(tl['calls'])} MCP calls) |",
        f"| Memory consistency | {pct(mem['memory_consistency'])} of {len(mem['checks'])} checks |",
        f"| Task completion rate | {pct(tk['task_completion_rate'])} of {tk['attempted']} tasks |",
        f"| Response time | search p50 {lat['per_route']['search']['p50_ms']} ms, "
        f"recommend p50 {lat['per_route']['recommend']['p50_ms']} ms ({lat['llm']}) |",
    ]
    lines += _langfuse_section(
        report.get("langfuse", {"configured": False, "calls": 0, "routes": {}})
    )
    lines += [
        "",
        "## 1. Retrieval relevance",
        "",
        f"Path: {r['path']}. Relevance = the title contains a labelled keyword. "
        "Recall is capped at K (a perfect top-K holds min(K, relevant in catalog) hits).",
        "",
        f"| Query | Relevant in top {r['k']} | Relevant in catalog | P@{r['k']} | R@{r['k']} |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {q['query']} | {q['relevant_in_top_k']}/{q['returned']} | {q['catalog_relevant']} | "
        f"{pct(q['precision_at_k'])} | {pct(q['recall_at_k'])} |"
        for q in r["queries"]
    ]
    lines += [
        "",
        "## 2. Recommendation quality",
        "",
        "| Request | Picks | Violations |",
        "|---|---|---|",
    ]
    lines += [
        f"| {c['message']} | {c['picks']} | "
        f"{len(c['violations']) if c['picks'] else 'no picks (nothing fit)'} |"
        for c in rec["cases"]
    ]
    lines += [
        "",
        "## 3. Routing accuracy",
        "",
        f"Router: {rt['router']}. A case is fully correct only when the route is right and the "
        "set of agents that ran is exactly what the route needs.",
        "",
        "| Route | Accuracy |",
        "|---|---|",
    ]
    lines += [f"| {route} | {pct(acc)} |" for route, acc in rt["per_route"].items()]
    wrong = [c for c in rt["cases"] if not (c["route_correct"] and c["agents_correct"])]
    if wrong:
        lines += ["", "Misses:", ""]
        lines += [
            f'- "{c["message"]}": expected `{c["expected"]}`, got `{c["actual"]}`'
            + (f", extra agents {c['extra_agents']}" if c["extra_agents"] else "")
            + (f", missing agents {c['missing_agents']}" if c["missing_agents"] else "")
            for c in wrong
        ]
    lines += [
        "",
        "## 4. Tool execution accuracy",
        "",
        f"Valid calls succeeded: {pct(tl['valid_call_success'])}. "
        f"Invalid calls refused cleanly: {pct(tl['invalid_call_refused'])}. "
        f"Tools exercised: {', '.join(tl['tools_exercised'])}.",
        "",
        "| Tool | Expected | Outcome | Correct |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {c['tool']} | {c['expect']} | {c['outcome']} | {'yes' if c['correct'] else 'NO'} |"
        for c in tl["calls"]
    ]
    lines += ["", "## 5. Memory consistency", "", "| Check | Result |", "|---|---|"]
    lines += [
        f"| {c['check']} | {'pass' if c['passed'] else 'FAIL ' + c['detail']} |"
        for c in mem["checks"]
    ]
    lines += ["", "## 6. Task completion", "", "| Task | Result |", "|---|---|"]
    lines += [
        f"| {t['task']} | "
        f"{'skipped' if t['skipped'] else 'completed' if t['completed'] else 'FAILED'}"
        f"{_why(t)} |"
        for t in tk["tasks"]
    ]
    lines += [
        "",
        "## 7. Response time",
        "",
        f"LLM: {lat['llm']}. Wall time per chat turn including database access.",
        "",
        "| Route | Turns | Mean | p50 | p95 | Max |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {route} | {v['turns']} | {v['mean_ms']} ms | {v['p50_ms']} ms | {v['p95_ms']} ms | "
        f"{v['max_ms']} ms |"
        for route, v in lat["per_route"].items()
    ]
    lines += ["", "Mean time per agent:", ""]
    lines += [f"- {node}: {ms} ms" for node, ms in lat["per_agent_mean_ms"].items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Shopora against the proposal.")
    parser.add_argument("--k", type=int, default=5, help="K for Precision@K / Recall@K")
    parser.add_argument("--repeats", type=int, default=3, help="latency repetitions per message")
    parser.add_argument("--llm", action="store_true", help="use the configured LLM provider")
    parser.add_argument("--web", action="store_true", help="include the live web discovery task")
    parser.add_argument("--output", type=Path, default=Path("docs/evaluation/results.md"))
    parser.add_argument("--json", type=Path, default=None, help="also write raw results as JSON")
    args = parser.parse_args()

    provider = get_provider() if args.llm else None
    if args.llm and provider is None:
        raise SystemExit("--llm needs LLM_PROVIDER, LLM_MODEL and LLM_API_KEY in .env")

    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "mode": "LLM enabled" if provider else "deterministic (no LLM)",
    }
    with scratch_session() as db:
        report["catalog_products"] = int(db.scalar(select(func.count()).select_from(Product)) or 0)
    sections = (
        ("retrieval", lambda db: evaluate_retrieval(db, args.k)),
        ("recommendation", lambda db: evaluate_recommendations(db, provider)),
        ("tools", evaluate_tools),
        ("memory", evaluate_memory),
        ("tasks", lambda db: evaluate_tasks(db, provider, args.web)),
        ("latency", lambda db: evaluate_latency(db, provider, args.repeats)),
    )
    for name, section in sections:
        print(f"running {name} ...", flush=True)
        with scratch_session() as db:
            report[name] = section(db)
    print("running routing ...", flush=True)
    report["routing"] = evaluate_routing(provider)
    if provider is not None:
        summary = getattr(provider, "langfuse_summary", None)
        report["langfuse"] = summary() if summary is not None else {
            "configured": False,
            "calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "routes": {},
        }
    else:
        report["langfuse"] = {
            "configured": False,
            "calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "routes": {},
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(report), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(render(report).split("## 1.")[0])
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
