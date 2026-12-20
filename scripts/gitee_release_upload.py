import json
import mimetypes
import os
import secrets
import sys
import urllib.request

API = "https://gitee.com/api/v5/repos/zhang-jinge11/stm32f407-camera-driver/releases/{rid}/attach_files"
RELEASE_ID = sys.argv[1]
TOKEN = sys.argv[2]
FILES = sys.argv[3:]

for path in FILES:
    name = os.path.basename(path)
    with open(path, "rb") as fh:
        data = fh.read()
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    boundary = "----dsh" + secrets.token_hex(12)
    body = b"".join([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'.encode(),
        f"Content-Type: {ctype}\r\n\r\n".encode(),
        data,
        f"\r\n--{boundary}--\r\n".encode(),
    ])
    req = urllib.request.Request(
        API.format(rid=RELEASE_ID),
        data=body,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"token {TOKEN}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        print(f"OK  {name}  id={payload.get('id')}  size={payload.get('size')}  "
              f"download={payload.get('browser_download_url')}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        print(f"FAIL {name}  HTTP {exc.code}  {detail}")
