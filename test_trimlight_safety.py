"""Use mocks for dispatch and inspect live entry points only as source."""
import ast
import os
import unittest
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import trimlight_safety as safety


@contextmanager
def isolated():
    """Block application I/O even during simulator import."""
    with ExitStack() as stack:
        for target in ("urllib.request.urlopen", "socket.getaddrinfo",
                       "socket.create_connection", "socket.socket", "subprocess.run",
                       "subprocess.Popen", "os.system", "os.open", "builtins.open",
                       "io.open", "pathlib.Path.home"):
            stack.enter_context(patch(target, side_effect=AssertionError(target)))
        yield


class DispatchTests(unittest.TestCase):
    def setUp(self):
        environment = patch.object(os, "environ", {"TRIMLIGHT_OFFLINE": "1"})
        environment.start()
        self.addCleanup(environment.stop)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(isolated())

    def test_all_present_values_block_calls_and_imports(self):
        operation = Mock()
        for value in ("1", "0", "", "false", "invalid"):
            os.environ["TRIMLIGHT_OFFLINE"] = value
            with self.assertRaises(safety.OfflineError):
                safety.live_call(operation)
            with self.assertRaises(safety.OfflineError):
                safety.load_live_cli()
        operation.assert_not_called()

    def test_denied_operations_never_reach_dependencies(self):
        import subprocess
        import urllib.request

        for operation in (Path("/mock/file").open, urllib.request.urlopen,
                          subprocess.run, Mock(name="controller")):
            with self.assertRaises(safety.OfflineError):
                safety.live_call(operation)

    def test_cached_dispatch_rechecks_after_enable(self):
        dispatch = safety.live_call
        del os.environ["TRIMLIGHT_OFFLINE"]
        operation = Mock(return_value="mock result")
        self.assertEqual(dispatch(operation, 1, timeout=20), "mock result")
        os.environ["TRIMLIGHT_OFFLINE"] = "1"
        with self.assertRaises(safety.OfflineError):
            dispatch(operation, 2)
        operation.assert_called_once_with(1, timeout=20)

    def test_switch_during_dynamic_import(self):
        spec = Mock()

        def create_module(_):
            os.environ["TRIMLIGHT_OFFLINE"] = "1"
            return Mock()

        with patch.object(Path, "home", return_value=Path("/mock")), \
                patch("importlib.util.spec_from_file_location", return_value=spec), \
                patch("importlib.util.module_from_spec", side_effect=create_module):
            del os.environ["TRIMLIGHT_OFFLINE"]
            with self.assertRaises(safety.OfflineError):
                safety.load_live_cli()
        spec.loader.exec_module.assert_not_called()


    def test_loaded_adapter_rechecks_cached_methods(self):
        spec, module = Mock(), Mock()
        del os.environ["TRIMLIGHT_OFFLINE"]
        with patch.object(Path, "home", return_value=Path("/mock")), \
                patch("importlib.util.spec_from_file_location", return_value=spec) as lookup, \
                patch("importlib.util.module_from_spec", return_value=module):
            adapter = safety.load_live_cli("preview")
            lookup.assert_called_once_with("preview", str(Path("/mock/trimlight-cli.py")))
            spec.loader.exec_module.assert_called_once_with(module)
        get, post = adapter.api_get, adapter.api_post
        self.assertIs(get("devices"), module.api_get.return_value)
        self.assertIs(post("status", "mock", {}), module.api_post.return_value)
        os.environ["TRIMLIGHT_OFFLINE"] = "1"
        with self.assertRaises(safety.OfflineError):
            get("devices")
        with self.assertRaises(safety.OfflineError):
            post("status", "mock", {})
        module.api_get.assert_called_once_with("devices")
        module.api_post.assert_called_once_with("status", "mock", {})

    def test_http_get_and_post(self):
        for method in ("GET", "POST"):
            with self.subTest(method=method), patch.object(safety.urllib.request, "urlopen") as send:
                request = Mock(method=method)
                with self.assertRaises(safety.OfflineError):
                    safety.open_http(request)
                send.assert_not_called()
                del os.environ["TRIMLIGHT_OFFLINE"]
                self.assertIs(safety.open_http(request), send.return_value)
                send.assert_called_once_with(request, timeout=20)
                os.environ["TRIMLIGHT_OFFLINE"] = "1"

    def test_credential_open_and_decode(self):
        path = MagicMock()
        stream = path.open.return_value.__enter__.return_value
        with patch.object(safety.json, "load") as decode:
            with self.assertRaises(safety.OfflineError):
                safety.read_credentials(path)
            path.open.assert_not_called()
            decode.assert_not_called()
            del os.environ["TRIMLIGHT_OFFLINE"]
            self.assertIs(safety.read_credentials(path), decode.return_value)
            path.open.assert_called_once_with("r")
            decode.assert_called_once_with(stream)

    def test_switch_between_open_and_decode(self):
        path = MagicMock()
        def enter():
            os.environ["TRIMLIGHT_OFFLINE"] = "1"
            return Mock()
        path.open.return_value.__enter__.side_effect = enter
        del os.environ["TRIMLIGHT_OFFLINE"]
        with patch.object(safety.json, "load") as decode:
            with self.assertRaises(safety.OfflineError):
                safety.read_credentials(path)
            decode.assert_not_called()
            path.open.return_value.__exit__.assert_called_once()

    def test_process_dispatch(self):
        args = ["mock-program", "mock-action"]
        with patch.object(safety.subprocess, "run") as run:
            with self.assertRaises(safety.OfflineError):
                safety.run_controller(args, timeout=30)
            run.assert_not_called()
            del os.environ["TRIMLIGHT_OFFLINE"]
            result = safety.run_controller(args, capture_output=True, text=True, timeout=45)
            self.assertIs(result, run.return_value)
            run.assert_called_once_with(args, capture_output=True, text=True, timeout=45)

    def test_flask_authorization(self):
        jsonify = Mock()
        del os.environ["TRIMLIGHT_OFFLINE"]
        self.assertIsNone(safety.offline_response(jsonify))
        jsonify.assert_not_called()
        os.environ["TRIMLIGHT_OFFLINE"] = "1"
        self.assertEqual(safety.offline_response(jsonify), (jsonify.return_value, 503))
        jsonify.assert_called_once_with({"error": "Live Trimlight access disabled"})


