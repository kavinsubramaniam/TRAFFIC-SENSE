from fastapi import FastAPI
from routes import router

import os
import dotenv

dotenv.load_dotenv()

app = FastAPI()

app.include_router(router, prefix="/vehicle_service")

if __name__ == "__main__":
    import uvicorn  
    if os.getenv("ENVIRONMENT") == "local":
        uvicorn.run(
            "app:app",   # ← import string
            host="0.0.0.0",
            port=int(os.getenv("VEHICLE_SERVICE_PORT", 8002)),
            reload=True
        )
    else:
        uvicorn.run(app, host=os.getenv("VEHICLE_SERVICE_NAME"), port=int(os.getenv("VEHICLE_SERVICE_PORT")))