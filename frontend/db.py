import psycopg2
import os
import hashlib

def _get_connection():
    host = os.environ.get("DB_HOST", "localhost")
    port = os.environ.get("DB_PORT", "5432")
    database = os.environ.get("DB_NAME", "mavise")
    user = os.environ.get("DB_USER", "postgres")
    primary_password = os.environ.get("DB_PASSWORD", "postgres")

    passwords_to_try = [primary_password]
    for fallback in ["postgres", "halamadrid", "admin", "root", ""]:
        if fallback not in passwords_to_try:
            passwords_to_try.append(fallback)

    last_error = None
    for pwd in passwords_to_try:
        try:
            return psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=user,
                password=pwd
            )
        except psycopg2.OperationalError as e:
            last_error = e
            continue

    print("\n" + "="*80)
    print("DATABASE CONNECTION ERROR:")
    print("Could not connect to PostgreSQL database.")
    print("Please check that your PostgreSQL server is running and the credentials are correct.")
    print(f"Details: {last_error}")
    print("="*80 + "\n")
    raise last_error

def init_db():
    try:
        conn = _get_connection()
        c = conn.cursor()
        # Users table
        c.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        ''')
        # Alter user table to add columns if they don't exist
        c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT')
        c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name TEXT')
        c.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT UNIQUE')
        
        # Videos table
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
        c.execute('INSERT INTO users (username, password_hash, first_name, last_name, email) VALUES (%s, %s, %s, %s, %s)', 
                  (username, _hash_password(password), first_name, last_name, email))
        conn.commit()
        return True
    except psycopg2.IntegrityError:
        return False
    finally:
        conn.close()

def verify_user(username, password):
    conn = _get_connection()
    c = conn.cursor()
    c.execute('SELECT id, username, first_name, last_name, email FROM users WHERE (username = %s OR email = %s) AND password_hash = %s', 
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
    c.execute('INSERT INTO videos (user_id, original_file_name, saved_file_path) VALUES (%s, %s, %s)',
              (user_id, file_name, file_path))
    conn.commit()
    conn.close()

def get_user_videos(user_id):
    conn = _get_connection()
    c = conn.cursor()
    # Cast created_at to string format to maintain frontend compatibility
    c.execute('''
        SELECT id, original_file_name, saved_file_path, 
               TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') as created_at 
        FROM videos 
        WHERE user_id = %s 
        ORDER BY created_at DESC
    ''', (user_id,))
    videos = c.fetchall()
    conn.close()
    return videos

def get_user_stats(user_id):
    """Returns the total number of videos processed by the user."""
    conn = _get_connection()
    c = conn.cursor()
    c.execute('SELECT COUNT(id) FROM videos WHERE user_id = %s', (user_id,))
    count = c.fetchone()[0]
    conn.close()
    return count

def get_user_video_timeline(user_id):
    """Returns a list of tuples (date, count) representing the number of videos processed per day."""
    conn = _get_connection()
    c = conn.cursor()
    c.execute('''
        SELECT created_at::date as date, COUNT(id) as count 
        FROM videos 
        WHERE user_id = %s 
        GROUP BY created_at::date
        ORDER BY date ASC
    ''', (user_id,))
    timeline = c.fetchall()
    conn.close()
    return timeline

def get_recent_videos(user_id, limit=5):
    """Returns the most recent videos processed by the user."""
    conn = _get_connection()
    c = conn.cursor()
    # Cast created_at to string format to maintain frontend compatibility
    c.execute('''
        SELECT original_file_name, 
               TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') as created_at, 
               saved_file_path 
        FROM videos 
        WHERE user_id = %s 
        ORDER BY created_at DESC 
        LIMIT %s
    ''', (user_id, limit))
    recent = c.fetchall()
    conn.close()
    return recent

def delete_video_db(video_id):
    """Deletes a video record from the database and returns its saved file path."""
    conn = _get_connection()
    c = conn.cursor()
    c.execute('SELECT saved_file_path FROM videos WHERE id = %s', (video_id,))
    row = c.fetchone()
    file_path = None
    if row:
        file_path = row[0]
        c.execute('DELETE FROM videos WHERE id = %s', (video_id,))
        conn.commit()
    conn.close()
    return file_path

# Initialize database tables on load
init_db()
