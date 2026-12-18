"""Event-driven mode: watch the lake for new or changed files and run the pipeline.

New documents in lake/documents/inbox/ and new releases of the curated public files trigger
a run after a short quiet period (several files usually arrive together)."""
import threading
import time
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer
from careshield_core import config
from .run import run_pipeline

QUIET_SECONDS = 30


class Debounced(FileSystemEventHandler):
    def __init__(self):
        self.timer = None
        self.lock = threading.Lock()

    def on_any_event(self, event):
        if event.is_directory:
            return
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(QUIET_SECONDS, self.fire)
            self.timer.start()

    def fire(self):
        try:
            print("pipeline:", run_pipeline(trigger="FILE_EVENT"))
        except Exception as exc:          # logged in pipeline_run; keep watching
            print("pipeline failed:", exc)


def watch():
    config.INBOX.mkdir(parents=True, exist_ok=True)
    handler, observer = Debounced(), Observer()
    observer.schedule(handler, str(config.INBOX), recursive=False)
    observer.schedule(handler, str(config.LAKE / "curated"), recursive=True)
    observer.start()
    print(f"watching {config.INBOX} and {config.LAKE / 'curated'} (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    finally:
        observer.stop(); observer.join()
