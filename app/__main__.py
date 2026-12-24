import socket
import sys
import threading
import webbrowser

from waitress import serve

from .server import HOST, PORT, ROOT, create_app


def main():
    url = f"http://{HOST}:{PORT}"
    open_page = "--no-browser" not in sys.argv

    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex((HOST, PORT)) == 0:
            print(f"Already running at {url}")
            if open_page:
                webbrowser.open(url)
            return

    app = create_app(ROOT)
    print(f"Lecture transcriber is running at {url}")
    print("Keep this window open while you use it. Close it to stop.")
    if open_page:
        threading.Timer(1, webbrowser.open, [url]).start()
    serve(app, host=HOST, port=PORT, threads=8, max_request_body_size=4 * 1024**3)


if __name__ == "__main__":
    main()
