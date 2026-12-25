
from sqlalchemy import text

from .session import engine


def check_database_connection() -> bool:

    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT 1")
        ).scalar_one()

        return result == 1


def initialize_database() -> None:

    if not check_database_connection():
        raise RuntimeError(
            "Database connectivity check failed."
        )


if __name__ == "__main__":

    initialize_database()

    print("Database connection successful.")
    print("Database foundation initialized.")
