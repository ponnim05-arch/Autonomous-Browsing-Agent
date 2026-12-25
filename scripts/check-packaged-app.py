"""Try the packaged backend on real Windows, started the way desktop/main.cjs starts it.

Only the AI provider is replaced: a small local server gives scripted answers.
Notepad, the files, the Recycle Bin and the permission question are real.

    python scripts/check-packaged-app.py backend/dist/agent-backend/agent-backend.exe
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT, MODEL_PORT = 8790, 8791
APP = f"http://127.0.0.1:{PORT}"
DOCUMENTS = Path.home() / "Documents"
NOTE, OLD = DOCUMENTS / "hi sunny check.txt", DOCUMENTS / "old notes check.txt"

TYPE_BY_HAND = [
    "PLACE: computer\n1. open Notepad\n2. type hi sunny in a new file\n3. save it in Documents",
    "PART: 1\nTOOL: open_app\nname: Notepad",
    "PART: 2\nTOOL: type_text\ntext: hi sunny",
    "PART: 3\nTOOL: press_keys\nkeys: ctrl+s",
    f"PART: 3\nTOOL: type_text\ntext: {NOTE}",
    "PART: 3\nTOOL: press_keys\nkeys: enter",
    f"PART: 3\nTOOL: read_file\npath: {NOTE}",
    "PART: 3\nTOOL: finish\nmessage: Saved.",
    "DONE",
]
DELETE = ["PLACE: computer\n1. delete the file", f"PART: 1\nTOOL: delete\npath: {OLD}"]
answers: list[str] = []


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        text = answers.pop(0) if answers else "TOOL: give_up\nmessage: The script has ended."
        body = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "x", "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def api(path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(APP + path, data, {"Content-Type": "application/json", **(headers or {})})
    return json.load(urllib.request.urlopen(request, timeout=30))


async def run(goal, script, allow=None):
    """The end of the run, the questions it asked, and how many pictures of the screen came."""
    from websockets.asyncio.client import connect

    answers[:] = script
    run_id = api("/api/run", {"goal": goal})["run_id"]
    asked, pictures = [], 0
    async with connect(f"ws://127.0.0.1:{PORT}/ws/agent/{run_id}", origin=APP, max_size=None) as socket:
        async for message in socket:
            event = json.loads(message)
            kind, data = event["type"], event["data"]
            if kind == "status":
                print("   ", data["message"])
            elif kind == "viewport_frame":
                pictures += 1
            elif kind == "confirm_request":
                asked.append(data["question"])
                await socket.send(json.dumps({"action": "confirm", "id": data["id"], "allowed": allow}))
            elif kind == "run_finished":
                print("  ->", data["status"], "|", data["message"])
                return data, asked, pictures


async def check():
    assert api("/api/config")["can_use_computer"] is True

    NOTE.unlink(missing_ok=True)
    end, asked, pictures = await run("open notepad and type hi sunny in a new file and save that file documents", TYPE_BY_HAND)
    assert end["status"] == "success", end
    assert NOTE.read_text(encoding="utf-8-sig") == "hi sunny"
    assert not asked and pictures >= 5, (asked, pictures)

    OLD.write_text("old")
    end, asked, _ = await run("delete old notes", [*DELETE, "TOOL: give_up\nmessage: no"], allow=False)
    assert end["status"] == "failed" and OLD.exists() and OLD.name in asked[0], (end, asked)
    end, asked, _ = await run("delete old notes", [*DELETE, "TOOL: finish\nmessage: Deleted.", "DONE"], allow=True)
    assert end["status"] == "success" and not OLD.exists() and len(asked) == 1, (end, asked)

    runs = api("/api/runs")
    assert runs[-1]["total_actions"] == 6 and runs[-1]["total_tokens"] == 90, runs[-1]


def main():
    data = tempfile.mkdtemp()
    env = {**os.environ, "PORT": str(PORT), "APP_DATA_DIR": data, "DB_PATH": f"{data}/a.db", "LOG_DIR": f"{data}/runs",
           "IS_SERVER": "false", "API_TOKEN": "", "DESKTOP_CONTROL_TOKEN": "c" * 64, "CORS_ORIGINS": APP,
           "NVIDIA_API_KEY": "test", "NVIDIA_BASE_URL": f"http://127.0.0.1:{MODEL_PORT}/v1", "LLM_PROVIDER": "nvidia"}
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", MODEL_PORT), Model).serve_forever, daemon=True).start()
    log = open(f"{data}/backend.log", "w+", encoding="utf-8", errors="replace")
    backend = subprocess.Popen([str(Path(sys.argv[1]).resolve())], cwd=data, env=env, stdout=log, stderr=log)
    try:
        for _ in range(120):
            try:
                api("/api/health")
                break
            except OSError:
                time.sleep(0.5)
        asyncio.run(asyncio.wait_for(check(), 240))
        api("/api/desktop/shutdown", {}, {"x-desktop-control-token": "c" * 64})
        assert backend.wait(15) == 0
        print("The packaged app works.")
    except BaseException:
        log.seek(0)
        print(log.read()[-6000:])
        raise
    finally:
        backend.kill()


if __name__ == "__main__":
    main()
