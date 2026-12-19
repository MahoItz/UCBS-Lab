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


def running():
    return probe() == b'{"app":"UCBS Lab","pine":1,"watch":1}'


def choose_port():
    import socket

    free = None
    for port in range(8765, 8775):
        lab.PORT = port
        lab.ADDRESS = f"127.0.0.1:{port}"
        lab.URL = "http://" + lab.ADDRESS
        with socket.socket() as check:
            try:
                check.bind(("127.0.0.1", port))
            except OSError:
                if running():
                    return
            else:
                if free is None:
                    free = port
    if free is None:
        sys.exit("Нет свободного локального порта UCBS.")
    lab.PORT = free
    lab.ADDRESS = f"127.0.0.1:{free}"
    lab.URL = "http://" + lab.ADDRESS


choose_port()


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
