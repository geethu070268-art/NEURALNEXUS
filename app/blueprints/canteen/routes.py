"""/api/canteen — QR scan, collection records, daily preparation records. Owner: Dev B. See docs/API.md §3."""
from flask import Blueprint

bp = Blueprint("canteen", __name__)


@bp.post("/scan")
def scan(): raise NotImplementedError

@bp.get("/collections")
def list_collections(): raise NotImplementedError

@bp.get("/collections/summary")
def collections_summary(): raise NotImplementedError

@bp.delete("/collections/<int:collection_id>")
def void_collection(collection_id): raise NotImplementedError

@bp.get("/preparations")
def list_preparations(): raise NotImplementedError

@bp.put("/preparations/<meal_date>/<meal_type>")
def upsert_preparation(meal_date, meal_type): raise NotImplementedError
