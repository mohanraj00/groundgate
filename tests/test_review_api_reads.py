"""The review API reads only the objects that are new since its last request (#697).

The service keeps a ``ReviewCache``: the task and model text objects and each packet decided
again, each under its store key. The answer logs are read again for each request.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_review_http import CLOCK, EVERY, ISSUERS, KEY, make_store

from groundgate.review.api import Service
from groundgate.store import FolderStore

PACKETS = 100


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str]]]:
    """The call and the key of each object read of each ``FolderStore``."""
    seen: list[tuple[str, str]] = []
    for name in ("object_bytes", "get"):
        real = getattr(FolderStore, name)

        def spy(self: FolderStore, *args: Any, _real: Any = real, _name: str = name) -> Any:
            seen.append((_name, args[-1]))
            return _real(self, *args)

        monkeypatch.setattr(FolderStore, name, spy)
    yield seen


def listed(root: Path) -> set[str]:
    with FolderStore(root) as store:
        return set(store.object_keys()[0])


@pytest.fixture(scope="module")
def big(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[str]]:
    """A store with 100 packets, each with a review task and an audit task."""
    root = tmp_path_factory.mktemp("big") / "store"
    packets = [make_store(root, EVERY, f"doc-{i}")[0] for i in range(PACKETS)]
    return root, packets


def test_a_task_request_reads_no_object_after_the_first_request(
    big: tuple[Path, list[str]], reads: list[tuple[str, str]]
) -> None:
    root, _ = big
    service = Service(root, ISSUERS, clock=lambda: CLOCK, id_key=KEY)
    first = service.tasks("ana", "limit=100")
    assert len(reads) >= len(listed(root))  # the first request reads each object
    ids = [t["task"] for t in first["tasks"]]
    assert len(ids) == PACKETS
    del reads[:]
    assert service.task("ana", ids[0])["document"] == first["tasks"][0]["document"]
    assert reads == []
    service.document("ana", ids[-1])
    assert service.tasks("ana", "limit=100") == first
    assert reads == []
    # a new service reads each object again, and gives the same tasks
    assert (
        Service(root, ISSUERS, clock=lambda: CLOCK, id_key=KEY).tasks("ana", "limit=100") == first
    )
    assert len(reads) >= len(listed(root))
    assert len(service._cache.docs) == PACKETS


def test_a_new_packet_reads_only_its_new_objects(
    tmp_path: Path, reads: list[tuple[str, str]]
) -> None:
    """The listing reads each new object. The decision of the new packet gets its inputs, and
    the two packets share the text and the schema. The first packet is not decided again."""
    root = tmp_path / "store"
    first, _ = make_store(root, EVERY, "doc-1")
    service = Service(root, ISSUERS, clock=lambda: CLOCK, id_key=KEY)
    assert len(service.tasks("ana")["tasks"]) == 1
    before = listed(root)
    k, _ = make_store(root, EVERY, "doc-2")
    new = listed(root) - before
    del reads[:]
    assert len(service.tasks("ana")["tasks"]) == 2
    assert {key for call, key in reads if call == "object_bytes"} == new
    got = [key for call, key in reads if call == "get"]
    assert k in got and first not in got
    assert {name[0] for name in service._cache.docs} == {first, k}


def test_a_forgotten_packet_leaves_the_next_request(tmp_path: Path) -> None:
    root = tmp_path / "store"
    k, _ = make_store(root, EVERY, "doc-1")
    make_store(root, EVERY, "doc-2")
    service = Service(root, ISSUERS, clock=lambda: CLOCK, id_key=KEY)
    assert {t["document"] for t in service.tasks("ana")["tasks"]} == {"doc-1", "doc-2"}
    with FolderStore(root) as store:
        store.forget(k, "a test")
    assert {t["document"] for t in service.tasks("ana")["tasks"]} == {"doc-2"}
    assert any(line.startswith(f"packet {k}: ") for line in service.skipped())
    assert k not in service._cache.objects
    assert all(name[0] != k for name in service._cache.docs)
