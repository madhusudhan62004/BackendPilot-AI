import asyncio
from app.core.database import database


async def main():
    doc = await database["repositories"].find_one(
        {"extracted_path": {"$exists": True}},
        sort=[("_id", -1)],
    )
    if doc is None:
        print("No repository with extracted_path found")
        return
    print(doc["status"], "->", doc["extracted_path"])


asyncio.run(main())