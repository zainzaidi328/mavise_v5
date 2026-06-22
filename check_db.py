import os
import sys

# Add frontend path to system path for imports
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend"))
from db import _get_connection

try:
    conn = _get_connection()
    c = conn.cursor()

    print("--- USERS ---")
    c.execute("SELECT * FROM users")
    print(c.fetchall())

    print("\n--- VIDEOS ---")
    c.execute("SELECT * FROM videos")
    print(c.fetchall())

    conn.close()
except Exception as e:
    print(f"Error checking PostgreSQL database: {e}")
