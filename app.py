import copy
from dotenv import load_dotenv
import flask
from flask import Flask, redirect, render_template, session, url_for
from functools import wraps
import logging
import os
from slack_sdk import WebClient
import sqlite3
import sys


_ = load_dotenv()

# Config variables
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
PORT = int(os.getenv("PORT", 5000))

# Logging
logger = logging.getLogger(__name__)
if DEBUG:
    logger.setLevel(logging.DEBUG)
else:
    logger.setLevel(logging.WARN)
handler = logging.StreamHandler(sys.stdout)
if DEBUG:
    handler.setLevel(logging.DEBUG)
else:
    logger.setLevel(logging.WARN)
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
handler.setFormatter(formatter)
logger.addHandler(handler)

# Slack Bot
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN")
if not SLACK_BOT_TOKEN:
    raise ValueError("SLACK_BOT_TOKEN is not set in environment variables.")
slack_client = WebClient(token=SLACK_BOT_TOKEN)

SLACK_SIGNING_SECRET = os.getenv("SLACK_SIGNING_SECRET")
if not SLACK_SIGNING_SECRET:
    raise ValueError("SLACK_SIGNING_SECRET is not set in environment variables.")

SLACK_CLIENT_ID = os.getenv("SLACK_CLIENT_ID")
if not SLACK_CLIENT_ID:
    raise ValueError("SLACK_CLIENT_ID is not set in environment variables.")

slack_oauth_scopes = ["users.profile:write"]

# SQLite DB
DB_PATH = os.getenv("DB_PATH", "/home/kojii/pfp-animator/database.db")
try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    _ = cursor.execute("SELECT 1")
    
    conn.close()
except sqlite3.Error as e:
    raise Exception(f"Failed to connect to database at {DB_PATH}: {e}")

# Flask
FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY")

app = Flask(__name__)
app.config["SECRET_KEY"] = FLASK_SECRET_KEY



def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session or not session["logged_in"]:
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated_function

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login")
def login():
    slack_oauth_url = f"https://slack.com/oauth/v2/authorize?scope={','.join(slack_oauth_scopes)}&client_id={SLACK_CLIENT_ID}&redirect_uri={url_for('oauth_callback', _external=True)}"
    return render_template("login.html", slack_oauth_url=slack_oauth_url)


@app.route("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/slack/oauth_redirect")
def oauth_callback():
    code = flask.request.args.get("code")
    if not code:
        return "Error: Missing code parameter", 400

    try:
        response = slack_client.oauth_v2_access(
            client_id=SLACK_CLIENT_ID,
            client_secret=SLACK_SIGNING_SECRET,
            code=code,
            redirect_uri=url_for("oauth_callback", _external=True),
        )

        if not response["ok"]:
            return f"Error during OAuth: {response['error']}", 400

        # Store user info
        session["user_id"] = response["authed_user"]["id"]
        session["logged_in"] = True

        # Save to database
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO users (user_id, access_token) VALUES (?, ?)
            """, (response["authed_user"]["id"], response["access_token"]))
            conn.commit()
            conn.close()
        except sqlite3.Error as e:
            logger.error(f"Database error: {e}")
            return "Internal Server Error", 500

        return redirect(url_for("index"))

    except Exception as e:
        return f"Error during OAuth: {str(e)}", 500


@app.route("/config")
@login_required
def config():
    return render_template("config.html")



if __name__ == "__main__":
    app.run(port=PORT, debug=DEBUG)