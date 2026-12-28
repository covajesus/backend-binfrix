import json
import urllib.request

req = urllib.request.Request(
    "http://127.0.0.1:8097/api/v1/auth/login",
    data=json.dumps({"email": "admin@binfrix.com", "password": "admin123"}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = json.loads(resp.read().decode())
        print("status", resp.status, "has_token", bool(body.get("token") or body.get("access_token")))
        user = body.get("user") or {}
        print("role", user.get("role"), "email", user.get("email"))
except Exception as exc:
    print(type(exc).__name__, exc)
