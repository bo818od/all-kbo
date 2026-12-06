# -*- coding: utf-8 -*-
"""누락된 도루·사구·희생플라이 등을 선수별 실제 KBO 연도 표와 대조해 보완합니다."""
import argparse,json,re,hashlib
from collections import defaultdict
from pathlib import Path
from kbo.config import ROOT
from kbo.collector import WikiClient
from kbo.data import PlayerRepository
from kbo.teams import LINEAGES,short_team,franchise
from collect_enrichment import expanded_rows,clean
from sync_kbo_history import write_csv,innings

TITLE_OVERRIDES={'김도영':'김도영 (2003년)','김동수':'김동수 (야구인)','김상수':'김상수 (1990년생 야구 선수)'}
NAMES=['이종범','박용택','이승엽','양준혁','박경완','김동수','홍성흔','박한이','정성훈','박재홍','장종훈','김성한','이대호','정근우','박해민','김혜성','최정','최형우','박병호','강민호','양의지','손아섭','정수빈','황재균','안치홍','박민우','서건창','박경수','김상수','김도영','송진우','선동열','양현종','류현진','김광현','오승환','임창용','정우람','장원준','정민철']
ALIASES={'연도':'season','년도':'season','소속':'team','소속팀':'team','구단':'team','팀':'team','팀명':'team','경기':'G','출장':'G','타수':'AB','안타':'H','도루':'SB','도루성공':'SB','몸맞':'HBP','몸에맞는볼':'HBP','사구':'HBP','희플':'SF','희생플라이':'SF','고4':'IBB','고의4구':'IBB','자책':'ER','자책점':'ER','이닝':'IP','투구이닝':'IP'}

def parse_player(data,pid,repo):
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(data['parse']['text'],'html.parser');out=[];rejected=[];matched=0
    known_teams={x for history in LINEAGES.values() for x in history};source='https://ko.wikipedia.org/w/index.php?oldid='+str(data['parse']['revid'])
    for table in soup.select('table'):
        first=table.select_one('tr')
        if not first:continue
        normalized=[re.sub(r'\s+','',clean(c)) for c in first.find_all(['td','th'],recursive=False)]
        if '연도' not in normalized and '년도' not in normalized:continue
        grid=expanded_rows(table);headers=[ALIASES.get(re.sub(r'\s+','',clean(c)),'') for c in grid[0]]
        if 'season' not in headers or 'team' not in headers:continue
        group='Pitcher' if 'ER' in headers else 'Hitter';annual=defaultdict(list)
        for cells in grid[1:]:
            row={k:clean(cell) for k,cell in zip(headers,cells) if k}
            if not re.fullmatch(r'(19|20)\d{2}',row.get('season','')):continue
            if short_team(row.get('team','')) not in known_teams:continue
            annual[row['season']].append(row)
        for year,parts in annual.items():
            originals=[r for r in repo.players[pid] if r['season']==year and r['position_group']==group]
            if len(parts)!=1 or len(originals)!=1:continue
            row=parts[0];original=originals[0]
            if franchise(row['team'])!=franchise(original['team']):continue
            # 서로 다른 범위(포스트시즌/일부 팀 성적)의 표를 섞지 않습니다.
            mismatch=[]
            for key in ('G','H','AB') if group=='Hitter' else ('G','IP'):
                if original.get(key) and row.get(key):
                    value=row[key].replace(',','')
                    if key=='IP':
                        try:value=innings(value)
                        except ValueError:continue
                    if float(value)!=float(original[key]):mismatch.append(key)
            if mismatch:rejected.append({'player_id':pid,'season':year,'reason':'기존 시즌 핵심수치와 다름: '+','.join(mismatch),'source_url':source});continue
            matched+=1
            for metric in ('SB','HBP','SF','IBB') if group=='Hitter' else ('ER',):
                raw=row.get(metric,'').replace(',','')
                if raw.isdigit() and not original.get(metric):out.append({'player_id':pid,'season':year,'position_group':group,'metric':metric,'value':raw,'source_url':source})
    return out,rejected,matched


def collect(cache,download=False,cache_only=False):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);repo=PlayerRepository();client=WikiClient();rows=[];rejected=[];manifest=[]
    for name in NAMES:
        title=TITLE_OVERRIDES.get(name,name);p=cache/(title+'.json')
        ids=repo.ids_by_name(name)
        if not ids:continue
        if cache_only and not p.exists():
            rejected.append({'name':name,'reason':'캐시 원문 미확보 — 오프라인에서 제외'});continue
        if download or not p.exists():
            try:data=client.request({'action':'parse','page':title,'prop':'text|revid'})
            except Exception as exc:rejected.append({'name':name,'reason':type(exc).__name__});continue
            p.write_text(json.dumps(data,ensure_ascii=False), encoding='utf-8')
        raw=p.read_bytes();data=json.loads(raw)
        results=[(pid,)+parse_player(data,pid,repo) for pid in ids]
        valid=[(pid,added,bad,n) for pid,added,bad,n in results if n]
        if len(valid)==1:pid,added,bad,matched=valid[0]
        elif not valid:
            rejected.append({'name':name,'reason':'범위·핵심수치가 일치하는 KBO 연도 표 없음'});continue
        else:rejected.append({'name':name,'reason':'여러 선수 ID와 일치하여 제외'});continue
        rows.extend(added);rejected.extend(bad)
        digest=hashlib.sha256(raw).hexdigest();proof=ROOT/'data/enrichment_sources'/('player_'+digest+'.json');proof.write_bytes(raw)
        manifest.append({'name':name,'player_id':pid,'revision':data['parse']['revid'],'sha256':digest,'values_added':len(added)})
        print(name,len(added),flush=True)
    from kbo.catalog import read_optional_csv
    previous=read_optional_csv(ROOT/'data/season_supplements.csv')
    merged={(r['player_id'],r['season'],r['position_group'],r['metric']):r for r in previous}
    merged.update({(r['player_id'],r['season'],r['position_group'],r['metric']):r for r in rows})
    rows=list(merged.values())
    write_csv(ROOT/'data/season_supplements.csv',rows,['player_id','season','position_group','metric','value','source_url'])
    (ROOT/'data/season_supplements_manifest.json').write_text(json.dumps({'supplement_values':len(rows),'players':len({r['player_id'] for r in rows}),'source':'위키백과 KBO 연도별 기록; 핵심 수치/연도/구단 대조, NPB/MLB 제외','sources':manifest,'rejected':rejected},ensure_ascii=False,indent=2), encoding='utf-8')
    print('supplement values',len(rows),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--download',action='store_true');a=p.parse_args();collect(a.cache,a.download)