class SourceTests(unittest.TestCase):
    def test_entry_points_and_boundaries(self):
        counts = Counter()
        for name in ("trimlight.py", "trimlight-details.py", "trimlight-cli.py",
                     "trimlight-web/app.py", "trimlight_safety.py"):
            tree = ast.parse((Path(__file__).parent / name).read_text())
            parents = {child: parent for parent in ast.walk(tree)
                       for child in ast.iter_child_nodes(parent)}
            if name.endswith("app.py"):
                startup = next(node for node in tree.body if isinstance(node, ast.Try))
                self.assertEqual(ast.unparse(startup.body[-2]), "simulation = offline()")
                branch = startup.body[-1]
                self.assertEqual(ast.unparse(branch.test), "simulation")
                self.assertEqual(ast.unparse(branch.body[0]),
                                 "from trimlight_offline import create_dashboard")
                self.assertEqual(ast.unparse(branch.orelse[0]), "require_live()")
                self.assertFalse(startup.handlers)
                self.assertEqual(ast.unparse(tree.body[-2]),
                                 "app = create_dashboard() if simulation else _live")
                for node in tree.body:
                    if isinstance(node, (ast.Assign, ast.With, ast.FunctionDef)):
                        self.assertLess(startup.lineno, node.lineno)
            elif name != "trimlight_safety.py":
                startup = next(node for node in tree.body if isinstance(node, ast.Expr)
                               and ast.unparse(node) == "require_live()")
                for node in tree.body:
                    if isinstance(node, (ast.Assign, ast.With, ast.FunctionDef)):
                        self.assertLess(startup.lineno, node.lineno)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and name == "trimlight-cli.py" and node.name in ("api_get", "api_post"):
                    self.assertEqual(ast.unparse(node.body[0]), "require_live()")
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id in ("load_live_cli", "open_http", "run_controller", "read_credentials"):
                        counts[node.func.id] += 1
                if isinstance(node, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == "credentials" for t in node.targets):
                    self.assertEqual(ast.unparse(node.value), "read_credentials(credentials_path)")
                    counts["credential decode"] += 1
                if not isinstance(node, ast.Attribute):
                    continue
                target = ast.unparse(node)
                if target not in ("urllib.request.urlopen", "credentials_path.open",
                                  "cli.api_get", "cli.api_post", "subprocess.run",
                                  "self._module.api_get", "self._module.api_post",
                                  "importlib.util.spec_from_file_location",
                                  "importlib.util.module_from_spec", "spec.loader.exec_module"):
                    continue
                call = parents[node]
                self.assertIsInstance(call, ast.Call)
                self.assertEqual(ast.unparse(call.func), "live_call")
                self.assertIs(call.args[0], node)
                counts[target] += 1
            if name.endswith("app.py"):
                hook = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                            and n.name == "block_offline_requests")
                self.assertEqual(ast.unparse(hook.decorator_list[0]), "_live.before_request")
                self.assertEqual(ast.unparse(hook.body[0].test), "simulation")
                self.assertIn("503", ast.unparse(hook.body[0].body[0]))
                self.assertEqual(ast.unparse(hook.body[1]), "return offline_response(jsonify)")
        self.assertEqual(counts, {
            "credential decode": 3, "read_credentials": 3, "open_http": 4,
            "urllib.request.urlopen": 1, "run_controller": 5, "subprocess.run": 1,
            "self._module.api_get": 1, "self._module.api_post": 1, "cli.api_get": 4, "cli.api_post": 11,
            "load_live_cli": 4, "importlib.util.spec_from_file_location": 1,
            "importlib.util.module_from_spec": 1, "spec.loader.exec_module": 1,
        })

    def test_simulator_has_no_transport_or_live_dependencies(self):
        source = Path(__file__).with_name("trimlight_simulator.py").read_text()
        for node in ast.walk(ast.parse(source)):
            self.assertNotIsInstance(node, ast.Import)
            if isinstance(node, ast.ImportFrom):
                self.assertIn(node.module, ("copy", "datetime"))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, ("open", "__import__", "exec", "eval"))
