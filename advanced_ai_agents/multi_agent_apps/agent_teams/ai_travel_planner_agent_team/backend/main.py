import os
from dotenv import load_dotenv
from loguru import logger

# Load environment variables
logger.info("Loading environment variables")
load_dotenv()
logger.info("Environment variables loaded")

# Import and setup logging configuration
from config.logger import setup_logging

# Configure logging with loguru
setup_logging(console_level="INFO")

from api.app import app

if __name__ == "__main__":
    logger.info("Starting TripCraft AI API server")
    import uvicorn
    # Local only by default; set HOST=0.0.0.0 to accept connections from other machines
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=8000)
