from dotenv import load_dotenv


def load_environment() -> None:
    """Load variables from .env into the process environment."""
    load_dotenv()
