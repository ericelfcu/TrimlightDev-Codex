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


def first_edit(old):
    document = deepcopy(old["document"])
    document["zones"][0]["Name"] = "First committed edit"
    return snapshot(document, old, "zones")


def interrupt_initial_move(directory, old, new, after):
    """Exit without Python cleanup at the final directory publication boundary."""
    native = "move" if os.name == "nt" else "replace"
    module = storage if os.name == "nt" else os
    move = getattr(module, native)

    def interrupt(source, target, *flags):
        if Path(target) != directory:
            return move(source, target, *flags)
        if after:
            result = move(source, target, *flags)
            if os.name == "nt" and not result:
                raise OSError("Initial move failed unexpectedly")
        os._exit(81 if after else 80)

    with patch.object(module, native, interrupt):
        LibraryStore(directory).commit(old, new)


class InitialPublicationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.directory = self.root / "library"
        self.store = LibraryStore(self.directory)
        self.old = self.store.read()
        self.directory.mkdir(mode=0o700)
        self.assertEqual(self.store.read(), self.old)
        self.new = first_edit(self.old)

    def test_failure_before_initial_publication(self):
        publish = storage.publish

        def fail_initial(source, destination, *, initial=False):
            if initial:
                self.assertEqual(LibraryStore(source).read(), self.new)
                raise OSError("Interrupted before directory publication")
            publish(source, destination)

        with patch.object(storage, "publish", fail_initial), self.assertRaises(OSError):
            self.store.commit(self.old, self.new)
        self.assertTrue(self.directory.is_dir())
        self.assertFalse(any(self.directory.iterdir()))
        self.assertEqual(LibraryStore(self.directory).read(), self.old)
        self.assertFalse(list(self.root.glob(".library-*")))

    def test_failed_native_move_aborts_only_first_edit(self):
        native = "move" if os.name == "nt" else "replace"
        module = storage if os.name == "nt" else os
        move = getattr(module, native)
        observed = []

        def fail_directory_move(source, target, *flags):
            if Path(target) == self.directory:
                observed.append(self.directory.exists())
                self.assertEqual(LibraryStore(Path(source)).read(), self.new)
                # Force the real MoveFileExW / rename to fail with a missing source.
                source = str(self.root / "never-created")
            return move(source, target, *flags)

        with patch.object(module, native, fail_directory_move), self.assertRaises(OSError):
            self.store.commit(self.old, self.new)
        self.assertEqual(observed, [os.name != "nt"])
        self.assertEqual(self.directory.exists(), os.name != "nt")
        self.assertFalse(list(self.root.glob(".library-*")))
        restarted = LibraryStore(self.directory)
        self.assertEqual(restarted.read(), self.old)
        restarted.commit(self.old, self.new)
        self.assertEqual(restarted.read(), self.new)
        self.assertEqual(restarted.read(backup=True), self.old)

    def test_process_exit_either_side_of_directory_move(self):
        ctx = multiprocessing.get_context("spawn")
        for after in (False, True):
            with self.subTest(after=after):
                worker = ctx.Process(target=interrupt_initial_move,
                                     args=(self.directory, self.old, self.new, after))
                worker.start()
                try:
                    worker.join(20)
                    self.assertEqual(worker.exitcode, 81 if after else 80)
                finally:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join()
                restarted = LibraryStore(self.directory)
                if not after:
                    # A complete but unpublished stage is not a committed backup.
                    stages = list(self.root.glob(".library-*"))
                    self.assertEqual(len(stages), 1)
                    self.assertEqual(LibraryStore(stages[0]).read(), self.new)
                    self.assertEqual(restarted.read(), self.old)
                    self.assertEqual(self.directory.exists(), os.name != "nt")
                else:
                    self.assertEqual(restarted.read(), self.new)
                    self.assertEqual(restarted.read(backup=True), self.old)
                    with self.assertRaisesRegex(LibraryError, "changed on disk"):
                        restarted.commit(self.old, self.new)

    def test_committed_store_never_reenters_initial_publication(self):
        self.store.commit(self.old, self.new)
        next_edit = snapshot(self.new["document"], self.new)
        publish = storage.publish

        def fail_manifest(source, destination, *, initial=False):
            self.assertFalse(initial)
            if destination == self.directory / "manifest.json":
                raise OSError("Publication interrupted")
            publish(source, destination)

        with patch.object(storage, "publish", fail_manifest), self.assertRaises(OSError):
            self.store.commit(self.new, next_edit)
        restarted = LibraryStore(self.directory)
        self.assertEqual(restarted.read(), self.new)
        self.assertEqual(restarted.read(backup=True), self.old)
