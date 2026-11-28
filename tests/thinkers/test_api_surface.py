import yaml

from checky.board.model import subject
from checky.board.store import Board
from checky.runner.manifest import Thinker
from checky.thinkers.api_surface import ApiSurface
from tests.fixtures.build_fixture import JAVA, TEST
from tests.thinkers.test_test_map import FixtureSnapshots, run, shop_with_files

_SPEC = "docs/openapi.yaml"


class FixtureSpec(Thinker):
    id, type, level, frame = "stub.spec", "feeder", 0, "repo"
    produces = ("api.spec",)

    def run(self, ctx):
        head = ctx.snapshot_frames()[-1]
        spec = yaml.safe_load(ctx.read_file(_SPEC, head.commit))
        endpoints = [
            {"method": verb, "path": path, "operation_id": item["operationId"]}
            for path, verbs in spec["paths"].items()
            for verb, item in verbs.items()
        ]
        ctx.emit(ctx.note("api.spec", "Shop OpenAPI description.", [subject("file", _SPEC)],
                          {"path": _SPEC, "format": "openapi", "commit": head.commit, "endpoints": len(endpoints)},
                          locator={"commit": head.commit, "path": _SPEC, "start": 1},
                          valid_from=head.date, attachment={"endpoints": endpoints}))


def test_snapshot_routes_and_current_spec(shop_config, board, tmp_path):
    thinkers = (FixtureSnapshots(), FixtureSpec(), ApiSurface())
    runner = run(shop_config, board, *thinkers)
    earlier, later = runner.frames[1:3]
    for frame, count in ((earlier, 2), (later, 3)):
        note, = board.notes("api.surface", frames=[frame.key])
        endpoints = board.attachment(note)["endpoints"]
        annotations = [e for e in endpoints if e["source"] == "annotation"]
        assert len(annotations) == count
        assert {e["path"] for e in annotations} == {"/api/orders", "/api/orders/{id}"}
        assert note.payload["by_module"]["orders"] == count
        assert [(e["path"], e["method"], e["file"]) for e in endpoints] == sorted(
            (e["path"], e["method"], e["file"]) for e in endpoints
        )
        if frame == later:
            assert note.payload["by_source"] == {"annotation": 3, "spec": 2}
            assert {e["handler"] for e in endpoints if e["source"] == "spec"} == {"getOrder", "createOrder"}
            assert next(e for e in annotations if e["method"] == "DELETE")["handler"] == "cancelOrder"
        else:
            assert note.payload["by_source"] == {"annotation": 2}
        for e in annotations:
            line = runner.git.read_text(frame.commit, e["file"]).splitlines()[e["line"] - 1]
            assert f"@{e['method'].title()}Mapping" in line
    runner.git.close()

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(shop_config, replay, *thinkers)
        assert [n.id for n in board.notes("api.surface")] == [n.id for n in replay.notes("api.surface")]
    finally:
        replay.close()


def test_annotation_syntax_and_production_scope(shop_config, board, tmp_path):
    path = f"{JAVA}/orders/web/Extra.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {
        path: """
            // @GetMapping("/made-up")
            @RequestMapping(path = {"/api", "/v2"})
            class SpringRoutes {
                @RequestMapping(
                    value = {"/items" + "/{id}", ITEM_PATH + "/latest"},
                    method = {RequestMethod.GET, RequestMethod.PATCH})
                public void byId() {}
                @PutMapping(path = "/")
                public void update() {}
                @DeleteMapping
                public void remove() {}
                @PostMapping
                public void add() {}
                @GetMapping(path = {"/hello", "/colon:colon"})
                public void list() {}
            }

            @jakarta.ws.rs.Path("/inventory")
            class InventoryRoutes {
                @Path("{id : .+}")
                @HEAD
                public void exists() {}
                @GET
                public void root() {}
            }

            @RequestMapping(PREFIX)
            class DynamicPrefix {
                @GetMapping("/fixed")
                void fixed() {}
            }
        """,
        f"{TEST}/orders/FakeResource.java": 'class FakeResource { @GetMapping("/test") void fake() {} }\n',
        f"{JAVA}/orders/web/Bare.java": "class Bare {\n @GetMapping\n void root() {}\n}\n",
    })
    runner = run(cfg, board, FixtureSnapshots(), ApiSurface())
    note, = board.notes("api.surface", frames=[runner.frames[2].key])
    endpoints = board.attachment(note)["endpoints"]
    actual = {(e["method"], e["path"], e.get("unresolved_path", False)) for e in endpoints if e["file"] == path}
    expected = {
        ("GET", "/inventory", False), ("HEAD", "/inventory/{id : .+}", False),
        ("GET", 'PREFIX + "/fixed"', True),
    }
    for prefix in ("/api", "/v2"):
        expected.update({
            ("DELETE", prefix, False), ("POST", prefix, False), ("PUT", prefix + "/", False),
            ("GET", prefix + "/hello", False), ("GET", prefix + "/colon:colon", False),
        })
        for verb in ("GET", "PATCH"):
            expected.add((verb, prefix + "/items/{id}", False))
            expected.add((verb, f'"{prefix}" + ITEM_PATH + "/latest"', True))
    assert actual == expected
    assert any(e["file"].endswith("/Bare.java") and e["path"] == "/" for e in endpoints)
    assert not any(e["path"] == "/test" for e in endpoints)
