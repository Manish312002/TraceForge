from fastapi import FastAPI

app = FastAPI(
    title="TraceForge API",
    description="Open-source AI observability and evaluation platform.",
    version="0.1.0"
)


@app.get("/")
async def root():
    return {
        "name": "TraceForge",
        "version": "0.1.0",
        "message": "AI observability platform is running."
    }


@app.get("/health/live")
async def health_live():
    return {
        "status": "Alive"
    }

@app.get("/health/ready")
async def health_ready():
    return {
        "status": "ready",
        "dependencies": {
            "database": "not_configured",
            "event_store": "not_configured",
        },
    }

