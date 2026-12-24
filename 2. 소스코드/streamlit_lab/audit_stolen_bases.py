"""도루 원문을 시즌 핵심 수치와 대조하고 누락값만 보완합니다. 빈칸은 0이 아닙니다."""
import argparse,csv,hashlib,json,re
from collections import defaultdict
from pathlib import Path
from bs4 import BeautifulSoup
from collect_enrichment import clean,expanded_rows
from collect_player_records import ALIASES
from kbo.config import ROOT
from kbo.data import PlayerRepository,load_rows
from sync_kbo_history import write_csv


def source_rows(payload):
    """KBO 팀만 포함된 연도 표와 그 표의 통산 요약을 따로 읽습니다."""
    from kbo.teams import short_team,LINEAGES
    teams={team for history in LINEAGES.values() for team in history}
    soup=BeautifulSoup(payload['parse']['text'],'html.parser')
    for table in soup.select('table'):
        grid=expanded_rows(table)
        if not grid:continue
        headers=[ALIASES.get(re.sub(r'\s+','',clean(c)),'') for c in grid[0]]
        if not {'season','team','SB','G','H','AB'}<=set(headers):continue
        annual=[];summary=None;foreign=False
        for cells in grid[1:]:
            row={key:clean(c).replace(',','') for key,c in zip(headers,cells) if key}
            if re.fullmatch(r'(19|20)\d{2}',row.get('season','')):
                if short_team(row.get('team')) in teams:annual.append(row)
                else:foreign=True
            elif row.get('season')=='통산':summary=row
        if annual:yield annual,summary,foreign


def verified_rows(repo,pid,payload):
    from kbo.teams import franchise
    output=[];conflicts=[]
    url='https://ko.wikipedia.org/w/index.php?oldid='+str(payload['parse']['revid'])
    for annual,summary,foreign in source_rows(payload):
        by_year=defaultdict(list)
        for row in annual:by_year[row['season']].append(row)
        matched={year:[r for r in repo.players[pid] if r['season']==year and r['position_group']=='Hitter'] for year in by_year}
        unique=all(len(parts)==len(matched[year])==1 and franchise(parts[0]['team'])==franchise(matched[year][0]['team']) for year,parts in by_year.items())
        aggregate_ok=False
        if unique and summary and not foreign:
            # 일부 시즌의 타수 오타가 있어도 통산 G/H/AB와 도루 합계까지 대조되는 경우에만 SB를 보완합니다.
            try:
                aggregate_ok=all(int(summary[k])==sum(int(rs[0][k]) for rs in matched.values()) for k in ('G','H','AB')) and int(summary['SB'])==sum(int(r['SB']) for r in annual)
                if int(summary['SB'])!=sum(int(r['SB']) for r in annual):conflicts.append({'player_id':pid,'reason':'원문 통산 도루와 시즌 도루 합계 불일치','summary':summary['SB'],'season_sum':sum(int(r['SB']) for r in annual),'source_url':url})
            except (ValueError,KeyError):pass
        for year,parts in by_year.items():
            if len(parts)!=1 or len(matched[year])!=1:continue
            source=parts[0];raw=matched[year][0]
            if franchise(source['team'])!=franchise(raw['team']) or not source.get('SB','').isdigit():continue
            try:mismatches=[k for k in ('G','H','AB') if not raw.get(k) or not source.get(k) or int(raw[k])!=int(source[k])]
            except ValueError:continue
            method='season_G_H_AB'
            if mismatches:
                if mismatches!=['AB'] or not aggregate_ok:
                    conflicts.append({'player_id':pid,'season':year,'reason':'시즌 핵심 수치 불일치: '+','.join(mismatches),'source_url':url});continue
                method='season_G_H_and_verified_career_G_H_AB_SB'
            output.append({'player_id':pid,'season':year,'position_group':'Hitter','metric':'SB','value':source['SB'],'source_url':url,'verification':method})
    return output,conflicts


def audit(cache=None,apply=False):
    repo=PlayerRepository()
    # 자동 적용된 보완값이 원본 대조에 섞이지 않도록 원본 CSV를 별도로 읽습니다.
    raw=load_rows(repo.path);raw_groups=defaultdict(list)
    for row in raw:raw_groups[row['player_id']].append(row)
    repo.players=raw_groups
    previous=list(csv.DictReader((ROOT/'data/season_supplements.csv').open(encoding='utf-8-sig',newline='')))
    merged={(r['player_id'],r['season'],r['position_group'],r['metric']):r for r in previous}
    paths=list((ROOT/'data/enrichment_sources').glob('player_*.json'))
    if cache:paths+=list(Path(cache).glob('*.json'))
    verified={};issues=[];sources=[]
    for path in paths:
        original=path.read_bytes();payload=json.loads(original)
        if not isinstance(payload,dict) or 'parse' not in payload:continue
        title=payload['parse']['title'];name=title.split(' (')[0]
        for pid in repo.ids_by_name(name):
            rows,conflicts=verified_rows(repo,pid,payload)
            if not rows:continue
            digest=hashlib.sha256(original).hexdigest();sources.append({'player_id':pid,'title':title,'revision':payload['parse']['revid'],'sha256':digest,'verified_seasons':len(rows)})
            if apply:(ROOT/'data/enrichment_sources'/('player_'+digest+'.json')).write_bytes(original)
            issues.extend(conflicts)
            for row in rows:
                key=(pid,row['season'],'Hitter','SB')
                if key in verified and verified[key]['value']!=row['value']:
                    issues.append({'player_id':pid,'season':row['season'],'reason':'서로 다른 원문의 도루 불일치','values':[verified[key]['value'],row['value']]});continue
                verified[key]=row
    added=[];known_conflicts=[]
    for key,row in verified.items():
        original=next(r for r in raw_groups[key[0]] if r['season']==key[1] and r['position_group']=='Hitter')
        existing=original.get('SB') or merged.get(key,{}).get('value','')
        if existing and existing!=row['value']:
            known_conflicts.append({'player_id':key[0],'season':key[1],'existing':existing,'source':row['value']});continue
        if not existing:
            added.append(row);merged[key]={k:v for k,v in row.items() if k!='verification'}
    report={'ok':not known_conflicts,'verified_sb_seasons':len(verified),'new_sb_seasons':len(added),'new_players':len({r['player_id'] for r in added}),'known_value_conflicts':known_conflicts,'source_issues':issues,'sources':sources,'added':added,'verification_rows':list(verified.values()),'policy':'핵심 수치·구단·연도 일치 행만 보완. 원문 요약과 시즌 합계 충돌 시 시즌별 검증값을 사용하고 충돌을 공개. 미확보 시즌은 0으로 추정하지 않음.'}
    if apply:
        write_csv(ROOT/'data/season_supplements.csv',list(merged.values()),['player_id','season','position_group','metric','value','source_url'])
        (ROOT/'data/stolen_bases_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--cache',type=Path);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    result=audit(args.cache,args.apply)
    print(f"도루 원문 대조 {result['verified_sb_seasons']}시즌 / 추가 {result['new_sb_seasons']}시즌 / 기존값 충돌 {len(result['known_value_conflicts'])}건")
    if not result['ok']:raise SystemExit(1)
