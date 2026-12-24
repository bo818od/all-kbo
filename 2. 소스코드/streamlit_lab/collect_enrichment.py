# -*- coding: utf-8 -*-
"""공개 원문 수상 표와 팀 순위를 정규화합니다. 이름·연도·구단·유형을 대조합니다."""
import argparse,json,re,hashlib
from pathlib import Path
from bs4 import BeautifulSoup
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.teams import franchise,short_team
from sync_kbo_history import write_csv,COMMIT,RAW,PREFIX

def expanded_rows(table):
    """rowspan/colspan을 풀어 같은 수상자/팀이 다음 연도에 잘못 연결되지 않게 합니다."""
    spans={};output=[]
    for tr in table.select('tr'):
        row={i:cell for i,(left,cell) in spans.items()};new={i:(left-1,cell) for i,(left,cell) in spans.items() if left>1};col=0
        for td in tr.find_all(['td','th'],recursive=False):
            while col in row:col+=1
            for _ in range(int(td.get('colspan',1))):
                row[col]=td
                if int(td.get('rowspan',1))>1:new[col]=(int(td['rowspan'])-1,td)
                col+=1
        spans=new;output.append([row.get(i) for i in range(max(row,default=-1)+1)])
    return output

def clean(cell):
    if cell is None:return ''
    s=BeautifulSoup(str(cell),'html.parser')
    for sup in s.select('sup'):sup.decompose()
    return re.sub(r'\s+',' ',s.get_text(' ',strip=True)).replace('(故)','').strip()

NAME_ALIASES={'타이론 우즈':'우즈','에릭 테임즈':'테임즈','더스틴 니퍼트':'니퍼트','다니엘 리오스':'리오스','조쉬 린드블럼':'린드블럼','멜 로하스 주니어':'로하스','아리엘 미란다':'미란다','에릭 페디':'페디','코디 폰세':'폰세','유지현':'류지현'}
def bind(repo,name,team,year,position):
    group='Pitcher' if position=='투수' else 'Hitter' if position else None;candidates=[]
    for pid,rows in repo.players.items():
        if rows[0]['name']!=NAME_ALIASES.get(name,name) and not any(r.get('original_name')==name for r in rows):continue
        if group and repo.primary_group(pid)!=group:continue
        if any(r['season']==year and franchise(r['team'])==franchise(team) for r in rows):candidates.append(pid)
    if len(candidates)==1:return candidates[0]
    # 수상 표의 구단이 이듬해 이적 팀인 행은 이름·연도·유형이 유일하고 그 구단 재직 근거도 있을 때만 연결합니다.
    possible=[pid for pid,rs in repo.players.items() if rs[0]['name']==NAME_ALIASES.get(name,name) and (not group or repo.primary_group(pid)==group) and any(r['season']==year for r in rs) and any(franchise(r['team'])==franchise(team) for r in rs)]
    return possible[0] if len(possible)==1 else None

