import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app


def make_app(csrf=False, path=None):
    app = create_app(path or os.path.join(tempfile.mkdtemp(), "t.db"))
    app.config["TESTING"] = True
    app.config["CSRF_ENABLED"] = csrf
    return app


def register(client, username="alice", name="Alice Test", pw="Passw0rd!", **extra):
    return client.post("/register", data={"name": name, "username": username, "password": pw,
                                          "confirm": pw, **extra}, follow_redirects=False)


def logged_in_client(username="alice", csrf=False):
    app = make_app(csrf)
    c = app.test_client()
    register(c, username)
    return app, c
