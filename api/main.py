from fastapi import FastAPI

app = FastAPI(title="AI Evaluation Pipeline")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}