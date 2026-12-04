from fastapi import APIRouter
from services.benchmark_updater import get_latest_benchmarks_payload, run_daily_benchmark_check

router = APIRouter()


@router.get("/benchmarks/latest")
async def get_latest_benchmarks():
    return get_latest_benchmarks_payload()


@router.post("/benchmarks/refresh")
async def trigger_benchmark_refresh():
    audit = run_daily_benchmark_check()
    latest = get_latest_benchmarks_payload()
    return {"audit": audit, "snapshot": latest}
