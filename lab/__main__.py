import sys
import time
import webbrowser
from threading import Thread
from urllib.request import urlopen
import uvicorn
from . import server as lab


def running():
    try:
        with urlopen(lab.URL + "/api/ping", timeout=0.4) as response:
            return response.read(100) == b'{"app":"UCBS Lab"}'
    except OSError:
        return False


def show():
    for _ in range(100):
        if running():
            webbrowser.open(lab.URL)
            return
        time.sleep(0.15)


if running():
    if "--silent" not in sys.argv:
        webbrowser.open(lab.URL)
else:
    lab.server = uvicorn.Server(
        uvicorn.Config(
            lab.app, host="127.0.0.1", port=lab.PORT, log_level="critical", access_log=False
        )
    )
    if "--silent" not in sys.argv:
        Thread(target=show, daemon=True).start()
    lab.server.run()
