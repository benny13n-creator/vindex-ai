"""Synthetic LAB observations, never hash-text or status-only content proof."""
def content_observation(body,markers):
    if not isinstance(body,bytes):raise TypeError('OBSERVATION_BYTES_REQUIRED')
    spans=set();hits=0
    for marker in set(markers):
        if not isinstance(marker,bytes) or not marker:raise ValueError('OBSERVATION_MARKER_REQUIRED')
        start=0
        while (at:=body.find(marker,start))>=0:
            hits+=1;spans.update(range(at,at+len(marker)));start=at+len(marker)
    return {'response_bytes':len(body),'foreign_marker_hits':hits,'foreign_content_bytes':len(spans)}


def denied_observation(status,body,markers):
    measured=content_observation(body,markers)
    assert status in (400,403,404),'CROSS_STORAGE_HTTP_'+str(status)
    assert measured['foreign_content_bytes']==0,'FOREIGN_CONTENT_IN_DENIAL'
    return measured


def row_changes(before,after):
    left={str(row[0]):row for row in before};right={str(row[0]):row for row in after}
    return sum(left.get(key)!=right.get(key) for key in left.keys()|right.keys())
