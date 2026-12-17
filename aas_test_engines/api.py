from typing import Dict, List, Tuple
from aas_test_engines.test_cases.v3_0 import api as v3_0
from aas_test_engines.test_cases.v3_1 import api as v3_1
from fences.core.util import ConfusionMatrix
from .result import AasTestResult
from .exception import AasTestToolsException
from .config import CheckApiConfig
from .http import HttpClient

_DEFAULT_VERSION = "3.1"

_versions = {
    "3.0": v3_0,
    "3.1": v3_1,
}


def supported_versions() -> Dict[str, List[str]]:
    return {version: module.available_suites.keys() for version, module in _versions.items()}


def latest_version():
    return _DEFAULT_VERSION


def execute_tests(client: HttpClient, conf: CheckApiConfig) -> Tuple[AasTestResult, ConfusionMatrix]:
    version = conf.version or _DEFAULT_VERSION
    try:
        module = _versions[version]
    except KeyError:
        raise AasTestToolsException(f"Unknown version {version}, must be one of {list(_versions)}")
    if version == "3.0" and conf.has_start_ids():
        raise AasTestToolsException("Start IDs (aas_id, submodel_id, asset_id) require version 3.1")
    return module.execute_tests(client, conf)
