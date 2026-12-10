from fastapi import FastAPI, Response

app = FastAPI(title="HackHavoc API")


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "HackHavoc API is running"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)
