# -*- coding: utf-8 -*-
"""브라우저에서 저장한 공식 KBO HTML만 읽습니다. 사이트 자동 수집은 하지 않습니다."""
import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urljoin
from bs4 import BeautifulSoup
from kbo.config import ROOT
from kbo.data import HITTER_STATS, PITCHER_STATS, META, PlayerRepository
from sync_kbo_history import write_csv, numeric

SOURCE='KBO 공식 직접 확보'
FIELDS=list(dict.fromkeys(list(META)+list(HITTER_STATS)+list(PITCHER_STATS)))


def official_url(url):
    parsed=urlsplit(url)
    return parsed.scheme=='https' and parsed.hostname in ('www.koreabaseball.com','koreabaseball.com')


def parse_page(content,url):
    """기본기록은 현재 시즌, 통산기록은 정규시즌의 연도별 행만 가져옵니다."""
    if not official_url(url):
        raise ValueError('공식 KBO HTTPS 원문 URL이 필요합니다.')
    uid=parse_qs(urlsplit(url).query).get('playerId',[''])[0]
    if not uid.isdigit():raise ValueError('원문에 숫자 playerId가 필요합니다.')
    group='Pitcher' if 'PitcherDetail' in url else 'Hitter' if 'HitterDetail' in url else None
    if not group:raise ValueError('타자/투수 상세 페이지를 저장하세요.')
    soup=BeautifulSoup(content,'html.parser')
    def field(suffix):
        found=soup.select_one('[id$="'+suffix+'"]')
        return found.get_text(' ',strip=True) if found else ''
    name=field('lblName')
    if not name:raise ValueError('공식 선수 프로필을 찾을 수 없습니다.')
    total='Total.aspx' in url
    if total:
        selected=soup.select_one('select[id*="ddlSeries"] option[selected]')
        # 현재 기본값이 준플레이오프인 경우도 있어 반드시 명시적으로 검사합니다.
        if not selected or selected.get('value')!='0':
            raise ValueError('통산기록에서 KBO 정규시즌을 선택한 후 저장하세요. 포스트시즌은 합치지 않습니다.')
    records=soup.select_one('.player_records')
    if not records:raise ValueError('선수 기록 영역이 없습니다.')
    tables=records.select('table')
    output=[]
    def table_rows(table):
        headers=[x.get_text(' ',strip=True) for x in table.select('thead tr')[-1].select('th')]
        return [dict(zip(headers,[td.get_text(' ',strip=True) for td in tr.select('td')])) for tr in table.select('tbody tr') if len(tr.select('td'))==len(headers)]
    if total:
        for table in tables:
            if table.get('summary')=='통산기록':output.extend(table_rows(table))
    else:
        title=records.select_one('h6');match=re.search(r'\b(19|20)\d{2}\b',title.get_text() if title else '')
        if not match:raise ValueError('기록 시즌을 확인할 수 없습니다.')
        merged={}
        # 최근 10경기 표를 시즌 합계에 섞지 않습니다.
        for table in tables[:2]:
            rows=table_rows(table)
            if len(rows)!=1:raise ValueError('기본기록의 시즌 합계 표를 확인하세요.')
            merged.update(rows[0])
        merged['연도']=match[0];output=[merged]
    from kbo.catalog import CURRENT_TEAMS
    team_node=soup.select_one('#h4Team')
    profile_team=team_node.get_text(' ',strip=True) if team_node else ''
    current_team=next((team for team in CURRENT_TEAMS if profile_team==team or profile_team.startswith(team+' ')), '')
    primary='Pitcher' if '투수' in field('lblPosition') else 'Hitter'
    result=[]
    birthday=field('lblBirthday');birth=re.search(r'(\d{4})년\s*(\d{2})월\s*(\d{2})일',birthday)
    for item in output:
        year=item.get('연도','')
        if not year.isdigit():continue
        # 소속이 바뀌어도 ID는 그대로이며 팀별 원기록 행은 보존합니다.
        row={k:'' for k in FIELDS}
        row.update(player_id='KBO-'+uid,official_player_id=uid,name=name,season=year,
                   team=item.get('팀명',''),position_group=group,primary_group=primary,current_team=current_team,
                   birth_date='-'.join(birth.groups()) if birth else '',profile_url=url,
                   source_url=url,source_site=SOURCE,collected_at=datetime.now(timezone.utc).isoformat())
        if not row['team']:raise ValueError('팀명이 없습니다.')
        for key in HITTER_STATS if group=='Hitter' else PITCHER_STATS:
            if key in item:row[key]=numeric(item[key],key)
        result.append(row)
    if not result:raise ValueError('가져올 정규시즌 행이 없습니다.')
    img=soup.select_one('.player_basic .photo img')
    profile={'player_id':'KBO-'+uid,'official_player_id':uid,'name':name,
             'photo_url':urljoin(url,img.get('src','')) if img else '',
             'photo_source_url':url,'photo_license':'KBO·구단 권리 / 공식 프로필 원문 연결',
             'photo_credit':'KBO 공식 홈페이지','current_team':current_team,'primary_group':primary,'local_photo':'','position':field('lblPosition'),'birth_date':birthday}
    return result,profile


