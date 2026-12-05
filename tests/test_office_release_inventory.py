"""Raw release SQL references must remain in the bounded catalog inventory."""
import re
from scripts.beni_office_lab.release_schema import package,TABLES,function_names,manifest


def test_release_public_storage_objects_are_not_silently_omitted():
    text='\n'.join(item['sql'] for item in package())
    references=set(re.findall(r'\b(?:public|storage)\.([a-z_][a-z_0-9]*)',text))
    assert references<=set(TABLES)|set(function_names())
    assert 'intake_audit_log' in TABLES
    assert set(manifest()['catalog_inventory']['relations'])==set(TABLES)
