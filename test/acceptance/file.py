#! /usr/bin/env python3

import os
import sys
from aas_test_engines import file
import time

script_dir = os.path.dirname(os.path.realpath(__file__))
fixtures_dir = os.path.join(script_dir, "..", "fixtures")


def is_blacklisted(blacklist, path: str):
    return any(i in path for i in blacklist)


def _count(path_in: str, ok: bool, stats: dict):
    if ok:
        if "Expected" in path_in:
            stats["valid, accepted"] += 1
        else:
            print("invalid, accepted:", path_in)
            stats["invalid, accepted"] += 1
    else:
        if "Expected" in path_in:
            print("valid, rejected:", path_in)
            stats["valid, rejected"] += 1
        else:
            stats["invalid, rejected"] += 1


def _report(stats: dict):
    for key, value in stats.items():
        print(key, value)
    if stats["valid, accepted"] == 0:
        raise RuntimeError("No test data found")
    if stats["valid, rejected"] or stats["invalid, accepted"]:
        raise RuntimeError("Acceptance test failed")


def _new_stats():
    return {"valid, accepted": 0, "invalid, rejected": 0, "valid, rejected": 0, "invalid, accepted": 0, "skipped": 0}


# V3.0: aas-core3.0-testgen, every file is an Environment


BLACKLIST_V3_0 = [
    "Double/lowest.",
    "Double/max.",
    "Float/largest_normal.",
    "lastUpdate/date_time_without_zone",
    "lastUpdate/date_time_with_offset",
]


def run_v3_0(dirname: str, check):
    print(f"Testing {dirname} for version 3.0, this might take a few minutes...")
    stats = _new_stats()
    root_dir = os.path.join(fixtures_dir, "aas-core3.0-testgen", "test_data", dirname, "ContainedInEnvironment")
    for root, dirs, files in os.walk(root_dir, topdown=False):
        for name in files:
            path_in = os.path.join(root, name)
            if is_blacklisted(BLACKLIST_V3_0, path_in):
                stats["skipped"] += 1
                continue
            with open(path_in) as f:
                result = check(f, version="3.0")
            _count(path_in, result.ok(), stats)
    _report(stats)


# V3.1: aas-core-testdatagen, every file holds a single instance of the class named in its path

# Same limitation as for V3.0: values at the very boundary of xs:double / xs:float
BLACKLIST_V3_1 = [
    "Double_lowest.",
    "Double_max.",
    "Float_largest_normal.",
]

# Class names of the test data which are named differently in the Test Engines
CLASS_NAMES_V3_1 = {
    "LangStringNameType": "MultiLanguageNameType",
    "LangStringTextType": "MultiLanguageTextType",
    "LangStringDefinitionTypeIec61360": "DefinitionTypeIec61360",
    "LangStringPreferredNameTypeIec61360": "PreferredNameTypeIec61360",
    "LangStringShortNameTypeIec61360": "ShortNameTypeIec61360",
}

# Classes which are not part of an environment and hence not checked by the Test Engines
NOT_SUPPORTED_V3_1 = {"EventPayload"}


def run_v3_1(dirname: str, check):
    print(f"Testing {dirname} for version 3.1, this might take a few minutes...")
    stats = _new_stats()
    root_dir = os.path.join(
        fixtures_dir, "aas-core-testdatagen", "dev", "test_data", "test_generation", "v3_1", dirname
    )
    classes = set(os.listdir(os.path.join(root_dir, "Expected")))
    for root, dirs, files in os.walk(root_dir, topdown=False):
        for name in files:
            path_in = os.path.join(root, name)
            parts = os.path.relpath(path_in, root_dir).split(os.sep)
            class_name = next(i for i in parts if i in classes)
            # XML test data uses lowerCamelCase directory names
            class_name = class_name[0].upper() + class_name[1:]
            if is_blacklisted(BLACKLIST_V3_1, path_in) or class_name in NOT_SUPPORTED_V3_1:
                stats["skipped"] += 1
                continue
            model_type = CLASS_NAMES_V3_1.get(class_name, class_name)
            with open(path_in, encoding="utf-8") as f:
                result = check(f, version="3.1", model_type=model_type)
            _count(path_in, result.ok(), stats)
    _report(stats)


if __name__ == "__main__":
    versions = sys.argv[1:] or ["3.0", "3.1"]
    print("Running file acceptance tests")
    start = time.time()
    if "3.0" in versions:
        run_v3_0("Json", file.check_json_file)
        run_v3_0("Xml", file.check_xml_file)
        print(f"Testing AASX...")
        aasx_file = os.path.join(script_dir, "..", "..", "bin/check_servers/test_data/TestDataWithThumbnail.aasx")
        with open(aasx_file, "rb") as f:
            result = file.check_aasx_file(f, version="3.0")
        if not result.ok():
            result.dump()
            raise RuntimeError("Acceptance test failed for TestDataWithThumbnail.aasx")
    if "3.1" in versions:
        run_v3_1("Json", file.check_json_file)
        run_v3_1("Xml", file.check_xml_file)
    stop = time.time()
    print(f"Elapsed time: {stop - start:.1f}s")