def import_page(path,url,output=ROOT/'data'):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    content=Path(path).read_bytes();rows,profile=parse_page(content,url)
    existing=PlayerRepository(output/'players.csv').rows if (output/'players.csv').exists() else []
    # 공식 HTML 추가 시에도 기존에 승인된 공개 보관본의 다른 선수/시즌을 보존합니다.
    merged={(r['player_id'],r['season'],r['team'],r['position_group']):r for r in existing}
    for r in rows:merged[(r['player_id'],r['season'],r['team'],r['position_group'])]=r
    # 이름 변경은 공식 ID를 기준으로 최신 프로필 이름에 연결합니다.
    for r in merged.values():
        if r['player_id']==profile['player_id'] and r['name']!=profile['name']:
            r['original_name']=r['name'];r['name']=profile['name']
    candidate=output/'players_candidate.csv'
    write_csv(candidate,sorted(merged.values(),key=lambda r:(r['player_id'],-int(r['season']),r['team'])),FIELDS)
    from validate_data import validate
    check=validate(candidate,min_players=0)
    if not check['ok']:candidate.unlink();raise ValueError(str(check['errors']))
    candidate.replace(output/'players.csv')
    profiles={}
    pp=output/'player_profiles.csv'
    if pp.exists():
        with pp.open(encoding='utf-8-sig',newline='') as f:
            profiles={p['player_id']:p for p in csv.DictReader(f) if p.get('player_id') in {r['player_id'] for r in merged.values()}}
    profile['local_photo']=profiles.get(profile['player_id'],{}).get('local_photo','')
    profiles[profile['player_id']]=profile
    write_csv(pp,list(profiles.values()),list(profile))
    proofs=output/'official_pages';proofs.mkdir(exist_ok=True)
    digest=hashlib.sha256(content).hexdigest();filename=digest+'.html'
    (proofs/filename).write_bytes(content)
    (proofs/(digest+'.json')).write_text(json.dumps({'source_url':url,'sha256':digest,'file':filename,'rows':len(rows),'scope':'정규시즌','imported_at':datetime.now(timezone.utc).isoformat()},ensure_ascii=False,indent=2),encoding='utf-8')
    return {'imported_rows':len(rows),'total_rows':len(merged),'unique_players':len({r['player_id'] for r in merged.values()})}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html',type=Path);parser.add_argument('--url',required=True);parser.add_argument('--output',type=Path,default=ROOT/'data')
    args=parser.parse_args();print(json.dumps(import_page(args.html,args.url,args.output),ensure_ascii=False,indent=2))
