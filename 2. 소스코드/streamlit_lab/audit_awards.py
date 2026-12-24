"""수상 원문·선수 ID·연도/팀을 대조하고 종합 표에 없는 신인왕을 별도 근거로 보완합니다."""
import argparse,csv,hashlib,json,re
from pathlib import Path
from bs4 import BeautifulSoup
from collect_enrichment import expanded_rows,clean,bind
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.teams import short_team,franchise
from sync_kbo_history import write_csv


def read(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def key(row):return row['player_id'],row['season'],row['award'],row['position']


def supplement_rookie(repo,raw,proof_folder=None):
    parsed=json.loads(raw)['parse'];soup=BeautifulSoup(parsed['text'],'html.parser')
    links={m[1] for a in soup.select('a[href]') if re.match(r'https?://(?:www\.)?koreabaseball\.com/',a['href'],re.I)
           for m in [re.search(r'[?&]playerId=(\d+)',a['href'],re.I)] if m}
    if links!={'52001'}:raise ValueError('보완 원문의 공식 선수 ID가 안현민과 일치하지 않습니다.')
    quote=next((p.get_text(' ',strip=True) for p in soup.select('p') if '2025년' in p.get_text() and '신인왕' in p.get_text()),'')
    if not quote:raise ValueError('2025년 신인왕 수상 문장을 확인하지 못했습니다.')
    pid=bind(repo,'안현민','KT','2025','외야수')
    if pid!='KBO-52001':raise ValueError('보완할 선수 ID/연도/팀을 확정하지 못했습니다.')
    # 수상 문장뿐 아니라 문서의 2025년 핵심 기록도 CSV와 교차 대조합니다.
    originals=[r for r in repo.players[pid] if r['season']=='2025' and r['position_group']=='Hitter']
    if len(originals)!=1:raise ValueError('2025년 원기록을 하나로 확정하지 못했습니다.')
    matched=False
    aliases={'경기':'G','타수':'AB','안타':'H','홈런':'HR'}
    for table in soup.select('table'):
        grid=expanded_rows(table)
        if not grid:continue
        headers=[clean(c).replace(' ','') for c in grid[0]]
        if not all(label in headers for label in aliases):continue
        for cells in grid[1:]:
            if not cells or clean(cells[0])!='2025':continue
            values={metric:clean(cells[headers.index(label)]).replace(',','') for label,metric in aliases.items()}
            if all(value==originals[0].get(metric) for metric,value in values.items()):matched=True
    if not matched:raise ValueError('2025년 경기/타수/안타/홈런이 CSV와 일치하지 않습니다.')
    digest=hashlib.sha256(raw).hexdigest();proof=(proof_folder or ROOT/'data/enrichment_sources')/(digest+'.json');proof.write_bytes(raw)
    source='https://ko.wikipedia.org/w/index.php?oldid='+str(parsed['revid'])
    row={'player_id':pid,'name':'안현민','season':'2025','award':'신인상','team':'KT','franchise':'KT','position':'외야수','source_url':source,'revision':str(parsed['revid'])}
    return row,{'title':'안현민 선수 문서 - 2025 신인왕 보완','source_url':source,'revision':parsed['revid'],
                'sha256':digest,'license':'CC BY-SA / 위키백과 원문 이용조건 확인','quote':quote,'binding':'공식 KBO ID 52001 + 2025 KT 경기/타수/안타/홈런 일치'}


def audit(supplement=None):
    repo=PlayerRepository();folder=ROOT/'data';rows=read(folder/'awards.csv');manifest=json.loads((folder/'enrichment_manifest.json').read_text(encoding='utf-8'))
    if supplement:
        row,source=supplement_rookie(repo,Path(supplement).read_bytes())
        if not any(key(r)==key(row) for r in rows):rows.append(row)
        manifest['sources']=[s for s in manifest['sources'] if s['title']!=source['title']]+[source]
        (folder/'award_supplements.json').write_text(json.dumps({'sources':[source]},ensure_ascii=False,indent=2),encoding='utf-8')
    expected={};unmatched=[];source_years={}
    for source in manifest['sources']:
        title=source['title']
        if title not in ('KBO MVP','KBO 신인상','KBO 골든글러브'):continue
        proof=folder/'enrichment_sources'/(source['sha256']+'.json');raw=proof.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=source['sha256']:raise ValueError('수상 원문 SHA256 불일치')
        parsed=json.loads(raw)['parse'];grid=expanded_rows(BeautifulSoup(parsed['text'],'html.parser').select('table.wikitable')[0]);headers=[clean(c) for c in grid[0]]
        award={'KBO MVP':'MVP','KBO 신인상':'신인상','KBO 골든글러브':'골든글러브'}[title];years=[]
        for cells in grid[1:]:
            year=clean(cells[0]) if cells else ''
            if not re.fullmatch(r'(19|20)\d{2}',year):continue
            years.append(int(year));items=[]
            if award=='골든글러브':
                for index,cell in enumerate(cells[1:],1):
                    match=re.fullmatch(r'(.+?)\s*\(([^)]+)\)',clean(cell))
                    if match:items.append((match[1].strip(),match[2].strip(),headers[index].replace(' ','')))
            elif award=='MVP':items=[(clean(cells[1]),clean(cells[2]),clean(cells[3]))]
            else:items=[(clean(cells[2]),clean(cells[1]),clean(cells[3]))]
            for name,team,position in items:
                pid=bind(repo,name,team,year,position)
                if not pid:unmatched.append({'name':name,'season':year,'award':award});continue
                expected[(pid,year,award,position)]={'team':short_team(team),'source_url':source['source_url']}
        source_years[award]=max(years)
    actual={key(r):r for r in rows};errors=[]
    if len(actual)!=len(rows):errors.append('수상 키 중복')
    for record,value in expected.items():
        if record not in actual:errors.append('원문 수상 누락: '+str(record))
        elif any(actual[record][field]!=value[field] for field in value):errors.append('원문 수상 불일치: '+str(record))
    supplements=set()
    for source in manifest['sources']:
        if source['title']!='안현민 선수 문서 - 2025 신인왕 보완':continue
        raw=(folder/'enrichment_sources'/(source['sha256']+'.json')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=source['sha256']:raise ValueError('신인왕 보완 원문 SHA256 불일치')
        row,_=supplement_rookie(repo,raw);supplements.add(key(row))
    if set(actual)-set(expected)-supplements:errors.append('원문에 연결되지 않은 수상 행')
    rookies=[r for r in rows if r['award']=='신인상'];years=[int(r['season']) for r in rookies]
    if set(years)!=set(range(1983,2026)) or len(years)!=43:errors.append('1983~2025 신인왕 연속 연도/중복 검사 실패')
    if errors:raise ValueError('; '.join(errors))
    rows.sort(key=lambda r:(r['award'],r['season'],r['position'],r['player_id']))
    fields=['player_id','name','season','award','team','franchise','position','source_url','revision']
    write_csv(folder/'awards.csv',rows,fields)
    manifest['awards']=len(rows);manifest['rookie_audit']='1983~2025 43명. 종합 표 1983~2024 + ID/시즌 핵심 기록을 대조한 안현민 문서로 2025 보완'
    (folder/'enrichment_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'ok':True,'awards':len(rows),'primary_source_rows_verified':len(expected),'rookie_awards':len(rookies),'rookie_years':[min(years),max(years)],
            'aggregate_table_ends':source_years,'supplemented_rookie_2025':'KBO-52001 안현민 KT','unmatched_excluded':unmatched,
            '2026':'수상자 원문 미확인 - 추정하지 않음','errors':errors}
    (folder/'awards_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--rookie-supplement',type=Path);args=parser.parse_args();audit(args.rookie_supplement)
