"""Exercise independent writers using spawn on both Windows and Linux."""
from copy import deepcopy
import multiprocessing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from trimlight_library import LibraryError, LibraryStore, RecoveryRequired, snapshot
import trimlight_storage as storage


def writer(directory, name, ready, result):
    store = LibraryStore(directory)
    old = store.read()
    doc = deepcopy(old["document"])
    doc["zones"][0]["Name"] = name
    new = snapshot(doc, old, "zones")
    ready.set()
    try:
        store.commit(old, new)
    except LibraryError as error:
        result.put(str(error))
    else:
        result.put(name)


class ProcessTests(unittest.TestCase):
    def test_process_lock_first_save_and_update(self):
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as parent:
            directory = Path(parent).resolve() / "library"
            store = LibraryStore(directory)
            for attempt in range(2):
                old = store.read()
                names = [f"Writer {attempt}-{i}" for i in range(2)]
                result = ctx.Queue()
                ready = [ctx.Event(), ctx.Event()]
                workers = [ctx.Process(target=writer, args=(directory, n, event, result))
                           for n, event in zip(names, ready)]
                try:
                    with storage.exclusive(directory):
                        for worker in workers:
                            worker.start()
                        for event in ready:
                            self.assertTrue(event.wait(20))
                        for worker in workers:
                            worker.join(0.2)
                            self.assertTrue(worker.is_alive(), "Writer escaped the parent lock")
                        self.assertEqual(store.read(), old)
                    for worker in workers:
                        worker.join(20)
                        self.assertEqual(worker.exitcode, 0)
                    outcomes = [result.get(timeout=5) for _ in workers]
                    winner = store.read()["document"]["zones"][0]["Name"]
                    self.assertIn(winner, names)
                    self.assertCountEqual(outcomes, [winner, "Library changed on disk. Restart before editing."])
                    self.assertEqual(store.read(backup=True), old)
                finally:
                    for worker in workers:
                        if worker.is_alive():
                            worker.terminate()
                            worker.join()
                    result.close()
            # A new store must require validated recovery after a lost generation.
            from trimlight_library import revision
            (directory / (revision(store.read()) + ".json")).unlink()
            with self.assertRaises(RecoveryRequired):
                LibraryStore(directory).read()
            restored = snapshot(old["document"], old)
            store.commit(old, restored, recover=True)
            self.assertEqual(LibraryStore(directory).read(), restored)

    def test_empty_directory_and_failed_lock(self):
        with tempfile.TemporaryDirectory() as parent:
            directory = Path(parent).resolve() / "empty"
            directory.mkdir(mode=0o700)
            store = LibraryStore(directory)
            old = store.read()
            new = snapshot(old["document"], old)
            primitive = "trimlight_storage._open" if os.name == "nt" else "trimlight_storage.fcntl.flock"
            with patch(primitive, side_effect=PermissionError), self.assertRaises(PermissionError):
                store.commit(old, new)
            self.assertFalse(any(directory.iterdir()))
            store.commit(old, new)
            self.assertEqual(store.read(), new)
