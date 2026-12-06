"""위키백과 API 원문의 1군 올스타 명단/MVP를 선수 ID에 연결합니다.

먼저 --fetch로 원문을 내려받고, 이후에는 --cache만으로 오프라인 재생성할 수 있습니다.
감독/코치, 퓨처스 명단, 투표 중간집계, 동명이인 미확인 행은 사용하지 않습니다.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup
from collect_enrichment import clean, expanded_rows, NAME_ALIASES
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.teams import franchise, short_team
from sync_kbo_history import write_csv

FIELDS=['player_id','name','season','event','team','franchise','position','source_url','revision','source_sha256']
POSITIONS={'투수','포수','내야수','외야수','1루수','2루수','3루수','유격수','지명타자','지명타자/타자'}


def strict_bind(repo,name,team,year,position):
    """같은 해·같은 구단·타격/투구 유형으로 유일하게 확인되는 선수만 연결합니다."""
    aliases={**NAME_ALIASES,'오스틴 딘':'오스틴','소크라테스 브리토':'소크라테스',
             '한동민':'한유섬','나종덕':'나균안','이승화':'이우민','박준수':'박승민',
             '세스 후랭코프':'후랭코프','헨리 소사':'소사','앙헬 산체스':'산체스','키버스 샘슨':'샘슨',
             '제라드 호잉':'호잉','제러드 호잉':'호잉','타일러 윌슨':'윌슨','에릭 요키시':'요키시',
             '라울 알칸타라':'알칸타라','드류 루친스키':'루친스키','제이미 로맥':'로맥','제리 샌즈':'샌즈',
             '호세 미구엘 페르난데스':'페르난데스','케이시 켈리':'켈리','데이비드 뷰캐넌':'뷰캐넌',
             '닉 마티니':'마티니','마이크 터크먼':'터크먼','호세 피렐라':'피렐라'}
    name=aliases.get(name,name)
    group='Pitcher' if position=='투수' else 'Hitter' if position else None
    found=[]
    for pid,rows in repo.players.items():
        if not any(name in (r['name'],r.get('original_name')) for r in rows):continue
        if any(r['season']==year and franchise(r['team'])==franchise(team)
               and (not group or r['position_group']==group) for r in rows):found.append(pid)
    return found[0] if len(found)==1 else None


def extract(parsed):
    """명단 표와 MVP 절만 읽어 다른 이벤트 참가자를 올스타로 잘못 넣지 않습니다."""
    soup=BeautifulSoup(parsed['text'],'html.parser');title=parsed['title']
    for tag in soup.select('sup,del,s'):tag.decompose()
    if title=='KBO 올스타전':
        heading=next((h for h in soup.select('h2') if '미스터 올스타' in clean(h)),None)
        if heading:
            section=heading.parent if 'mw-heading' in heading.parent.get('class',[]) else heading
            for sibling in section.next_siblings:
                if getattr(sibling,'name',None) in ('h2','h3','div') and ('구단별 미스터' in clean(sibling) or getattr(sibling,'name',None)=='h2'):break
                if not hasattr(sibling,'select'):continue
                for li in sibling.select('li'):
                    match=re.match(r'(\d{4})년\s+(.+?)\s*\(\s*([^,()]+),[^)]*\)\s*-\s*(타자|투수)',clean(li))
                    if match:yield match[1],match[2].strip(),match[3].strip(),match[4],'mvp'
        return
    year=re.match(r'(\d{4})년',title)
    if not year:return
    # 첫 번째 '감독 + 투수' 표가 1군 명단입니다. 뒤의 퓨처스 표는 읽지 않습니다.
    table=next((t for t in soup.select('table.wikitable') if '감독' in clean(t) and '투수' in clean(t)),None)
    if table is None:return
    for row in expanded_rows(table):
        texts=[clean(c) for c in row];starts=[i for i,t in enumerate(texts) if t in POSITIONS]
        for index,start in enumerate(starts):
            end=starts[index+1] if index+1<len(starts) else len(texts)
            cells=texts[start+1:end];position=texts[start]
            entries=[]
            for cell in cells:
                entries.extend((m[1].strip(),m[2].strip()) for m in re.finditer(r'([가-힣A-Za-z·.]+(?:\s+[가-힣A-Za-z·.]+)*)\s*\(\s*([^()]+?)\s*\)',cell))
            if not entries and len(cells)>=2 and cells[0] and cells[1]:entries=[(cells[0],cells[1])]
            for name,team in entries:yield year[1],name,team,position,'selection'


def collect(cache,output=ROOT/'data',repo=None):
    repo=repo or PlayerRepository();output=Path(output);proofs=output/'allstar_sources';proofs.mkdir(parents=True,exist_ok=True)
    rows={};unmatched=[];sources=[]
    for path in sorted(Path(cache).glob('*.json')):
        raw=path.read_bytes();parsed=json.loads(raw).get('parse')
        if not parsed:continue
        digest=hashlib.sha256(raw).hexdigest();url='https://ko.wikipedia.org/w/index.php?oldid='+str(parsed['revid'])
        (proofs/(digest+'.json')).write_bytes(raw)
        sources.append({'title':parsed['title'],'revision':parsed['revid'],'sha256':digest,'source_url':url,'license':'CC BY-SA / 위키백과 원문 이용조건 확인'})
        for year,name,team,position,event in extract(parsed):
            pid=strict_bind(repo,name,team,year,position)
            row=dict(zip(FIELDS,[pid or '',name,year,event,short_team(team),franchise(team),position,url,str(parsed['revid']),digest]))
            if pid:
                # colspan/rowspan으로 같은 이름이 반복되어도 선수·연도·이벤트당 한 건입니다.
                row['name']=repo.players[pid][0]['name'];rows[pid,year,event]=row
            else:unmatched.append(row)
    result=sorted(rows.values(),key=lambda r:(-int(r['season']),r['event'],r['player_id']))
    write_csv(output/'allstars.csv',result,FIELDS)
    unmatched=list({(r['name'],r['season'],r['event'],r['team']):r for r in unmatched}.values())
    write_csv(output/'allstars_unmatched.csv',unmatched,FIELDS)
    manifest={'rows':len(result),'players':len({r['player_id'] for r in result}),'selection_rows':sum(r['event']=='selection' for r in result),'mvp_rows':sum(r['event']=='mvp' for r in result),'unmatched_excluded':len(unmatched),'selection_seasons':sorted({r['season'] for r in result if r['event']=='selection'}),'mvp_seasons':sorted({r['season'] for r in result if r['event']=='mvp'}),'sources':sources,'scope':'확보한 연도별 1군 올스타 최종 명단과 미스터 올스타 절. 선정은 실제 출전/타석을 뜻하지 않으며, 미확보 연도는 미선정으로 단정하지 않음. MVP는 그 해 올스타 참여 근거로도 사용.'}
    (output/'allstars_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return manifest


def fetch(cache):
    from dotenv import load_dotenv
    from kbo.collector import WikiClient
    load_dotenv();cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    # 기존 수업 코드의 연락처·호출 간격·재시도 정책을 함께 사용합니다.
    client=WikiClient()
    titles=['KBO 올스타전']+[f'{y}년 {name} 올스타전' for y in range(1982,2027) for name in ('KBO','한국프로야구')]
    existing=set()
    for start in range(0,len(titles),40):
        payload=client.request({'action':'query','titles':'|'.join(titles[start:start+40]),'redirects':1})
        existing.update(p['title'] for p in payload['query']['pages'] if not p.get('missing'))
    for title in sorted(existing):
        payload=client.request({'action':'parse','page':title,'prop':'text|revid'})
        if 'parse' not in payload:raise ValueError('원문을 받지 못했습니다: '+title)
        (cache/(title+'.json')).write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--cache',type=Path,default=ROOT/'data/allstar_sources');parser.add_argument('--fetch',action='store_true');args=parser.parse_args()
    if args.fetch:fetch(args.cache)
    result=collect(args.cache)
    print(f"올스타 {result['rows']}건 / {result['players']}명 / 선정 {result['selection_rows']}건 / MVP {result['mvp_rows']}건 / 미확인 제외 {result['unmatched_excluded']}건")
