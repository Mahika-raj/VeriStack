from fastapi import FastAPI

app = FastAPI(title="VeriStack API")

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
