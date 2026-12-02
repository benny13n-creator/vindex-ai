"""Independent XML oracle for actual C/E/K browser downloads, not generated fixtures."""
import hashlib,json,os,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import pytest

@pytest.mark.parametrize('kind',['client','expert','court'])
def test_beni_flow_export_preserves_selected_revision_and_both_edits(kind):
    e=Path(os.environ['VX_S15_EVIDENCE'])
    index=json.loads((e/'FLOW-PROOF-INDEX.json').read_text())
    folder=e/index[kind];assert folder.is_relative_to(e)
    expected=(folder/('s15-'+kind+'.expected.txt')).read_text(encoding='utf-8')
    proof=json.loads((folder/'final-readback.json').read_text(encoding='utf-8'))
    before=json.loads((folder/'closed-browser-projection.json').read_text(encoding='utf-8'))
    connected=json.loads((folder/'beni-connected-proof.json').read_text(encoding='utf-8'))
    assert before['browser_closed_before_event'] and before['after']['business_tasks']==before['before']['business_tasks']+1
    assert connected['question_id'] in {r['id'] for r in before['after']['items']}
    row=proof['selected'];assert row['rev']==3 and row['tekst']==expected and len(row['revisions'])==3
    assert row['revisions'][-1]['tekst']==proof['stale']['tekst']==expected
    assert 'S15 ADVOKAT: prva izmena; tačno.' in expected and 'S15 ADVOKAT: druga izmena — pitanje?' in expected
    assert row['preparation_rule']['id']==proof['rule']['id'] and row['preparation_rule']['version']==proof['rule']['version']
    path=folder/('s15-'+kind+'.docx')
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        xml=archive.read('word/document.xml')
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'};tree=ET.fromstring(xml)
    paragraphs=[''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in tree.findall('./w:body/w:p',ns)]
    assert paragraphs[-len(expected.split('\n')):]==expected.split('\n')
    (folder/'docx-verification.json').write_text(json.dumps({'zip_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'xml_sha256':hashlib.sha256(xml).hexdigest(),'expected_text_sha256':hashlib.sha256(expected.encode()).hexdigest(),'revision':3,'exact_paragraphs':True,'both_lawyer_edits':True},indent=2),encoding='utf-8')
