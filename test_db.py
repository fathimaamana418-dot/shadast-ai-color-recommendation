
from db import get_db_connection

connection = get_db_connection()

if connection:
    print("SUCCESS: Connected to Shadast database!")

    cursor = connection.cursor()
    cursor.execute("SHOW TABLES")

    print("Tables in shadast_db:")
    for table in cursor.fetchall():
        print(table[0])

    cursor.close()
    connection.close()
else:
    print("FAILED: Could not connect to the database.")