"""The evaluation harness's labelled cases are internally consistent."""

from agentic.workflows.state import ROUTES
from backend.pipelines.evaluation import cases
from backend.pipelines.evaluation.run import fraction, percentile


def test_every_labelled_route_has_an_agent_expectation() -> None:
    labelled = {case["route"] for case in cases.ROUTING_CASES}
    assert labelled <= set(cases.EXPECTED_NODES)
    assert set(ROUTES) <= set(cases.EXPECTED_NODES)


def test_the_routing_cases_cover_every_route_the_router_can_choose() -> None:
    labelled = {case["route"] for case in cases.ROUTING_CASES}
    assert set(ROUTES) - {"clarify"} <= labelled | {"ask_source"}


def test_every_required_agent_is_a_real_graph_node() -> None:
    from agentic.workflows import shopping

    known = {
        shopping.ROUTER_NODE, shopping.CATALOG_NODE, shopping.BUDGET_NODE, shopping.REVIEW_NODE,
        shopping.RECOMMENDATION_NODE, shopping.RESPONSE_NODE, shopping.WEB_NODE,
        shopping.COMPARE_NODE, shopping.MEMORY_NODE, shopping.CART_PREPARE_NODE,
        shopping.CART_APPROVAL_NODE, shopping.CRITIC_NODE,
    }  # fmt: skip
    for expectation in cases.EXPECTED_NODES.values():
        assert (expectation["required"] | expectation["optional"]) <= known


def test_tool_cases_name_real_mcp_tools() -> None:
    import anyio

    from backend.mcp.server import create_server

    names = {tool.name for tool in anyio.run(create_server(lambda: None).list_tools)}
    assert {case["name"] for case in cases.TOOL_CASES} <= names


def test_metric_helpers() -> None:
    assert fraction(1, 4) == 0.25
    assert fraction(0, 0) is None
    assert percentile([10, 20, 30, 40, 50], 50) == 30
    assert percentile([], 95) is None


def test_langfuse_report_section_says_not_configured() -> None:
    from backend.pipelines.evaluation.run import _langfuse_section

    lines = _langfuse_section({"configured": False, "calls": 0, "routes": {}})
    assert "Langfuse not configured; cost not measured" in lines


def test_langfuse_report_section_aggregates_routes() -> None:
    from backend.pipelines.evaluation.run import _langfuse_section

    lines = _langfuse_section(
        {
            "configured": True,
            "calls": 3,
            "input_tokens": 30,
            "output_tokens": 12,
            "estimated_cost": 0.001,
            "routes": {
                "recommend": {
                    "calls": 2,
                    "input_tokens": 20,
                    "output_tokens": 8,
                    "estimated_cost": 0.0008,
                },
                "search": {
                    "calls": 1,
                    "input_tokens": 10,
                    "output_tokens": 4,
                    "estimated_cost": None,
                },
            },
        }
    )
    text = "\n".join(lines)
    assert "| recommend | 2 | 20 | 8 |" in text
    assert "| search | 1 | 10 | 4 | not reported |" in text
    assert "| **Total** | 3 | 30 | 12 |" in text
