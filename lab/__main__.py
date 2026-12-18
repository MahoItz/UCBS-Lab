import sys
import time
import webbrowser
from threading import Thread
from urllib.request import urlopen
import uvicorn
from . import server as lab


def probe():
    try:
        with urlopen(lab.URL + "/api/ping", timeout=0.4) as response:
            return response.read(100)
    except OSError:
        return b""


if probe() == b'{"app":"UCBS Lab"}':
    lab.PORT = 8766
    lab.ADDRESS = f"127.0.0.1:{lab.PORT}"
    lab.URL = "http://" + lab.ADDRESS


def running():
    return probe() == b'{"app":"UCBS Lab","pine":1}'


def show():
    for _ in range(100):
        if running():
            webbrowser.open(lab.URL)
            return
        time.sleep(0.15)


print("UCBS Lab · " + lab.URL, flush=True)
if running():
    if "--silent" not in sys.argv:
        webbrowser.open(lab.URL)
else:
    lab.server = uvicorn.Server(
        uvicorn.Config(
            lab.app,
            host="127.0.0.1",
            port=lab.PORT,
            log_level="critical",
            access_log=False,
        )
    )
    if "--silent" not in sys.argv:
        Thread(target=show, daemon=True).start()
    lab.server.run()
