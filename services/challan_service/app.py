from fastapi import FastAPI
from routes import router

import os
import dotenv
import logging

logging.basicConfig(level=logging.INFO)
dotenv.load_dotenv()

app = FastAPI()

app.include_router(router, prefix="/challan_service")

if __name__ == "__main__":
    import uvicorn  
    if os.getenv("ENVIRONMENT") == "local":
        uvicorn.run(
            "app:app",   # ← import string
            host="0.0.0.0",
            port=8005,
            reload=True
        )
    else:
        uvicorn.run(app, host=os.getenv("CHALLAN_SERVICE_NAME"), port=int(os.getenv("CHALLAN_SERVICE_PORT")))

