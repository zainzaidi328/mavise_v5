import os
import sys
import sqlite3

# Add frontend path to system path for imports
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend"))
from db import _get_connection, init_db

SQLITE_DB = "frontend/mavise.db"

def migrate():
    if not os.path.exists(SQLITE_DB):
        print(f"No SQLite database found at {SQLITE_DB}. Nothing to migrate.")
        return

    print("Connecting to SQLite database...")
    lite_conn = sqlite3.connect(SQLITE_DB)
    lite_cur = lite_conn.cursor()

    try:
        print("Connecting to PostgreSQL database...")
        # Initialize PostgreSQL tables if they don't exist
        init_db()
        
        pg_conn = _get_connection()
        pg_cur = pg_conn.cursor()
    except Exception as e:
        print(f"Failed to connect to PostgreSQL: {e}")
        lite_conn.close()
        return

    try:
        # Migrate Users
        print("Migrating users...")
        lite_cur.execute("SELECT id, username, password_hash FROM users")
        users = lite_cur.fetchall()
        
        migrated_users = 0
        for user in users:
            uid, username, password_hash = user
            try:
                pg_cur.execute(
                    "INSERT INTO users (id, username, password_hash) VALUES (%s, %s, %s) ON CONFLICT (username) DO NOTHING",
                    (uid, username, password_hash)
                )
                migrated_users += 1
            except Exception as e:
                print(f"Skipping user {username}: {e}")
        
        # Reset serial sequence for users
        if users:
            pg_cur.execute("SELECT setval(pg_get_serial_sequence('users', 'id'), COALESCE(MAX(id), 1)) FROM users")
        
        # Migrate Videos
        print("Migrating videos...")
        lite_cur.execute("SELECT id, user_id, original_file_name, saved_file_path, created_at FROM videos")
        videos = lite_cur.fetchall()
        
        migrated_videos = 0
        for video in videos:
            vid_id, user_id, og_name, file_path, created_at = video
            try:
                pg_cur.execute(
                    "INSERT INTO videos (id, user_id, original_file_name, saved_file_path, created_at) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (vid_id, user_id, og_name, file_path, created_at)
                )
                migrated_videos += 1
            except Exception as e:
                print(f"Skipping video {og_name} (ID: {vid_id}): {e}")

        # Reset serial sequence for videos
        if videos:
            pg_cur.execute("SELECT setval(pg_get_serial_sequence('videos', 'id'), COALESCE(MAX(id), 1)) FROM videos")

        pg_conn.commit()
        print("\n" + "="*50)
        print(f"Migration completed successfully!")
        print(f"Migrated {migrated_users} users.")
        print(f"Migrated {migrated_videos} videos.")
        print("="*50 + "\n")

    except Exception as e:
        pg_conn.rollback()
        print(f"An error occurred during migration: {e}")
    finally:
        lite_conn.close()
        pg_conn.close()

if __name__ == "__main__":
    migrate()
