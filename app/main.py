from fastapi import FastAPI

app = FastAPI(title="IncidentOS-AI")

@app.get("/health")

def health():
    return {"status" : "ok"}