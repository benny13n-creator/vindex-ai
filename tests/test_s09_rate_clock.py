import time
import pytest
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from tests.s09_rate_clock import RateClock,install


def test_same_sixty_per_hour_limit_rejects_then_waits_without_wall_clock_change(tmp_path,monkeypatch):
    import limits.storage.memory as memory
    path=tmp_path/'clock';path.write_text('0')
    clock=RateClock(path);monkeypatch.setattr(memory,'time',clock)
    limiter=FixedWindowRateLimiter(MemoryStorage());rule=parse('60/hour')
    before=time.time()
    assert all(limiter.hit(rule,'synthetic-owner') for _ in range(60))
    assert not limiter.hit(rule,'synthetic-owner')
    assert not limiter.hit(rule,'synthetic-owner')  # no reset, quota weakening or per-request identity rotation
    path.write_text('3601')
    assert limiter.hit(rule,'synthetic-owner')
    assert abs(time.time()-before)<10
    from shared.rate import _DEFAULT_LIMITS
    assert _DEFAULT_LIMITS==['60/hour']


def test_clock_cannot_install_in_an_unapproved_process(tmp_path,monkeypatch):
    monkeypatch.delenv('R13_CI_LAB',raising=False)
    with pytest.raises(AssertionError):install(tmp_path/'clock')


@pytest.mark.parametrize('value',['-1','604801','nan','unparseable'])
def test_clock_rejects_invalid_offsets(tmp_path,value):
    path=tmp_path/'clock';path.write_text(value)
    with pytest.raises(ValueError):RateClock(path).time()
