import os

import dotenv
from fastapi import FastAPI

from routes import router


dotenv.load_dotenv()

app = FastAPI(title="Traffic Sense Inference Service")

app.include_router(router, prefix="/inference_service")


if __name__ == "__main__":
    import uvicorn

    if os.getenv("ENVIRONMENT") == "local":
        uvicorn.run(
            "app:app",
            host="0.0.0.0",
            port=int(os.getenv("INFERENCE_SERVICE_PORT", "8004")),
            reload=True,
        )
    else:
        uvicorn.run(
            app,
            host=os.getenv("INFERENCE_SERVICE_NAME", "inference_service"),
            port=int(os.getenv("INFERENCE_SERVICE_PORT", "8004")),
        )
