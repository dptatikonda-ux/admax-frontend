from fastapi import APIRouter
from pydantic import BaseModel
from services.embed_service import add_to_knowledge_base, search_knowledge_base

router = APIRouter()

class DocRequest(BaseModel):
    title: str
    content: str
    doc_type: str = "guide"
    tags: list = []

@router.post("/knowledge/add")
async def add_doc(req: DocRequest):
    success = add_to_knowledge_base(
        req.title, req.content, req.doc_type, req.tags
    )
    return {"success": success}

@router.get("/knowledge/search")
async def search(q: str):
    results = search_knowledge_base(q)
    return {"results": results, "count": len(results)}