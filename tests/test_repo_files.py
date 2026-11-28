"""The repo files in config/repos: layouts that only some snapshots have."""

from __future__ import annotations

from pathlib import Path

from checky.config import load_repo
from checky.thinkers.resolve_imports import TypeScriptResolver

REPOS = Path(__file__).resolve().parents[1] / "config" / "repos"


def test_kafka_share_folder_has_a_module():
    cfg = load_repo(str(REPOS / "kafka.yaml"))
    # the Gradle project "share" existed from August 2024 to January 2025
    assert cfg.module_of("share/src/main/java/org/apache/kafka/server/share/CachedSharePartition.java")[0] == "share"
    assert cfg.module_of("share-coordinator/src/main/java/org/apache/kafka/coordinator/share/ShareCoordinator.java")[0] \
        == "share-coordinator"


def test_artemis_light_snapshots_start_after_the_package_rename():
    cfg = load_repo(str(REPOS / "artemis.yaml"))
    # before October 2024 the server sits under de/tum/in/www1/artemis, which no module pattern covers
    assert cfg.module_of("src/main/java/de/tum/in/www1/artemis/service/CourseService.java")[0] is None
    assert cfg.quarterly_since >= "2024-10-01"


def test_artemis_test_alias_resolves_spec_helpers_as_heuristic():
    cfg = load_repo(str(REPOS / "artemis.yaml"))
    spec = "src/main/webapp/app/account/activate/activate.component.spec.ts"
    helper = "src/test/javascript/spec/helpers/mocks/activated-route/mock-activated-route.ts"
    files = {path: {"language": "typescript", "imports": []} for path in (spec, helper)}
    # the paths of the root tsconfig of Artemis: no test/* among them
    options = {"paths": {"app/*": ["./src/main/webapp/app/*"], "src/*": ["./src/*"]}}
    resolver = TypeScriptResolver(files, set(files), cfg.typescript, options)
    assert resolver.lookup(spec, "test/helpers/mocks/activated-route/mock-activated-route") == ("resolved", helper, True)
    without = TypeScriptResolver(files, set(files), {**cfg.typescript, "aliases": {}}, options)
    assert without.lookup(spec, "test/helpers/mocks/activated-route/mock-activated-route") == ("external", "", False)
