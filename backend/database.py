import os
from datetime import datetime, timezone
from uuid import uuid4
from bson import ObjectId
from pymongo import DESCENDING, MongoClient

_collection = None
_memory_store: list[dict] = []


def init_db():
    global _collection
    uri = os.getenv("MONGO_URI", "").strip()
    if not uri or not uri.startswith("mongodb"):
        print("[ClaimShield DB] MONGO_URI not set - running with temporary in-memory store.")
        _collection = None
        return

    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        db = client["claimshield"]
        _collection = db["audits"]
        print("[ClaimShield DB] Connected to MongoDB Atlas successfully.")
    except Exception as exc:
        print(f"[ClaimShield DB] Atlas connection failed ({exc}) - falling back to in-memory store.")
        _collection = None


def _serialize(doc: dict) -> dict:
    clean = dict(doc)
    if "_id" in clean:
        clean["id"] = str(clean.pop("_id"))
    return clean


def save_audit(audit_doc: dict) -> dict:
    doc = dict(audit_doc)
    doc["status"] = doc.get("status", "Draft")
    doc["created_at"] = datetime.now(timezone.utc).isoformat()

    if _collection is not None:
        result = _collection.insert_one(doc)
        doc["id"] = str(result.inserted_id)
        doc.pop("_id", None)
        return doc

    doc["id"] = str(uuid4())
    _memory_store.insert(0, doc)
    return doc


def list_audits(limit: int = 20) -> list[dict]:
    if _collection is not None:
        cursor = _collection.find().sort("created_at", DESCENDING).limit(limit)
        return [_serialize(doc) for doc in cursor]
    return _memory_store[:limit]


def get_audit_by_id(audit_id: str) -> dict | None:
    if _collection is not None:
        if not ObjectId.is_valid(audit_id):
            return None
        doc = _collection.find_one({"_id": ObjectId(audit_id)})
        return _serialize(doc) if doc else None

    for item in _memory_store:
        if item["id"] == audit_id:
            return item
    return None


def update_audit_status(audit_id: str, new_status: str) -> dict | None:
    if _collection is not None:
        if not ObjectId.is_valid(audit_id):
            return None
        _collection.update_one(
            {"_id": ObjectId(audit_id)},
            {"$set": {"status": new_status}},
        )
        return get_audit_by_id(audit_id)

    for item in _memory_store:
        if item["id"] == audit_id:
            item["status"] = new_status
            return item
    return None
