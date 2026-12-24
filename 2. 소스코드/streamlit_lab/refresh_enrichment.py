# -*- coding: utf-8 -*-
"""배포된 원문 증빙에서 오프라인 재생성하거나 허용된 공개 API/보관본만 갱신합니다."""
import argparse,json,re,shutil
from pathlib import Path
from kbo.config import ROOT
from kbo.collector import WikiClient
from kbo.data import PlayerRepository
from kbo.catalog import read_optional_csv
from collect_enrichment import collect,expanded_rows,clean
from collect_player_records import collect as collect_players,TITLE_OVERRIDES
from sync_kbo_history import write_csv,RAW,PREFIX


def restore_cache(cache):
    cache.mkdir(parents=True,exist_ok=True);proofs=ROOT/'data/enrichment_sources'
    for path in proofs.glob('*.json'):
        data=json.loads(path.read_text(encoding='utf-8-sig'))
        if 'parse' not in data:continue
        title=data['parse']['title'];name='도루' if title=='KBO 리그 도루 관련 기록 - 개인' else title
        (cache/(name+'.json')).write_bytes(path.read_bytes())
    manifest=json.loads((ROOT/'data/season_supplements_manifest.json').read_text(encoding='utf-8-sig'))
    for source in manifest['sources']:
        proof=proofs/('player_'+source['sha256']+'.json')
        if proof.exists():(cache/(TITLE_OVERRIDES.get(source['name'],source['name'])+'.json')).write_bytes(proof.read_bytes())
    for name in ('standings','profiles'):
        shutil.copyfile(proofs/(name+'.json'),cache/(name+'.json'))


def stolen_bases(cache):
    from bs4 import BeautifulSoup
    repo=PlayerRepository();p=cache/'도루.json';data=json.loads(p.read_text(encoding='utf-8-sig'))['parse'];soup=BeautifulSoup(data['text'],'html.parser');rows=[]
    for cells in expanded_rows(soup.select('table.wikitable')[0])[1:]:
        if len(cells)<3:continue
        value=clean(cells[1]);name={'유지현':'류지현'}.get(clean(cells[2]),clean(cells[2]));m=re.match(r'\d+',value)
        if not m:continue
        ids=[pid for pid,rs in repo.players.items() if rs[0]['name']==name and repo.primary_group(pid)=='Hitter']
        if len(ids)!=1:continue
        rows.append({'player_id':ids[0],'name':name,'metric':'SB','value':m[0],'qualifier':'lower_bound' if '+' in value else 'reported_total','source_url':'https://ko.wikipedia.org/w/index.php?oldid='+str(data['revid']),'scope':'원문이 확인한 통산 도루; 최신 시즌 수치로 추정하지 않음'})
    write_csv(ROOT/'data/career_overrides.csv',rows,['player_id','name','metric','value','qualifier','source_url','scope'])
    (ROOT/'data/enrichment_sources/stolen_bases.json').write_bytes(p.read_bytes())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--cache',type=Path,default=ROOT/'data/backups/enrichment_cache');parser.add_argument('--refresh',action='store_true');args=parser.parse_args()
    restore_cache(args.cache)
    if args.refresh:
        import requests
        client=WikiClient()
        for title,name in [('KBO MVP','KBO MVP'),('KBO 신인상','KBO 신인상'),('KBO 골든글러브','KBO 골든글러브'),('KBO 리그 도루 관련 기록 - 개인','도루')]:
            data=client.request({'action':'parse','page':title,'prop':'text|revid'});(args.cache/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False), encoding='utf-8')
        for name in ('standings','profiles'):
            url=RAW+PREFIX+('players.json' if name=='profiles' else 'standings.json');response=requests.get(url,timeout=40);response.raise_for_status();(args.cache/(name+'.json')).write_bytes(response.content)
            (ROOT/'data/enrichment_sources'/(name+'.json')).write_bytes(response.content)
    collect(args.cache,args.cache/'standings.json',args.cache/'profiles.json');stolen_bases(args.cache);collect_players(args.cache,args.refresh,cache_only=not args.refresh)
    from build_career_data import main as careers
    from build_grid_cache import main as grids
    careers();grids()
if __name__=='__main__':main()