def collect(cache,standing_path,profiles_path,output=ROOT/'data'):
    repo=PlayerRepository();output=Path(output);proofs=output/'enrichment_sources';proofs.mkdir(exist_ok=True);awards=[];unmatched=[];manifest=[]
    for title,award in [('KBO MVP','MVP'),('KBO 신인상','신인상'),('KBO 골든글러브','골든글러브')]:
        raw=(Path(cache)/(title+'.json')).read_bytes();parsed=json.loads(raw)['parse'];table=BeautifulSoup(parsed['text'],'html.parser').select('table.wikitable')[0];grid=expanded_rows(table)
        url='https://ko.wikipedia.org/w/index.php?oldid='+str(parsed['revid']);digest=hashlib.sha256(raw).hexdigest();(proofs/(digest+'.json')).write_bytes(raw)
        manifest.append({'title':title,'source_url':url,'revision':parsed['revid'],'sha256':digest,'license':'CC BY-SA / 위키백과 원문 이용조건 확인'});headers=[clean(c) for c in grid[0]]
        for cells in grid[1:]:
            if not cells:continue
            year=clean(cells[0])
            if not re.fullmatch(r'(19|20)\d{2}',year):continue
            items=[]
            if award=='골든글러브':
                for i,cell in enumerate(cells[1:],1):
                    m=re.fullmatch(r'(.+?)\s*\(([^)]+)\)',clean(cell))
                    if m:items.append((m[1].strip(),m[2].strip(),headers[i].replace(' ','')))
            elif award=='MVP':items=[(clean(cells[1]),clean(cells[2]),clean(cells[3]))]
            else:items=[(clean(cells[2]),clean(cells[1]),clean(cells[3]))]
            for name,team,position in items:
                pid=bind(repo,name,team,year,position);row={'player_id':pid or '', 'name':name,'season':year,'award':award,'team':short_team(team),'franchise':franchise(team),'position':position,'source_url':url,'revision':str(parsed['revid'])}
                (awards if pid else unmatched).append(row)
    # 종합 표보다 최신인 선수 문서의 검증된 신인왕 보완분도 재수집 때 유지합니다.
    supplement_path=ROOT/'data/award_supplements.json'
    if supplement_path.exists():
        from audit_awards import supplement_rookie
        for source in json.loads(supplement_path.read_text(encoding='utf-8'))['sources']:
            raw=(ROOT/'data/enrichment_sources'/(source['sha256']+'.json')).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=source['sha256']:raise ValueError('수상 보완 원문 SHA256 불일치')
            row,verified_source=supplement_rookie(repo,raw,proofs)
            if not any((r['player_id'],r['season'],r['award'],r['position'])==(row['player_id'],row['season'],row['award'],row['position']) for r in awards):awards.append(row)
            manifest.append(verified_source)
    unique=list({(r['player_id'],r['season'],r['award'],r['position']):r for r in awards}.values());fields=['player_id','name','season','award','team','franchise','position','source_url','revision']
    write_csv(output/'awards.csv',unique,fields);write_csv(output/'awards_unmatched.csv',unmatched,fields)
    positions=[];profiles=json.loads(Path(profiles_path).read_text(encoding='utf-8-sig'))
    for uid,profile in profiles.items():
        pid='KBO-'+uid
        if pid not in repo.players:continue
        m=re.search(r'투수|포수|내야수|외야수|[123]루수|유격수|지명타자',profile.get('position',''))
        if m:positions.append({'player_id':pid,'position':m[0],'season':'2026','source_url':RAW+PREFIX+'players.json','evidence':'공식 프로필 공개 보관본'})
    for r in unique:
        if r['position']:positions.append({'player_id':r['player_id'],'position':r['position'],'season':r['season'],'source_url':r['source_url'],'evidence':r['award']+' 수상 포지션'})
    write_csv(output/'positions.csv',positions,['player_id','position','season','source_url','evidence'])
    teams=json.loads(Path(standing_path).read_text(encoding='utf-8-sig'));source=RAW+PREFIX+'standings.json'
    (output/'team_standings.json').write_text(json.dumps({'season':2026,'as_of':'2026-10-22','source_url':source,'teams':[{'rank':r['순위'],'team':r['팀명'],'G':r['경기'],'W':r['승'],'L':r['패'],'D':r['무'],'PCT':r['승률'],'GB':r['게임차']} for r in teams]},ensure_ascii=False,indent=2), encoding='utf-8')
    manifest.append({'title':'2026 KBO 팀 순위 공개 보관본','source_url':source,'sha256':hashlib.sha256(Path(standing_path).read_bytes()).hexdigest()})
    (output/'enrichment_manifest.json').write_text(json.dumps({'awards':len(unique),'unmatched':len(unmatched),'positions':len(positions),'sources':manifest,'binding_policy':'이름/명시적별칭+수상연도+구단계보+유형의 유일한 선수ID'},ensure_ascii=False,indent=2), encoding='utf-8')
    print(json.dumps({'awards':len(unique),'unmatched':len(unmatched),'positions':len(positions)},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cache',required=True);p.add_argument('--standings',required=True);p.add_argument('--profiles',required=True);a=p.parse_args();collect(a.cache,a.standings,a.profiles)
