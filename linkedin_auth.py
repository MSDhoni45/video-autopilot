"""
One-time LinkedIn OAuth setup. Run this before starting the autopilot.
Usage: python linkedin_auth.py
"""
import os
import webbrowser
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID")
CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET")
REDIRECT_URI = "http://localhost:8080/callback"
SCOPES = "openid profile email w_member_social"

_auth_code = None


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        global _auth_code
        params = parse_qs(urlparse(self.path).query)
        if "code" in params:
            _auth_code = params["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<h2>LinkedIn auth successful! Close this tab.</h2>")
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"<h2>Auth failed - check terminal.</h2>")

    def log_message(self, *args):
        pass


def run():
    if not CLIENT_ID or not CLIENT_SECRET:
        print("ERROR: Set LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET in .env first.")
        return

    auth_url = (
        "https://www.linkedin.com/oauth/v2/authorization"
        f"?response_type=code&client_id={CLIENT_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        f"&scope={SCOPES.replace(' ', '%20')}"
    )
    print("Opening LinkedIn OAuth in your browser...")
    webbrowser.open(auth_url)

    server = HTTPServer(("localhost", 8080), _CallbackHandler)
    print("Waiting for callback on http://localhost:8080 ...")
    server.handle_request()

    if not _auth_code:
        print("ERROR: Auth code not received.")
        return

    token_resp = requests.post(
        "https://www.linkedin.com/oauth/v2/accessToken",
        data={
            "grant_type": "authorization_code",
            "code": _auth_code,
            "redirect_uri": REDIRECT_URI,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    token_data = token_resp.json()
    access_token = token_data.get("access_token")
    if not access_token:
        print(f"ERROR: {token_data}")
        return

    # OIDC userinfo endpoint — works with "openid profile" scopes
    me = requests.get(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    ).json()
    user_id = me.get("sub") or me.get("id")
    if not user_id:
        print(f"ERROR: Could not get user ID. Response: {me}")
        return
    person_urn = f"urn:li:person:{user_id}"

    _update_env("LINKEDIN_ACCESS_TOKEN", access_token)
    _update_env("LINKEDIN_PERSON_URN", person_urn)

    print("\n✅ .env updated with LinkedIn credentials.")
    print(f"   LINKEDIN_PERSON_URN={person_urn}")


def _update_env(key: str, value: str):
    env_path = ".env"
    lines = open(env_path).readlines() if os.path.exists(env_path) else []
    found = False
    new_lines = []
    for line in lines:
        if line.startswith(f"{key}="):
            new_lines.append(f"{key}={value}\n")
            found = True
        else:
            new_lines.append(line)
    if not found:
        new_lines.append(f"{key}={value}\n")
    with open(env_path, "w") as f:
        f.writelines(new_lines)


if __name__ == "__main__":
    run()
