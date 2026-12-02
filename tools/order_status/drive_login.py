"""One-time Google sign-in so story screenshots can be uploaded to YOUR Drive.
Needs drive_client_secret.json (OAuth client, type 'Desktop app') in this folder.
Scope is drive.file: the script can only see files/folders it created itself.
Run: python tools/order_status/drive_login.py  -> sign in in the browser -> done."""
import pathlib
from google_auth_oauthlib.flow import InstalledAppFlow

HERE = pathlib.Path(__file__).parent
flow = InstalledAppFlow.from_client_secrets_file(str(HERE / "drive_client_secret.json"),
                                                 ["https://www.googleapis.com/auth/drive.file"])
creds = flow.run_local_server(port=0, login_hint="someone@example.com", prompt="select_account consent")
(HERE / "drive_token.json").write_text(creds.to_json(), encoding="utf-8")
print("Signed in - drive_token.json saved.")
