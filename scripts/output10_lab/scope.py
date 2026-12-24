"""Read-only #10 scope review. Classification is NOT export qualification.

python -m scripts.output10_lab.scope --check
The versioned matrix is the only review document. This tool checks source
identities and the frozen category universe; it never reads an application DB,
applies SQL, discovers credentials or chooses export columns at runtime.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / 'docs/implementation/NIGHT01_OUTPUT10_CASE_MATRIX.json'
MANDATORY = 'MANDATORY_CASE_CONTENT'
PROJECTION = 'CASE_CONTENT_REQUIRING_APPROVED_PROJECTION'
DERIVED = 'DERIVED_OR_DUPLICATE'
SYSTEM = 'SYSTEM_LEDGER_NOT_USER_CASE_CONTENT'
UNRESOLVED = 'UNRESOLVED_CATEGORY'
TECHNICAL = frozenset(('usage_events','client_portal_tokens','predmet_saradnici',
    'predmet_delegiranja','privremeni_pristup','confidence_audit_log'))
PARENTS = {
 'intake_audit_log':'intake_job_id -> intake_jobs.id -> predmet_id + uploaded_by',
 'intake_documents':'intake_job_id -> intake_jobs.id -> predmet_id + uploaded_by',
 'extracted_entities':'document_id -> intake_documents.id -> intake_jobs.id -> predmet_id + uploaded_by',
 'intake_review_queue':'intake_job_id -> intake_jobs.id; document_id must agree with the same job',
 'intake_processing_outcomes':'intake_job_id -> intake_jobs.id; segment_id must agree with the same job',
 'intake_job_segments':'intake_job_id -> intake_jobs.id; document_id must agree with the same job',
}
ORIGINALS = {
 'predmet_dokumenti':'routers/smart_intake.py:_case_document_original_bytes; original content hash, owner/case path or verified intake parent; derived text is separate',
 'klijent_dokumenti':'klijenti/router.py:_case_archive_original; current role + client owner + nondeleted document + strict audit + existing encrypted blob reader',
 'client_portal_uploads':'routers/client_portal.py:_case_archive_original; current case/advokat + private owner/case path + bounded original read',
 'uploaded_documents':'NO_CANONICAL_ORIGINAL_REFERENCE; extracted_text/name/type cannot establish original bytes or a match to another table',
}

# Manually frozen independently of matter_archive.TABLES and its UNQUALIFIED
# registry. A new table must not become an approved reader by being discovered.
CATEGORIES = tuple('''predmet_dokumenti predmet_hronologija predmet_beleske
predmet_istorija predmet_komentari predmet_klijenti klijent_dokumenti fakture
billing_entries timer_sessions rocista recurring_templates notifications
client_portal_uploads predmet_dokazi email_notif_log predmet_health_log
decision_log proactive_alerts outcome_log recommendation_log lessons_learned
counterfactual_log style_analize ai_corrections zadaci memory_graph_edges
workflow_instances twin_simulacije user_knowledge simulator_partije
commander_analize evidence_grafovi predmet_genome_history predictor_analize
hearing_briefovi uploaded_documents saradnja_audit vindex_memory events
intake_audit_log intake_documents extracted_entities intake_review_queue
intake_processing_outcomes reasoning_graph reasoning_nodes reasoning_edges
reasoning_evidence reasoning_sources reasoning_confidence agent_recommendations
praceni_predmeti staging_memory intake_job_segments case_intelligence_summaries
case_actions predmet_issues autonomy_work_items email_podsetnik_dogadjaj
beni_projection intake_field_applications'''.split())

# Each decision cites an existing contract. Derived history remains an export
# obligation; this label NEVER authorizes omission of a historical user result.
REVIEWS = {
 'predmet_dokumenti': (MANDATORY, 'Original and extracted representation are different. Preserve document identity, source link, legal classification and the immutable original.', 'routers/smart_intake.py'),
 'predmet_hronologija': (MANDATORY, 'Persisted chronology and confirmed deadline/source decisions are case history, not a disposable UI list.', 'routers/rok_odluka.py'),
 'predmet_beleske': (MANDATORY, 'Human case notes, including edits, belong to the case.', 'routers/copilot.py'),
 'predmet_istorija': (MANDATORY, 'Saved questions and answers are historical work; export must not regenerate them.', 'routers/case_pipeline.py'),
 'predmet_komentari': (MANDATORY, 'Human comments and amendment times are case content.', 'routers/saradnja.py'),
 'predmet_klijenti': (PROJECTION, 'Case/client relation is required. A relation does not grant the entire private client dossier; select reviewed link fields only.', 'klijenti/router.py'),
 'klijent_dokumenti': (PROJECTION, 'Vault original remains mandatory only with the existing download role, client ownership, nondeleted row and strict audit. Case ownership alone is insufficient.', 'klijenti/router.py'),
 'fakture': (PROJECTION, 'Saved invoice and immutable approved snapshot are financial case content. Reuse independent financial authority; no issuance or paid-state inference during export.', 'shared/matter_invoice.py'),
 'billing_entries': (PROJECTION, 'Approved and unapproved work must keep distinct statuses; financial authority is independent of reading a case.', 'routers/billing.py'),
 'timer_sessions': (PROJECTION, 'Recorded time is work evidence; exporting it does not approve a charge. Preserve canonical financial/owner boundary.', 'routers/billing.py'),
 'rocista': (MANDATORY, 'Hearing identity, revision, cancellation and source decision are case content.', 'routers/rocista.py'),
 'recurring_templates': (PROJECTION, 'A case-bound recurring billing instruction is content, not a payment. Preserve template/version and financial permission without executing the template.', 'routers/recurring.py'),
 'notifications': (PROJECTION, 'User notification text/status may describe case work. Exclude transport credentials; never infer physical delivery from a notification row.', 'routers/notifications.py'),
 'client_portal_uploads': (PROJECTION, 'Uploaded original and client note belong to the case. Portal token hashes are credentials, not export fields; preserve existing case/advokat guard and private reader.', 'routers/client_portal.py'),
 'predmet_dokazi': (MANDATORY, 'Evidence assertion, document/page/span, strength and human note are case content, including their source identity.', 'routers/evidence.py'),
 'email_notif_log': (PROJECTION, 'A reminder log is evidence of a recorded application action, not proof of receipt. Only reviewed status/date/source metadata may be projected.', 'routers/email_notif.py'),
 'predmet_health_log': (DERIVED, 'A historical health assessment is derived but user-visible history. Retain it with its time; it is not identical to the current score.', 'routers/matter_intel.py'),
 'decision_log': (MANDATORY, 'Human action, context and alternatives are decision provenance.', 'routers/decision_replay.py'),
 'proactive_alerts': (MANDATORY, 'Saved case alert/reason and read state are required work history; no delivery claim.', 'shared/proactive_alerts.py'),
 'outcome_log': (MANDATORY, 'Saved outcome and reasons belong to this case; do not substitute a current model assessment.', 'routers/learning.py'),
 'recommendation_log': (MANDATORY, 'Saved recommendation, acceptance, accuracy and staleness decisions must remain distinct.', 'routers/confidence_audit.py'),
 'lessons_learned': (MANDATORY, 'Case-bound lesson and its approval/staleness history are content; global lessons outside the case are excluded by scope.', 'routers/knowledge_hygiene.py'),
 'counterfactual_log': (MANDATORY, 'Saved hypothesis, answer, disclaimer and human comment are case work.', 'routers/learning.py'),
 'style_analize': (MANDATORY, 'Saved analysis belongs to the case; reading does not invoke the paid generation path.', 'routers/style_checker.py'),
 'ai_corrections': (PROJECTION, 'Human original/edited output and correction type belong to the case. Prompt summaries and firm-wide learning data need a reviewed projection and current office boundary.', 'routers/corrections.py'),
 'zadaci': (MANDATORY, 'Assigned task, responsibility, status and completion are case work; preserve current office and case access.', 'routers/workspace.py'),
 'memory_graph_edges': (PROJECTION, 'Case-bound graph names/context are real content. Both endpoints need canonical matter/client visibility, not merely office membership.', 'shared/memorija_vidljivost.py'),
 'workflow_instances': (MANDATORY, 'Case workflow includes its child workflow_steps. A parent row or office membership alone does not close the file.', 'routers/workflow.py'),
 'twin_simulacije': (MANDATORY, 'Saved simulation scenarios and hypothesis are legal work, not transient telemetry.', 'routers/digital_twin.py'),
 'user_knowledge': (MANDATORY, 'Explicitly case-bound user knowledge is content; exclude unrelated personal knowledge.', 'routers/knowledge_base.py'),
 'simulator_partije': (MANDATORY, 'Saved discussion/history and status are case work, not just a game identifier.', 'routers/strategy_simulator.py'),
 'commander_analize': (MANDATORY, 'Persisted analysis is a distinct historical result even if generation used a cache.', 'routers/case_commander.py'),
 'evidence_grafovi': (MANDATORY, 'Persisted graph data and versions cannot be replaced by the relational evidence list.', 'routers/evidence_graph.py'),
 'predmet_genome_history': (DERIVED, 'Historical genome versions and trigger are distinct snapshots; preserve all scoped versions rather than only the current case_dna.', 'routers/case_dna.py'),
 'predictor_analize': (MANDATORY, 'Saved forecast content and procedure/type belong to this case; it is not legal validation.', 'routers/court_predictor.py'),
 'hearing_briefovi': (MANDATORY, 'Saved hearing brief and its date/source are required; do not silently regenerate.', 'routers/court_predictor.py'),
 'uploaded_documents': (UNRESOLVED, '057 contains extracted_text but no original reference or checksum; search now uses predmet_dokumenti. A nonempty legacy row must block completeness until original provenance is established, never reconstruct a PDF from text or infer identity from its name.', 'migrations/057_active_orphaned_tables.sql'),
 'saradnja_audit': (PROJECTION, 'Case collaboration decisions are history; arbitrary details may contain protected access state. Reuse canonical owner/access boundary and reviewed audit fields.', 'routers/saradnja.py'),
 'vindex_memory': (UNRESOLVED, '075 canonically removes this abandoned parallel table. Its absence is expected; a surviving nonempty table is drift and may contain case text. It must not be called internal or silently deleted/excluded.', 'migrations/075_remove_vindex_memory.sql'),
 'events': (PROJECTION, '073 stores an internal dispatch outbox, but event_bus also carries verification decisions and source provenance in payload. Therefore the whole row cannot be discarded as system data. Preserve reviewed business-event identity/decision fields; omit dispatch leases/errors/credentials. Intake events may derive owner/case from intake_job_id, so a direct case/owner filter is not sufficient.', 'services/event_bus.py'),
 'intake_audit_log': (PROJECTION, 'Append-only intake changes include before/after legal decisions and technical state. They need a fixed reviewed projection joined through an authorized intake job; do not dump arbitrary JSON.', 'shared/intake_queue.py'),
 'intake_documents': (MANDATORY, 'Persisted document/classification and source review are content; join through the authorized job even though there is no predmet_id.', 'shared/intake_documents.py'),
 'extracted_entities': (MANDATORY, 'Original value, correction and review flag are legal provenance; join document -> authorized job -> current case.', 'shared/intake_documents.py'),
 'intake_review_queue': (MANDATORY, 'Open questions, resolution and resolver belong to intake history; join through the authorized job.', 'shared/intake_documents.py'),
 'intake_processing_outcomes': (PROJECTION, 'Keep human correction/error source and outcome by authorized job/segment. Exclude raw operational errors; a processing counter alone is not the case result.', 'shared/intake_accuracy.py'),
 'reasoning_graph': (MANDATORY, 'Persisted reasoning versions/status are content. Phase-0 structured-only constraint is preserved; export must not generate prose.', 'routers/legal_reasoning.py'),
 'reasoning_nodes': (MANDATORY, 'Node claim/norm/fact details must remain tied to the same authorized graph and case.', 'services/legal_reasoning_engine.py'),
 'reasoning_edges': (MANDATORY, 'Both node identities and graph/case must match; an owner filter alone does not prove referential closure.', 'services/legal_reasoning_engine.py'),
 'reasoning_evidence': (MANDATORY, 'Evidence node/source links and note must retain the original document/evidence identity.', 'services/legal_reasoning_engine.py'),
 'reasoning_sources': (MANDATORY, 'Retrieved norm/article and retrieval evidence are source provenance; no new research/provider call.', 'services/legal_reasoning_engine.py'),
 'reasoning_confidence': (DERIVED, 'Stored confidence components explain the historical claim and may be reweighted; retain components, not only a new total.', 'routers/legal_reasoning.py'),
 'agent_recommendations': (PROJECTION, 'Owner-visible recommendation and human resolution are content. A fixed payload projection is required; internal requests/dedupe transport are not implicitly exportable.', 'routers/agent_notifications.py'),
 'praceni_predmeti': (PROJECTION, 'Case watch/status history is relevant; raw transport errors/credentials are not. Reading must not activate monitoring or poll a source.', 'routers/portal_monitoring.py'),
 'staging_memory': (PROJECTION, 'Saved legal drafts, manual notes, revisions and human decisions are mandatory. Pinecone/promotion tokens and model internals are excluded; current narrow quality_detail is not yet a full legal-history projection.', 'routers/drafting.py'),
 'intake_job_segments': (MANDATORY, 'Page boundaries and source-document linkage are required provenance; authorized parent job, not a detached segment ID, controls access.', 'shared/intake_segments.py'),
 'case_intelligence_summaries': (DERIVED, 'Saved evolution summaries are historical user results; deduplication does not make them disposable or identical to the current case.', 'services/case_evolution.py'),
 'case_actions': (MANDATORY, 'Single canonical action writer owns saved reason, source, status and closed state. Export is read-only and must not produce another action.', 'routers/case_actions.py'),
 'predmet_issues': (MANDATORY, 'Issue, merge/closure decision and fingerprint are preserved case state.', 'routers/sporna_tacka.py'),
 'autonomy_work_items': (PROJECTION, 'Reuse the owner-scoped detail projection in routers/autonomy.py. Saved content/source/review are work products; leases, budgets, keys and provider-attempt internals are not user case fields.', 'routers/autonomy.py'),
 'email_podsetnik_dogadjaj': (PROJECTION, 'Reservation/UNKNOWN/safe nonexecution states are distinct. No raw exception or assumption of physical delivery; reuse existing reminder state contract.', 'routers/email_notif.py'),
 'beni_projection': (DERIVED, 'Derived card is not the business authority. Its source is the preparation task/result in staging_memory; preserve user read/version metadata only with current source visibility, never export a stale cached card as current truth.', 'shared/beni.py'),
 'intake_field_applications': (MANDATORY, 'Confirmed fields, source hash/provenance and before/after values are human decisions. Enforce actor, authorized job and current case together.', 'migrations/167_intake_confirmed_fields.sql'),
}

COMPANIONS = {
 'workflow_steps': ('workflow_instances', 'workflow_id -> workflow_instances.id -> predmet_id', 'migrations/047_trust_graph_workflow.sql', 'routers/workflow.py'),
 'memory_entries': ('memory_graph_edges', "entity_type='predmet' and entity_id; client/linked endpoint visibility remains separate", 'migrations/046_firm_memory.sql', 'shared/memorija_vidljivost.py'),
 'portal_status_log': ('praceni_predmeti','praceni_predmet_id -> authorized praceni_predmeti; same owner', 'migrations/086_portal_monitoring.sql','routers/portal_monitoring.py'),
 'predmet_issue_labels': ('predmet_issues','issue_id -> authorized predmet_issues; preserve label history','migrations/119_contradiction_v2.sql','routers/sporna_tacka.py'),
 'predmet_contradictions': ('predmet_issues','issue_id -> authorized predmet_issues; preserve all states','migrations/119_contradiction_v2.sql','routers/sporna_tacka.py'),
 'predmet_contradiction_claims': ('predmet_issues','contradiction_id -> authorized contradiction/issue; dokaz_id must belong to authorized case evidence','migrations/119_contradiction_v2.sql','routers/sporna_tacka.py'),
}

def digest(path):
    # Review references are tracked Python/SQL text. Git's canonical LF bytes
    # must identify the same source on autocrlf Windows and Ubuntu checkouts.
    # This does not normalize originals, export bytes or arbitrary documents.
    return hashlib.sha256((ROOT/path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()

def implementations():
    core=ast.parse((ROOT/'shared/matter_archive.py').read_text(encoding='utf-8'))
    tables=next(ast.literal_eval(n.value) for n in core.body if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='TABLES' for t in n.targets))
    extra=ast.parse((ROOT/'shared/matter_archive_readers.py').read_text(encoding='utf-8'))
    groups=[ast.literal_eval(n.value.args[0]) for n in extra.body if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id.endswith('_GROUP') for t in n.targets)]
    return tables,set().union(*map(set,groups))

def check(matrix=None):
    value = json.loads(MATRIX.read_text(encoding='utf-8')) if matrix is None else matrix
    if len(CATEGORIES) != 62 or set(REVIEWS) != set(CATEGORIES):
        raise ValueError('OUTPUT10_FROZEN_SCOPE_MISMATCH')
    rows = {r['table']: r for r in value['rows']}
    if len(rows) != len(value['rows']):
        raise ValueError('OUTPUT10_DUPLICATE_SCOPE_ROW')
    if set(rows) != set(CATEGORIES)|TECHNICAL|{'intake_jobs'}:
        raise ValueError('OUTPUT10_UNREVIEWED_SCOPE_ROW')
    installed,extra=implementations()
    if {r['table'] for r in value['rows'] if r['status']=='EXPORTED'} != set(installed):
        raise ValueError('OUTPUT10_DOCUMENT_IS_NOT_AN_IMPLEMENTED_READER')
    if any('*' in columns for columns in installed.values()):
        raise ValueError('OUTPUT10_WILDCARD_PROJECTION_REFUSED')
    reviewed = [r for r in value['rows'] if r.get('review_category') is not None]
    if {r['table'] for r in reviewed} != set(CATEGORIES):
        raise ValueError('OUTPUT10_UNCLASSIFIED_CATEGORY')
    for table in CATEGORIES:
        row = rows[table]
        category, reason, reader = REVIEWS[table]
        if (row.get('review_category'), row.get('review_reason'), row.get('review_reader')) != (category, reason, reader):
            raise ValueError('OUTPUT10_SCOPE_REVIEW_DRIFT:'+table)
        if row.get('review_reader_sha256') != digest(reader):
            raise ValueError('OUTPUT10_READER_DRIFT:'+table)
        definition = row['definition'].rsplit(':',1)[0]
        if digest(definition) != row['definition_file_sha256']:
            raise ValueError('OUTPUT10_DEFINITION_DRIFT:'+table)
        if category in (MANDATORY, PROJECTION, DERIVED) and row.get('export_obligation') != 'REQUIRED_WITH_CANONICAL_AUTHORITY':
            raise ValueError('OUTPUT10_CONTENT_RECLASSIFIED_AS_OPTIONAL:'+table)
        if row.get('review_scope_path') != PARENTS.get(table,'predmet_id plus the canonical module authority (not case access alone)'):
            raise ValueError('OUTPUT10_PARENT_SCOPE_DRIFT:'+table)
        if row.get('original_rule') != ORIGINALS.get(table,'No original blob owned by this table; preserve its source identities/versions and follow the corresponding authorized original reader'):
            raise ValueError('OUTPUT10_ORIGINAL_RULE_DRIFT:'+table)
        executable='shared/matter_archive.py' if table in installed else 'shared/matter_archive_readers.py'
        if table not in installed and table not in extra:
            raise ValueError('OUTPUT10_EXECUTABLE_READER_MISSING:'+table)
        if row.get('execution_reader')!=executable or row.get('execution_reader_sha256')!=digest(executable):
            raise ValueError('OUTPUT10_EXECUTABLE_READER_DRIFT:'+table)
        if row.get('execution_boundary')!=('REJECT_NONEMPTY_WITHOUT_ORIGINAL' if table=='uploaded_documents' else 'READ_ONLY_CANONICAL_SCOPED_CONTENT'):
            raise ValueError('OUTPUT10_EXECUTABLE_BOUNDARY_DRIFT:'+table)
    if {r['table'] for r in value.get('companion_paths',[])} != set(COMPANIONS):
        raise ValueError('OUTPUT10_PARENT_OR_ENTITY_SCOPE_MISSING')
    for item in value['companion_paths']:
        parent, path, definition, reader = COMPANIONS[item['table']]
        if item != {'table':item['table'],'category_parent':parent,'scope':path,'definition':definition,
                    'reader':reader,'reader_sha256':digest(reader),'definition_sha256':digest(definition),
                    'qualification':'NOT_VERIFIED'}:
            raise ValueError('OUTPUT10_COMPANION_DRIFT')
    return {'reviewed':62,'classifications':dict(Counter(r['review_category'] for r in reviewed)),
            'historically_exported_categories':sum(r['status']=='EXPORTED' for r in reviewed),
            'implemented_categories':len((set(installed)|extra)&set(CATEGORIES)),
            'content_readers':61,'required_legacy_original_guard':1,
            'not_yet_qualified':'STATIC_REVIEW_CANNOT_ESTABLISH_EXECUTED_QUALIFICATION',
            'companions':len(COMPANIONS),'gate1':'NOT_ESTABLISHED_BY_STATIC_REVIEW'}

def upgrade():
    """Explicit local document update; never promotes old proof/status to PASS."""
    value=json.loads(MATRIX.read_text(encoding='utf-8'))
    value['schema']=3
    value['source_digest_contract']='SHA256 canonical Git text bytes (LF); original binary hashes are never normalized'
    value['review_base']='58022cdfe8a2aef3decfeef116fe0440b351c4a1'
    value['classification_is_implementation_or_acceptance']=False
    installed,extra=implementations()
    value['category_universe']='62 original categories; companion paths are additional obligations, not hidden inside the count'
    for row in value['rows']:
        if row['table'] not in REVIEWS:continue
        category,reason,reader=REVIEWS[row['table']]
        row.update(review_category=category,review_reason=reason,review_reader=reader,
                   definition_file_sha256=digest(row['definition'].rsplit(':',1)[0]),
                   review_reader_sha256=digest(reader),
                   review_scope_path=PARENTS.get(row['table'],'predmet_id plus the canonical module authority (not case access alone)'),
                   original_rule=ORIGINALS.get(row['table'],'No original blob owned by this table; preserve its source identities/versions and follow the corresponding authorized original reader'),
                   export_obligation='REQUIRED_WITH_CANONICAL_AUTHORITY' if category in (MANDATORY,PROJECTION,DERIVED)
                   else 'FAIL_CLOSED_IF_NONEMPTY_UNRESOLVED' if category==UNRESOLVED
                   else 'RAW_SYSTEM_LEDGER_NOT_AN_APPROVED_USER_PROJECTION',
                   review_proof='STATIC_CODE_AND_SCHEMA_ONLY; earlier implementation proofs retain their own source identity')
        executable='shared/matter_archive.py' if row['table'] in installed else 'shared/matter_archive_readers.py'
        row.update(execution_reader=executable,execution_reader_sha256=digest(executable),
            execution_boundary='REJECT_NONEMPTY_WITHOUT_ORIGINAL' if row['table']=='uploaded_documents' else 'READ_ONLY_CANONICAL_SCOPED_CONTENT')
    value['companion_paths']=[{'table':t,'category_parent':p,'scope':s,'definition':d,'reader':r,
        'reader_sha256':digest(r),'definition_sha256':digest(d),'qualification':'NOT_VERIFIED'}
        for t,(p,s,d,r) in COMPANIONS.items()]
    value['root_case_gap']='predmeti case_dna/legal metadata and staging_memory quality_detail need full reviewed field/version policies; current narrow projection is not complete'
    check(value)
    MATRIX.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');p.add_argument('--write',action='store_true')
    args=p.parse_args()
    if args.check==args.write:p.error('choose --check or --write')
    if args.write:upgrade()
    print(json.dumps(check(),sort_keys=True))

if __name__=='__main__':main()
