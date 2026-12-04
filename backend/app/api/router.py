from fastapi import APIRouter

from app.api.routes import auth, courses, documents, generations, stats

api_router = APIRouter(prefix="/api/v1")
for r in (auth.router, courses.router, documents.router, generations.router, stats.router):
    api_router.include_router(r)
