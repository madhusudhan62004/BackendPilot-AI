from collections import Counter
from datetime import datetime, timezone

from bson import ObjectId

from app.core.database import database
from app.system_model.schemas import UnifiedSystemModel

system_models_collection = database["system_models"]
system_nodes_collection = database["system_nodes"]
system_relationships_collection = database["system_relationships"]

# Keep the latest versions of each repository's model for re-analysis history.
VERSIONS_TO_KEEP = 3
INSERT_CHUNK_SIZE = 1000

_indexes_ready = False


async def _ensure_indexes() -> None:
    global _indexes_ready

    if _indexes_ready:
        return

    await system_models_collection.create_index(
        [("repository_id", 1), ("version", -1)], unique=True
    )
    await system_models_collection.create_index(
        [("repository_id", 1), ("is_current", 1)]
    )
    await system_nodes_collection.create_index(
        [("model_id", 1), ("id", 1)], unique=True
    )
    await system_nodes_collection.create_index([("model_id", 1), ("type", 1)])
    await system_nodes_collection.create_index([("model_id", 1), ("name", 1)])
    await system_relationships_collection.create_index(
        [("model_id", 1), ("source_id", 1)]
    )
    await system_relationships_collection.create_index(
        [("model_id", 1), ("target_id", 1)]
    )

    _indexes_ready = True


async def _insert_in_chunks(collection, documents: list[dict]) -> None:
    for start in range(0, len(documents), INSERT_CHUNK_SIZE):
        await collection.insert_many(documents[start:start + INSERT_CHUNK_SIZE])


async def _delete_model_documents(model_id: ObjectId) -> None:
    await system_nodes_collection.delete_many({"model_id": model_id})
    await system_relationships_collection.delete_many({"model_id": model_id})
    await system_models_collection.delete_one({"_id": model_id})


async def save_system_model(
    repository_id: str,
    project_id: str,
    model: UnifiedSystemModel,
) -> dict:
    """Store a model as a new version and make it the current one.

    Nodes and relationships are written first; the model only becomes
    `is_current` once everything was stored, so a failed save never
    replaces a good model.
    """
    await _ensure_indexes()

    repo_oid = ObjectId(repository_id)

    last = await system_models_collection.find_one(
        {"repository_id": repo_oid},
        sort=[("version", -1)],
        projection={"version": 1},
    )
    version = (last["version"] if last else 0) + 1

    header = {
        "repository_id": repo_oid,
        "project_id": ObjectId(project_id),
        "version": version,
        "schema_version": model.schema_version,
        "status": "saving",
        "is_current": False,
        "repository": model.repository.model_dump(),
        "stats": model.stats.model_dump(),
        "node_counts": dict(Counter(node.type for node in model.nodes)),
        "relationship_counts": dict(
            Counter(rel.type for rel in model.relationships)
        ),
        "created_at": datetime.now(timezone.utc),
    }

    result = await system_models_collection.insert_one(header)
    model_id = result.inserted_id

    try:
        await _insert_in_chunks(
            system_nodes_collection,
            [{**node.model_dump(), "model_id": model_id} for node in model.nodes],
        )
        await _insert_in_chunks(
            system_relationships_collection,
            [
                {**rel.model_dump(), "model_id": model_id}
                for rel in model.relationships
            ],
        )

        await system_models_collection.update_one(
            {"_id": model_id},
            {"$set": {"is_current": True, "status": "ready"}},
        )
        await system_models_collection.update_many(
            {
                "repository_id": repo_oid,
                "_id": {"$ne": model_id},
                "is_current": True,
            },
            {"$set": {"is_current": False}},
        )
    except Exception:
        await _delete_model_documents(model_id)
        raise

    await _prune_old_models(repo_oid, version)

    header["_id"] = model_id
    header["is_current"] = True
    header["status"] = "ready"
    return header


async def _prune_old_models(repo_oid: ObjectId, latest_version: int) -> None:
    cursor = system_models_collection.find(
        {
            "repository_id": repo_oid,
            "version": {"$lte": latest_version - VERSIONS_TO_KEEP},
        },
        projection={"_id": 1},
    )

    for old in await cursor.to_list(length=None):
        await _delete_model_documents(old["_id"])


async def get_current_model_header(repository_id: str) -> dict | None:
    return await system_models_collection.find_one(
        {"repository_id": ObjectId(repository_id), "is_current": True},
        sort=[("version", -1)],
    )


async def get_model_nodes(model_id: ObjectId) -> list[dict]:
    cursor = system_nodes_collection.find(
        {"model_id": model_id},
        projection={"_id": 0, "model_id": 0},
    )
    return await cursor.to_list(length=None)


async def get_model_relationships(model_id: ObjectId) -> list[dict]:
    cursor = system_relationships_collection.find(
        {"model_id": model_id},
        projection={"_id": 0, "model_id": 0},
    )
    return await cursor.to_list(length=None)


async def delete_models_for_repository(repository_id: str) -> None:
    cursor = system_models_collection.find(
        {"repository_id": ObjectId(repository_id)},
        projection={"_id": 1},
    )

    for model in await cursor.to_list(length=None):
        await _delete_model_documents(model["_id"])