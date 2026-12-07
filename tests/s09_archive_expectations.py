"""Pre-application oracle: explicit lawyer batch order, never app output."""
import copy

def freeze_archive(source,mixed):
    frozen=copy.deepcopy(source);rows=frozen['events'];order=[]
    for row in rows:
        key=(row['owner_B'] if mixed else 'A',row['matter_B'] if mixed else row['matter_A'])
        if row['expect']=='review' and key[1] and key not in order:order.append(key)
    seen={}
    for owner,matter in order:
        for row in rows:
            if row['expect']!='review' or (row['owner_B'] if mixed else 'A')!=owner or (row['matter_B'] if mixed else row['matter_A'])!=matter:continue
            key=(owner,row['sha256'])
            row['archive_link_expected']='review_duplicate' if key in seen and seen[key]!=matter else 'linked'
            seen.setdefault(key,matter)
    frozen['confirmation_order']=[list(x) for x in order]
    return frozen

def expected_archive_keys(frozen,mixed):
    return {(r['owner_B'] if mixed else 'A',r['matter_B'] if mixed else r['matter_A'],r['sha256']) for r in frozen['events'] if r.get('archive_link_expected')=='linked'}
