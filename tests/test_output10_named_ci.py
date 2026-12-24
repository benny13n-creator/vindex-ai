"""Required-job execution cannot be inferred from a green total."""
import xml.etree.ElementTree as ET
import pytest
from scripts.output10_lab import named_ci as n


def receipt(tmp_path, change=None):
    root=ET.Element('testsuites');suite=ET.SubElement(root,'testsuite')
    for module,count in n.MODULES.items():
        for i in range(count):ET.SubElement(suite,'testcase',classname=module,name='case_'+str(i))
    for name in n.REQUIRED:
        ET.SubElement(suite,'testcase',classname='tests.test_wave10_test_db_bootstrap',name=name)
    ET.SubElement(suite,'testcase',classname='tests.test_bojan_e2e_n1_n7',name='test_jedan_predmet_od_prijema_do_azuriranja')
    if change:change(suite)
    path=tmp_path/'receipt.xml';ET.ElementTree(root).write(path)
    return path


def test_current_job_requires_all_named_executions(tmp_path):
    assert n.verify(receipt(tmp_path),True)['status']=='PASS_NAMED_EXECUTION'


@pytest.mark.parametrize('fault',['missing','skipped','failure','error','duplicate'])
def test_required_postgres_case_cannot_be_hidden_by_green_total(tmp_path,fault):
    def change(suite):
        row=next(r for r in suite if r.get('name')==n.REQUIRED[0])
        if fault=='missing':suite.remove(row)
        elif fault=='duplicate':ET.SubElement(suite,'testcase',**row.attrib)
        else:ET.SubElement(row,fault)
    with pytest.raises(ValueError,match='REQUIRED_NODE'):n.verify(receipt(tmp_path,change))


@pytest.mark.parametrize('fault',['missing','skipped','failure','error','duplicate'])
def test_new_module_must_execute_without_skip_or_partial_collection(tmp_path,fault):
    def change(suite):
        row=next(iter(suite))
        if fault=='missing':suite.remove(row)
        elif fault=='duplicate':ET.SubElement(suite,'testcase',**row.attrib)
        else:ET.SubElement(row,fault)
    with pytest.raises(ValueError,match='REQUIRED_MODULE'):n.verify(receipt(tmp_path,change))


def test_production_requires_actual_critical_bojan_node(tmp_path):
    def change(suite):suite.remove(next(r for r in suite if r.get('classname')=='tests.test_bojan_e2e_n1_n7'))
    path=receipt(tmp_path,change)
    assert n.verify(path)['status']=='PASS_NAMED_EXECUTION'
    with pytest.raises(ValueError,match='REQUIRED_NODE'):n.verify(path,True)
