from types import SimpleNamespace
from uuid import uuid4
import json
import pytest
import requests
from shared.office_notice_push import apple_endpoint,AppleNoticePush,NoRedirectSession
from shared.office_notice_delivery import neutral_payload,Outcome


@pytest.mark.parametrize('url',['http://web.push.apple.com/id','https://web.push.apple.com.evil/id',
    'https://user@web.push.apple.com/id','https://web.push.apple.com:443/id','https://web.push.apple.com/',
    'https://web.push.apple.com/id?q=x','https://web.push.apple.com/id#x','https://127.0.0.1/id','https://web.push.apple.com/id\n'])
def test_only_fixed_apple_host(url):assert not apple_endpoint(url)


def test_no_redirect_or_environment_proxy(monkeypatch):
    calls=[]
    def post(self,url,*a,**kw):calls.append(kw);assert self.trust_env is False;return SimpleNamespace(status_code=302)
    monkeypatch.setattr(requests.Session,'post',post)
    with NoRedirectSession() as session:session.post('https://web.push.apple.com/id',allow_redirects=True)
    assert calls==[{'allow_redirects':False}]


@pytest.mark.asyncio
@pytest.mark.parametrize('status,outcome',[(201,'accepted'),(410,'gone'),(404,'gone'),(429,'rate_limited'),(302,'unknown'),(503,'unknown')])
async def test_scoped_transport_status_without_content_logs(monkeypatch,status,outcome,caplog):
    for name in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED','VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED'):
        monkeypatch.setenv(name,'1')
    calls=[];payload=neutral_payload(str(uuid4()))
    def send(**kw):
        calls.append(kw)
        assert json.loads(kw['data'])==payload
        assert kw['timeout']==10 and kw['verbose'] is False and kw['ttl']==300
        assert kw['requests_session'].trust_env is False
        return SimpleNamespace(status_code=status)
    transport=AppleNoticePush('SYNTHETIC_NOT_A_KEY','mailto:synthetic@example.invalid',send=send)
    result=await transport.send({'endpoint':'https://web.push.apple.com/SYNTHETIC','keys':{}},payload)
    assert result.outcome.value==outcome and len(calls)==1
    assert 'SYNTHETIC_NOT_A_KEY' not in caplog.text and 'web.push.apple.com' not in caplog.text


@pytest.mark.asyncio
async def test_no_implicit_activation_or_foreign_payload(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED',raising=False)
    transport=AppleNoticePush('SYNTHETIC_NOT_A_KEY','mailto:synthetic@example.invalid',send=lambda **kw:pytest.fail('network'))
    assert (await transport.send({},{})).outcome is Outcome.NOT_SENT
