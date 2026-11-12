"""호환 계층의 미확정 오류는 pickle·copy로 같은 형과 같은 필드로 되살아나야 한다(multiprocessing 작업자가 낼 수 있다)."""

import copy
import multiprocessing
import pickle

import pytest

from docparse._gap import CompatGapAttributeError, CompatGapError

GAP_ARGUMENTS = ("docparse.Example.field", "필드 형", "계약 JSON")


def raise_gap(error_type: type[CompatGapError]) -> None:
    raise error_type(*GAP_ARGUMENTS)


def same_gap(restored: BaseException, original: CompatGapError) -> bool:
    return (
        type(restored) is type(original)
        and str(restored) == str(original)
        and (restored.contract_name, restored.unknown, restored.needed) == GAP_ARGUMENTS  # type: ignore[attr-defined]
    )


@pytest.mark.parametrize("error_type", [CompatGapError, CompatGapAttributeError])
def test_gap_error_survives_pickle_round_trip(error_type: type[CompatGapError]) -> None:
    original = error_type(*GAP_ARGUMENTS)

    assert same_gap(pickle.loads(pickle.dumps(original)), original)


@pytest.mark.parametrize("error_type", [CompatGapError, CompatGapAttributeError])
def test_gap_error_survives_copy(error_type: type[CompatGapError]) -> None:
    original = error_type(*GAP_ARGUMENTS)

    assert same_gap(copy.copy(original), original)


@pytest.mark.parametrize("error_type", [CompatGapError, CompatGapAttributeError])
def test_gap_error_survives_deepcopy(error_type: type[CompatGapError]) -> None:
    original = error_type(*GAP_ARGUMENTS)

    assert same_gap(copy.deepcopy(original), original)


@pytest.mark.parametrize("error_type", [CompatGapError, CompatGapAttributeError])
def test_gap_error_raised_in_spawn_worker_reaches_parent(error_type: type[CompatGapError]) -> None:
    with multiprocessing.get_context("spawn").Pool(1) as pool:
        pending = pool.apply_async(raise_gap, (error_type,))
        with pytest.raises(error_type) as raised:
            # 오류를 되살리지 못하면 부모의 결과 수신 스레드가 죽어 get이 끝나지 않으므로 시한을 둔다.
            pending.get(timeout=60)

    assert same_gap(raised.value, error_type(*GAP_ARGUMENTS))
