import os
from urllib.parse import urlparse, unquote

import mysql.connector
from mysql.connector import Error


def get_db_connection():
    try:
        database_url = os.getenv("DATABASE_URL")

        if database_url:
            parsed = urlparse(database_url)

            config = {
                "host": parsed.hostname,
                "port": parsed.port or 3306,
                "user": unquote(parsed.username or ""),
                "password": unquote(parsed.password or ""),
                "database": unquote(parsed.path.lstrip("/")),
                "charset": "utf8mb4",
                "connection_timeout": 10
            }

            if not all([
                config["host"],
                config["user"],
                config["database"]
            ]):
                raise ValueError("Invalid hosted database configuration.")

        else:
            config = {
                "host": "localhost",
                "user": "root",
                "password": "",
                "database": "shadast_db",
                "port": 3306
            }

        connection = mysql.connector.connect(**config)

        if connection.is_connected():
            return connection

        connection.close()

    except (Error, ValueError) as e:
        print("Database connection error:", str(e))

    return None
