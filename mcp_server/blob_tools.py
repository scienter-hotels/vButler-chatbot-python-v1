import os
import time
from azure.storage.blob import BlobServiceClient

CONTAINER = "published"
CACHE_TTL = 300  # 5 minutes

PROPERTY_FOLDER_MAP = {
    "brownshotels":         "browns-hotels",
    "theedenberuwala":      "eden-beruwala",
    "theparadisedambulla":  "paradise-dambulla",
    "hotelsigiriya":        "hotel-sigiriya",
    "thaalabentota":        "thaala-bentota",
    "clubhoteldolphin":     "club-hotel-dolphin",
    "dickwella":            "dickwella",
    "calmpasikuda":         "calm-pasikuda",
    "ayugiriwellness":      "ayugiri",
    "newburghella":         "newburgh-ella",
    "ayrcastle":            "ayr-castle",
    "lanternboutiquehotel": "lantern-boutique-hotel",
    "thelavenderhouse":     "lavender-house",
}

VALID_TOPICS = [
    "general",
    "rooms",
    "restaurants",
    "pool",
    "spa",
    "gym-fitness",
    "inhouse-activities",
    "outdoor-activities",
    "facilities-services",
    "policies",
    "wellness-programmes",
    "events",
    "sustainability",
]

_cache: dict[str, tuple[str, float]] = {}


def _blob_client() -> BlobServiceClient:
    conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    if not conn_str:
        raise EnvironmentError("AZURE_STORAGE_CONNECTION_STRING environment variable is not set")
    return BlobServiceClient.from_connection_string(conn_str)


def _resolve_property(property_id: str) -> str | None:
    pid = property_id.lower().replace(" ", "").replace("-", "").replace("_", "")
    for key in PROPERTY_FOLDER_MAP:
        clean = key.replace("-", "").replace("_", "")
        if pid == clean or pid in clean or clean in pid:
            return key
    return None


def _fetch_blob(folder: str, topic: str) -> str | None:
    cache_key = f"{folder}/{topic}"
    if cache_key in _cache:
        content, ts = _cache[cache_key]
        if time.time() - ts < CACHE_TTL:
            return content
    try:
        blob = _blob_client().get_blob_client(
            container=CONTAINER, blob=f"{folder}/{topic}.md"
        )
        content = blob.download_blob().readall().decode("utf-8")
        _cache[cache_key] = (content, time.time())
        return content
    except Exception:
        return None


def get_hotel_content(property_id: str, topic: str) -> dict:
    """
    Fetch one specific topic file for one hotel from Azure Blob Storage.
    Use when a guest asks about ONE topic at ONE hotel.
    Examples: pool hours at Eden Beruwala → property_id='theedenberuwala', topic='pool'
              spa treatments at Dickwella → property_id='dickwella', topic='spa'
              restaurant menu at Sigiriya → property_id='hotelsigiriya', topic='restaurants'
    Args:
        property_id: hotel slug e.g. 'theedenberuwala', 'hotelsigiriya', 'dickwella'
        topic: one of 13 topics — general, rooms, restaurants, pool, spa, gym-fitness,
               inhouse-activities, outdoor-activities, facilities-services, policies,
               wellness-programmes, events, sustainability
    """
    resolved = _resolve_property(property_id)
    if not resolved:
        return {
            "status": "not_found",
            "message": (
                f"No property found matching '{property_id}'. "
                f"Available: {list(PROPERTY_FOLDER_MAP.keys())}"
            ),
            "content": None,
        }

    topic_clean = topic.lower().strip()
    if topic_clean not in VALID_TOPICS:
        return {
            "status": "invalid_topic",
            "message": (
                f"'{topic}' is not a valid topic. "
                f"Valid topics: {VALID_TOPICS}"
            ),
            "content": None,
        }

    folder = PROPERTY_FOLDER_MAP[resolved]
    content = _fetch_blob(folder, topic_clean)

    if not content:
        return {
            "status": "not_found",
            "message": (
                f"No {topic_clean} information is currently available for '{resolved}'. "
                "Please contact hotel staff directly for this information."
            ),
            "content": None,
        }

    return {
        "status": "success",
        "property_id": resolved,
        "topic": topic_clean,
        "content": content,
    }


def compare_hotels_by_topic(topic: str) -> dict:
    """
    Fetch the same topic file across ALL hotels — use for comparison questions.
    Use when a guest asks a question that spans multiple hotels.
    Examples: 'Which hotel has the best spa?' → topic='spa'
              'Which hotels have a pool?' → topic='pool'
              'Which property has wellness programmes?' → topic='wellness-programmes'
              'Compare dining across your hotels.' → topic='restaurants'
    Args:
        topic: one of 13 topics — general, rooms, restaurants, pool, spa, gym-fitness,
               inhouse-activities, outdoor-activities, facilities-services, policies,
               wellness-programmes, events, sustainability
    """
    topic_clean = topic.lower().strip()
    if topic_clean not in VALID_TOPICS:
        return {
            "status": "invalid_topic",
            "message": (
                f"'{topic}' is not a valid topic. "
                f"Valid topics: {VALID_TOPICS}"
            ),
            "results": [],
        }

    results = []
    for prop_id, folder in PROPERTY_FOLDER_MAP.items():
        content = _fetch_blob(folder, topic_clean)
        if content:
            results.append({"property_id": prop_id, "content": content})

    if not results:
        return {
            "status": "not_found",
            "message": f"No {topic_clean} information is currently available for any property.",
            "results": [],
        }

    return {
        "status": "success",
        "topic": topic_clean,
        "total": len(results),
        "results": results,
    }
