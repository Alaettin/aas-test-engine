"""
Discovery Service, read profile (SSP-002), new in this fork.

The IDTA engine ships no discovery suite for the public. The operations follow
IDTA-01002 v3.1.2, DiscoveryServiceSpecification/V3.1_SSP-002.yaml.
"""

from typing import List, Optional
from dataclasses import dataclass
from aas_test_engines.reflect import reflect
from aas_test_engines.http import HttpClient, Request
from aas_test_engines.result import abort, AasTestResult, Level
from aas_test_engines.test_cases.v3_1.model import SpecificAssetId
from .shared import (
    ApiTestSuite,
    PagedResult,
    PaginationTests,
    ErrorResult,
    Base64String,
    invoke_and_decode,
    r_error_result,
    _assert,
)

# An asset id no server should know, used to check the empty result
_UNKNOWN_ASSET_ID = "urn:aas-test-engine:unknown-asset-0b7f3c1e"
_UNKNOWN_AAS_ID = "urn:aas-test-engine:unknown-aas-0b7f3c1e"


@dataclass
class SearchAasIdsResponse(PagedResult):
    result: List[str]


r_search_aas_ids, _ = reflect(SearchAasIdsResponse, globals(), locals())
r_asset_links, _ = reflect(List[SpecificAssetId], globals(), locals())


def _asset_links(global_asset_id: str) -> List[dict]:
    return [{"name": "globalAssetId", "value": global_asset_id}]


def search_aas_ids(
    client: HttpClient,
    asset_links: List[dict],
    limit: Optional[int] = None,
    cursor: Optional[str] = None,
    return_type=r_search_aas_ids,
    expected_status=frozenset({200}),
):
    request = Request(
        path="/lookup/shellsByAssetLink",
        method="post",
        body=asset_links,
        query_parameters={"limit": limit, "cursor": cursor},
    )
    return invoke_and_decode(client, request, return_type, expected_status)


def _require_asset_id(suite: ApiTestSuite) -> str:
    if suite.start_ids.asset_id is None:
        abort(
            AasTestResult(
                "Discovery needs a known asset, pass --asset-id (globalAssetId)",
                Level.ERROR,
            )
        )
    return suite.start_ids.asset_id


class SearchAasIdsByAssetLinkTestSuite(PaginationTests, ApiTestSuite):
    operation = "SearchAllAssetAdministrationShellIdsByAssetLink"

    def setup(self):
        self.asset_id = _require_asset_id(self)
        result = search_aas_ids(self.client, _asset_links(self.asset_id), limit=1)
        self.cursor = result.paging_metadata.cursor

    def invoke_success(self, limit: Optional[int] = None, cursor: Optional[str] = None) -> SearchAasIdsResponse:
        return search_aas_ids(self.client, _asset_links(self.asset_id), limit, cursor)

    def invoke_error(self, limit: Optional[int] = None, cursor: Optional[str] = None) -> ErrorResult:
        return search_aas_ids(self.client, _asset_links(self.asset_id), limit, cursor, r_error_result, range(400, 500))

    def test_find_by_global_asset_id(self):
        """
        Find the AAS by its globalAssetId
        """
        result = self.invoke_success()
        _assert(len(result.result) > 0, "Returns at least one AAS id")
        if self.start_ids.aas_id is not None:
            _assert(self.start_ids.aas_id in result.result, f"Contains {self.start_ids.aas_id}")

    def test_unknown_asset(self):
        """
        Search for an unknown asset
        """
        result = search_aas_ids(self.client, _asset_links(_UNKNOWN_ASSET_ID))
        _assert(len(result.result) == 0, "Result is empty")

    def test_asset_link_without_value(self):
        """
        Reject an asset link without value
        """
        search_aas_ids(
            self.client,
            [{"name": "globalAssetId"}],
            return_type=r_error_result,
            expected_status=range(400, 500),
        )


class GetAllAssetLinksByIdTestSuite(ApiTestSuite):
    operation = "GetAllAssetLinksById"

    def setup(self):
        if self.start_ids.aas_id is not None:
            self.valid_id = self.start_ids.aas_id
        else:
            asset_id = _require_asset_id(self)
            result = search_aas_ids(self.client, _asset_links(asset_id), limit=1)
            if not result.result:
                abort(f"No AAS found for asset {asset_id}, pass --aas-id")
            self.valid_id = result.result[0]
        self.valid_arguments["aas_id"] = Base64String(self.valid_id)

    def invoke_success(self, aas_id: Base64String) -> List[SpecificAssetId]:
        request = Request(path=f"/lookup/shells/{aas_id}")
        return invoke_and_decode(self.client, request, r_asset_links, {200})

    def invoke_error(self, aas_id: Base64String) -> ErrorResult:
        request = Request(path=f"/lookup/shells/{aas_id}")
        return invoke_and_decode(self.client, request, r_error_result, range(400, 500))

    def test_get(self):
        """
        Fetch the asset links of the AAS
        """
        links = self.invoke_success(Base64String(self.valid_id))
        _assert(len(links) > 0, "Returns at least one asset link")
        if self.start_ids.asset_id is not None:
            _assert(
                any(i.value.raw_value == self.start_ids.asset_id for i in links),
                f"Contains {self.start_ids.asset_id}",
                Level.WARNING,
            )

    def test_unknown_aas(self):
        """
        Fetch the asset links of an unknown AAS
        """
        request = Request(path=f"/lookup/shells/{Base64String(_UNKNOWN_AAS_ID)}")
        invoke_and_decode(self.client, request, r_error_result, {404})
