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
PROPERTY = {"modelType": "Property", "idShort": "prop1", "valueType": "xs:string", "value": "x"}
SUBMODEL = {"modelType": "Submodel", "id": SUBMODEL_ID, "idShort": "sm1", "submodelElements": [PROPERTY]}
SHELL_REFERENCE = {"type": "ModelReference", "keys": [{"type": "AssetAdministrationShell", "value": AAS_ID}]}
ERROR = {"messages": [{"messageType": "Error", "text": "error"}]}


def _decode_id(segment: str) -> Optional[str]:
    try:
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


def _b64(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().strip("=")


class _Handler(BaseHTTPRequestHandler):
    requests: List[str] = []
    headers_seen: List[dict] = []

    def log_message(self, *args):
        pass

    def _send(self, status: int, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, status: int, content_type: str, text: str):
        data = text.encode()
        self.send_response(status)
        self.send_header("content-type", content_type)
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
        _Handler.headers_seen.append(dict(self.headers))
        parts = path.strip("/").split("/")
        if path == "/serialization":
            if self.headers.get("Accept") != "application/json":
                return self._send_text(200, "application/xml", "<environment/>")
            return self._send(200, {"assetAdministrationShells": [SHELL], "submodels": [SUBMODEL]})
        if parts[0] == "submodels" and len(parts) >= 2:
            if _decode_id(parts[1]) != SUBMODEL_ID:
                return self._send(404, ERROR)
            rest = parts[2:]
            if rest == []:
                return self._send(200, SUBMODEL)
            if rest == ["submodel-elements", "prop1"]:
                return self._send(200, PROPERTY)
            # no GET .../submodel-elements: a server without the list operation
            return self._send(404, ERROR)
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
        _Handler.headers_seen = []

    def run_suite(
        self, suite: str, filter: Optional[str] = None, client: Optional[http.HttpClient] = None, **start_ids
    ):
        conf = config.CheckApiConfig(
            suite=PREFIX + suite,
            version="3.1",
            filter=config.TestCaseFilter(filter) if filter else None,
            **start_ids,
        )
        return api.execute_tests(client or http.HttpClient(self.host), conf)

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

    def test_element_by_path_without_element_list(self):
        self.run_suite(
            "SubmodelRepositoryServiceSpecification/SSP-002",
            filter="GetSubmodelElementByPath",
            submodel_id=SUBMODEL_ID,
        )
        self.assertIn(f"GET /submodels/{_b64(SUBMODEL_ID)}/submodel-elements/prop1", _Handler.requests)
        self.assertNotIn(f"GET /submodels/{_b64(SUBMODEL_ID)}/submodel-elements", _Handler.requests)

    def test_serialization_asks_for_json(self):
        result, mat = self.run_suite(
            "AssetAdministrationShellRepositoryServiceSpecification/SSP-002",
            filter="GenerateSerializationByIds",
            aas_id=AAS_ID,
            submodel_id=SUBMODEL_ID,
        )
        result.dump()
        self.assertIn("GET /serialization", _Handler.requests)
        self.assertNotIn("Cannot decode as JSON", json.dumps(result.to_dict()))

    def test_additional_headers_are_sent(self):
        client = http.HttpClient(self.host, additional_headers={"X-Test-Header": "42"})
        self.run_suite("DiscoveryServiceSpecification/SSP-002", filter="GetSelfDescription", client=client)
        self.assertTrue(_Handler.headers_seen)
        self.assertTrue(all(h.get("X-Test-Header") == "42" for h in _Handler.headers_seen))
