"""Durable content-free boundary around one provider request."""
import os
from uuid import uuid4
from shared.ai_provenance import ProcessingDenied


class OfficeAttempt:
    def __init__(self,source,destination):
        self.source=source;self.destination=destination;self.id=str(uuid4())

    def _call(self,action,outcome=None):
        if os.environ.get('VINDEX_BENI_OFFICE_ENABLED')!='1':raise ProcessingDenied('OFFICE_DISABLED')
        source=self.source
        args={'source_id':source.source_id}
        if action!='status':
            args.update(mandate_id=source.mandate_id,revision=source.revision,lease_revision=source.lease_revision,
                        attempt_id=self.id,destination=self.destination)
            if outcome is not None:args['outcome']=outcome
        return source.instance.client.rpc('beni_office_attempt',{'action':action,'a':args}).execute().data

    def _confirmed(self,action,expected):
        try:row=self._call(action,None if action=='reserve' else expected)
        except Exception:
            # A single targeted readback, never a repeated provider/DB write.
            try:row=self._call('status')
            except Exception:raise ProcessingDenied('OFFICE_ATTEMPT_OUTCOME_UNCONFIRMED') from None
        if not isinstance(row,dict) or row.get('attempt_id')!=self.id or row.get('state')!=expected:
            raise ProcessingDenied('OFFICE_ATTEMPT_OUTCOME_UNCONFIRMED')
        return row

    def reserve(self):return self._confirmed('reserve','IN_FLIGHT')
    def settle(self,outcome):return self._confirmed('settle',outcome)
