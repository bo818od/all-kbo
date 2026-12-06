"""수비 CSV를 저장한 KBO 원문 페이지와 행 단위로 대조합니다(네트워크 불필요)."""
import csv,gzip,hashlib,json
from collections import Counter
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.dominant_position import classify_positions
from collect_fielding import parse_page


def validate():
    folder=ROOT/'data';manifest=json.loads((folder/'fielding_manifest.json').read_text(encoding='utf-8'))
    path=folder/'fielding_games.csv'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==manifest['csv_sha256']
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    assert not manifest['errors'] and manifest['complete_years']==list(range(2001,2027))
    keys=set();proofs={};duplicates=0;page_count=0
    for year in manifest['complete_years']:
        checkpoint=json.loads((folder/f'fielding_sources/{year}/index.json').read_text(encoding='utf-8'))
        assert checkpoint['complete'] and len(checkpoint['pages'])==checkpoint['page_count']
        assert [p['page'] for p in checkpoint['pages']]==list(range(1,checkpoint['page_count']+1))
        duplicates+=checkpoint.get('identical_page_duplicates',0)
        for page in checkpoint['pages']:
            raw=(folder/page['proof_path']).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==page['sha256']
            proofs['data/'+page['proof_path']]=parse_page(gzip.decompress(raw),year,page['page']);page_count+=1
    for row in rows:
        key=(row['player_id'],row['season'],row['position'])
        assert key not in keys;keys.add(key)
        assert row['games'].isdigit() and 0<=int(row['games'])<=144
        assert any(all(str(original[k])==str(row[k]) for k in ('player_id','name','season','team','position','games','source_url')) for original in proofs[row['proof_path']])
        assert hashlib.sha256((ROOT/row['proof_path']).read_bytes()).hexdigest()==row['source_sha256']
    repo=PlayerRepository();profiles=json.loads((folder/'enrichment_sources/profiles.json').read_text(encoding='utf-8-sig'))
    positions,evidence,excluded=classify_positions(repo,rows,manifest['complete_years'],profiles)
    result={'ok':True,'source':manifest['source_url'],'years':manifest['complete_years'],'pages':page_count,
            'rows':len(rows),'source_players':len({r['player_id'] for r in rows}),'classified_players':len(positions),
            'position_counts':dict(Counter(positions.values())),'exclusions':dict(Counter(excluded.values())),
            'identical_page_duplicates_not_summed':duplicates,'csv_sha256':manifest['csv_sha256']}
    (ROOT/'docs/fielding_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False));return result


if __name__=='__main__':validate()
