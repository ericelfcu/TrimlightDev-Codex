"""Explicit local Companion launcher. Only simulator endpoints are active until opt-in."""
import threading

from trimlight_companion import create_companion


def main():
    app = create_companion(center=True)
    worker = threading.Thread(target=app.extensions["companion"].run, daemon=True)
    worker.start()
    app.run(host="127.0.0.1", port=5003, debug=False, use_reloader=False, load_dotenv=False)


if __name__ == "__main__":
    main()
