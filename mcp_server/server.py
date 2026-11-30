import sys
from pathlib import Path
from fastmcp import FastMCP

sys.path.append(str(Path(__file__).parent))

from blob_tools import get_hotel_content as _get_hotel_content, compare_hotels_by_topic as _compare_hotels_by_topic

mcp = FastMCP("vButler Hotel MCP Server")


@mcp.tool()
def hotel_content(property_id: str, topic: str) -> dict:
    """
    Get specific topic content for ONE hotel from Azure Blob Storage.
    Use when guest asks about ONE topic at ONE hotel.
    Args:
        property_id: Hotel ID e.g. 'theedenberuwala', 'hotelsigiriya', 'ayugiriwellness'
        topic: One of 13 topics — general, rooms, restaurants, pool, spa, gym-fitness,
               inhouse-activities, outdoor-activities, facilities-services, policies,
               wellness-programmes, events, sustainability
    """
    return _get_hotel_content(property_id, topic)


@mcp.tool()
def compare_hotels_by_topic(topic: str) -> dict:
    """
    Get the same topic for ALL hotels — use for comparison questions.
    Examples: 'Which hotel has the best spa?', 'Which hotels have a pool?',
              'Which property has wellness programmes?'
    Args:
        topic: One of 13 topics — general, rooms, restaurants, pool, spa, gym-fitness,
               inhouse-activities, outdoor-activities, facilities-services, policies,
               wellness-programmes, events, sustainability
    """
    return _compare_hotels_by_topic(topic)


if __name__ == "__main__":
    mcp.run()
