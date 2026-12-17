"""
End-to-end tests of the 3.1 API suites against a small in-process server.

The server knows exactly one AAS with one submodel and has no list endpoints
(GET /shells and GET /submodels answer 404), like a server that only serves known ids.
"""

from unittest import TestCase
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import List, Optional
import base64
import binascii
import json

from aas_test_engines import api, config, http
from aas_test_engines.exception import AasTestToolsException

AAS_ID = "urn:example:aas:1"
SUBMODEL_ID = "urn:example:submodel:1"
ASSET_ID = "urn:example:asset:1"
PREFIX = "https://admin-shell.io/aas/API/3/1/"

SHELL = {
    "modelType": "AssetAdministrationShell",
    "id": AAS_ID,
    "idShort": "aas1",
    "assetInformation": {"assetKind": "Instance", "globalAssetId": ASSET_ID},
    "submodels": [{"type": "ModelReference", "keys": [{"type": "Submodel", "value": SUBMODEL_ID}]}],
}
SHELL_REFERENCE = {"type": "ModelReference", "keys": [{"type": "AssetAdministrationShell", "value": AAS_ID}]}
ERROR = {"messages": [{"messageType": "Error", "text": "error"}]}


def _decode_id(segment: str) -> Optional[str]:
    try:
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


class _Handler(BaseHTTPRequestHandler):
    requests: List[str] = []

    def log_message(self, *args):
        pass

    def _send(self, status: int, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _limit_ok(self, query: str) -> bool:
        for part in query.split("&"):
            if part.startswith("limit="):
                value = part[len("limit=") :]
                return value.isdigit() and int(value) > 0
        return True

    def do_GET(self):
        path, _, query = self.path.partition("?")
        _Handler.requests.append(f"GET {path}")
        parts = path.strip("/").split("/")
        if path == "/description":
            return self._send(200, {"profiles": [PREFIX + "DiscoveryServiceSpecification/SSP-002"]})
        if parts[0] in ("shells", "lookup") and len(parts) >= 2:
            id_segment = parts[2] if parts[0] == "lookup" else parts[1]
            aas_id = _decode_id(id_segment)
            if aas_id is None:
                return self._send(400, ERROR)
            if aas_id != AAS_ID:
                return self._send(404, ERROR)
            if parts[0] == "lookup":
                return self._send(200, [{"name": "globalAssetId", "value": ASSET_ID}])
            rest = parts[2:]
            if rest == []:
                return self._send(200, SHELL)
            if rest == ["$reference"]:
                return self._send(200, SHELL_REFERENCE)
            if rest == ["asset-information"]:
                return self._send(200, SHELL["assetInformation"])
        return self._send(404, ERROR)

    def do_POST(self):
        path, _, query = self.path.partition("?")
        _Handler.requests.append(f"POST {path}")
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length) or b"null")
        if path != "/lookup/shellsByAssetLink":
            return self._send(404, ERROR)
        if not self._limit_ok(query):
            return self._send(400, ERROR)
        if not isinstance(body, list) or any(
            not isinstance(i, dict) or "name" not in i or "value" not in i for i in body
        ):
            return self._send(400, ERROR)
        found = any(i["name"] == "globalAssetId" and i["value"] == ASSET_ID for i in body)
        return self._send(200, {"paging_metadata": {}, "result": [AAS_ID] if found else []})


class ApiV31Test(TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.host = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.requests = []

    def run_suite(self, suite: str, filter: Optional[str] = None, **start_ids):
        conf = config.CheckApiConfig(
            suite=PREFIX + suite,
            version="3.1",
            filter=config.TestCaseFilter(filter) if filter else None,
            **start_ids,
        )
        return api.execute_tests(http.HttpClient(self.host), conf)

    def test_discovery(self):
        result, mat = self.run_suite("DiscoveryServiceSpecification/SSP-002", aas_id=AAS_ID, asset_id=ASSET_ID)
        result.dump()
        self.assertTrue(result.ok())
        self.assertEqual(mat.invalid_accepted, 0)
        self.assertEqual(mat.valid_rejected, 0)
        self.assertGreater(mat.invalid_rejected, 0)
        self.assertGreater(mat.valid_accepted, 0)

    def test_discovery_finds_aas_id_without_aas_id(self):
        result, mat = self.run_suite("DiscoveryServiceSpecification/SSP-002", asset_id=ASSET_ID)
        self.assertTrue(result.ok())

    def test_discovery_requires_asset_id(self):
        result, mat = self.run_suite("DiscoveryServiceSpecification/SSP-002")
        self.assertFalse(result.ok())
        self.assertFalse(any(i.startswith("POST") for i in _Handler.requests))

    def test_aas_repo_with_start_ids_skips_list(self):
        result, mat = self.run_suite(
            "AssetAdministrationShellRepositoryServiceSpecification/SSP-002",
            filter="GetAssetAdministrationShellById*:GetAssetInformation",
            aas_id=AAS_ID,
            submodel_id=SUBMODEL_ID,
        )
        result.dump()
        self.assertTrue(result.ok())
        self.assertNotIn("GET /shells", _Handler.requests)
        self.assertIn(f"GET /shells/{base64.urlsafe_b64encode(AAS_ID.encode()).decode().strip('=')}", _Handler.requests)

    def test_aas_repo_without_start_ids_uses_list(self):
        result, mat = self.run_suite(
            "AssetAdministrationShellRepositoryServiceSpecification/SSP-002",
            filter="GetAssetAdministrationShellById",
        )
        self.assertFalse(result.ok())
        self.assertIn("GET /shells", _Handler.requests)

    def test_start_ids_require_v3_1(self):
        conf = config.CheckApiConfig(
            suite="https://admin-shell.io/aas/API/3/0/AssetAdministrationShellRepositoryServiceSpecification/SSP-002",
            version="3.0",
            aas_id=AAS_ID,
        )
        with self.assertRaises(AasTestToolsException):
            api.execute_tests(http.HttpClient(self.host), conf)
