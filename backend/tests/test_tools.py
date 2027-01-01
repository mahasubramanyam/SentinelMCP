import pytest

from app.mcp_server.registry import discover_tools
from app.mcp_server.tools.sql_analytics import _validate


@pytest.mark.asyncio
async def test_discovery_finds_three_tools():
    tools = await discover_tools()
    assert {"search_documents", "run_analytics_query", "create_ticket"} <= set(tools)


@pytest.mark.asyncio
async def test_search_returns_hits():
    tools = await discover_tools()
    result = await tools["search_documents"](query="remote work policy", limit=3)
    assert result["results"]
    assert result["results"][0]["doc_id"]


@pytest.mark.asyncio
async def test_ticket_stub_is_labelled():
    tools = await discover_tools()
    result = await tools["create_ticket"](title="VPN broken", description="Cannot connect")
    assert result["ok"] and result["stub"] is True


def test_sql_validation_blocks_writes():
    assert _validate("SELECT * FROM analytics.orders") 
    for bad in [
        "DROP TABLE analytics.orders",
        "SELECT 1; DELETE FROM analytics.orders",
        "SELECT /*x*/ 1; DROP TABLE t",
        "UPDATE analytics.orders SET status='x'",
    ]:
        with pytest.raises(ValueError):
            _validate(bad)
