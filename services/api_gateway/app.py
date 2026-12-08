from importlib.resources import path
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from utils.validate_user import validate_user
from utils.forward_request import forward_request

import os
import dotenv

dotenv.load_dotenv()

app = FastAPI()

allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ALL_METHODS = ["GET","POST","PUT","DELETE","PATCH","OPTIONS","HEAD"]


def _is_public_route(path: str) -> bool:
    return (
        path.startswith("/user_service/login")
        or path.startswith("/user_service/staff/login")
        or path.startswith("/inference_service/evidence")
    )


@app.api_route("/", methods=ALL_METHODS)
async def root(request: Request):
    if _is_public_route(request.url.path):
        return await forward_request(request)

    user_claims = await validate_user(request)
    request.state.user_id = user_claims.get("user_id")
    request.state.user_role = user_claims.get("role")
    request.state.login_id = user_claims.get("login_id")

    return await forward_request(request)



@app.api_route("/{path:path}", methods=ALL_METHODS)
async def gateway(request: Request, path: str):
    if _is_public_route(request.url.path):
        return await forward_request(request)

    user_claims = await validate_user(request)
    request.state.user_id = user_claims.get("user_id")
    request.state.user_role = user_claims.get("role")
    request.state.login_id = user_claims.get("login_id")

    return await forward_request(request)



if __name__ == "__main__":
    import uvicorn  
    if os.getenv("ENVIRONMENT") == "local":
        uvicorn.run(
            "app:app",   # ← import string
            host="0.0.0.0",
            port=8000,
            reload=True
        )
    else:
        uvicorn.run(app, host=os.getenv("USER_SERVICE_HOST"), port=int(os.getenv("USER_SERVICE_PORT")))
