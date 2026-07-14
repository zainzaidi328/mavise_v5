import os
import hashlib

# Backend selection:
#   - If DB_HOST is set (START_SPA.bat sets it locally), use PostgreSQL.
#   - Otherwise fall back to a local SQLite file. This lets the API run in
#     environments without a PostgreSQL server (e.g. Hugging Face Spaces).
#     Note: on HF Spaces the filesystem is ephemeral, so SQLite data resets
#     when the Space restarts.
USE_POSTGRES = bool(os.environ.get("DB_HOST"))

if USE_POSTGRES:
    import psycopg2
    _IntegrityError = None  # set lazily below
else:
    import sqlite3
    SQLITE_PATH = os.environ.get(
        "SQLITE_PATH",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "mavise.db")
    )


def _get_connection():
    if USE_POSTGRES:
        try:
            return psycopg2.connect(
                host=os.environ.get("DB_HOST", "localhost"),
                port=os.environ.get("DB_PORT", "5432"),
                database=os.environ.get("DB_NAME", "mavise"),
                user=os.environ.get("DB_USER", "postgres"),
                password=os.environ.get("DB_PASSWORD", "postgres")
            )
        except psycopg2.OperationalError as e:
            print("\n" + "="*80)
            print("DATABASE CONNECTION ERROR:")
            print("Could not connect to PostgreSQL database.")
            print("Please check that your PostgreSQL server is running and the credentials are correct.")
            print(f"Details: {e}")
            print("="*80 + "\n")
            raise
    return sqlite3.connect(SQLITE_PATH)


def _q(sql):
    """Translate %s placeholders to ? for SQLite."""
    return sql if USE_POSTGRES else sql.replace("%s", "?")


def _integrity_error():
    if USE_POSTGRES:
        return psycopg2.IntegrityError
    return sqlite3.IntegrityError


def init_db():
    try:
        conn = _get_connection()
        c = conn.cursor()
        if USE_POSTGRES:
            c.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL
                )
            ''')
            c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT')
            c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name TEXT')
            c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT UNIQUE')
            c.execute('''
                CREATE TABLE IF NOT EXISTS videos (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    original_file_name TEXT NOT NULL,
                    saved_file_path TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                )
            ''')
        else:
            c.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    first_name TEXT,
                    last_name TEXT,
                    email TEXT UNIQUE
                )
            ''')
            c.execute('''
                CREATE TABLE IF NOT EXISTS videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    original_file_name TEXT NOT NULL,
                    saved_file_path TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                )
            ''')
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Database initialization failed: {e}")


def _hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def create_user(username, password, first_name=None, last_name=None, email=None):
    conn = _get_connection()
    c = conn.cursor()
    try:
        c.execute(_q('INSERT INTO users (username, password_hash, first_name, last_name, email) VALUES (%s, %s, %s, %s, %s)'),
                  (username, _hash_password(password), first_name, last_name, email))
        conn.commit()
        return True
    except _integrity_error():
        return False
    finally:
        conn.close()


def verify_user(username, password):
    conn = _get_connection()
    c = conn.cursor()
    c.execute(_q('SELECT id, username, first_name, last_name, email FROM users WHERE (username = %s OR email = %s) AND password_hash = %s'),
              (username, username, _hash_password(password)))
    user = c.fetchone()
    conn.close()
    if user:
        return {
            "id": user[0],
            "username": user[1],
            "first_name": user[2],
            "last_name": user[3],
            "email": user[4]
        }
    return None


def save_video_record(user_id, file_name, file_path):
    conn = _get_connection()
    c = conn.cursor()
    c.execute(_q('INSERT INTO videos (user_id, original_file_name, saved_file_path) VALUES (%s, %s, %s)'),
              (user_id, file_name, file_path))
    conn.commit()
    conn.close()


def get_user_videos(user_id):
    conn = _get_connection()
    c = conn.cursor()
    if USE_POSTGRES:
        date_expr = "TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS')"
    else:
        date_expr = "strftime('%Y-%m-%d %H:%M:%S', created_at)"
    c.execute(_q(f'''
        SELECT id, original_file_name, saved_file_path,
               {date_expr} as created_at
        FROM videos
        WHERE user_id = %s
        ORDER BY created_at DESC
    '''), (user_id,))
    videos = c.fetchall()
    conn.close()
    return videos


def get_user_stats(user_id):
    """Returns the total number of videos processed by the user."""
    conn = _get_connection()
    c = conn.cursor()
    c.execute(_q('SELECT COUNT(id) FROM videos WHERE user_id = %s'), (user_id,))
    count = c.fetchone()[0]
    conn.close()
    return count


def get_user_video_timeline(user_id):
    """Returns a list of tuples (date, count) representing the number of videos processed per day."""
    conn = _get_connection()
    c = conn.cursor()
    date_expr = "created_at::date" if USE_POSTGRES else "date(created_at)"
    c.execute(_q(f'''
        SELECT {date_expr} as date, COUNT(id) as count
        FROM videos
        WHERE user_id = %s
        GROUP BY {date_expr}
        ORDER BY date ASC
    '''), (user_id,))
    timeline = c.fetchall()
    conn.close()
    return timeline


def get_recent_videos(user_id, limit=5):
    """Returns the most recent videos processed by the user."""
    conn = _get_connection()
    c = conn.cursor()
    if USE_POSTGRES:
        date_expr = "TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS')"
    else:
        date_expr = "strftime('%Y-%m-%d %H:%M:%S', created_at)"
    c.execute(_q(f'''
        SELECT original_file_name,
               {date_expr} as created_at,
               saved_file_path
        FROM videos
        WHERE user_id = %s
        ORDER BY created_at DESC
        LIMIT %s
    '''), (user_id, limit))
    recent = c.fetchall()
    conn.close()
    return recent


def delete_video_db(video_id):
    """Deletes a video record from the database and returns its saved file path."""
    conn = _get_connection()
    c = conn.cursor()
    c.execute(_q('SELECT saved_file_path FROM videos WHERE id = %s'), (video_id,))
    row = c.fetchone()
    file_path = None
    if row:
        file_path = row[0]
        c.execute(_q('DELETE FROM videos WHERE id = %s'), (video_id,))
        conn.commit()
    conn.close()
    return file_path


# Initialize database tables on load
init_db()
