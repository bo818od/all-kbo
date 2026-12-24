"""프로필 대신 실제 포지션별 수비 출장 경기 수(G)의 통산 합계로 분류합니다."""
import csv,hashlib,json,re
from collections import defaultdict
from pathlib import Path
from .config import ROOT

POSITION_GROUPS=('투수','내야수','외야수','포수')
POSITION_MAP={'투수':'투수','포수':'포수','1루수':'내야수','2루수':'내야수','3루수':'내야수',
              '유격수':'내야수','좌익수':'외야수','중견수':'외야수','우익수':'외야수'}


def activity_range(repo,pid,profiles=None):
    years=[int(r['season']) for r in repo.players[pid]]
    start=min(years);end=max(years)
    # 입단 연도가 확인되면 CSV에서 오래된 시즌이 빠져 있어도 집계 기간 밖 이력을 확인합니다.
    debuts=[int(r['debut_year']) for r in repo.players[pid] if re.fullmatch(r'\d{4}',r.get('debut_year',''))]
    profile=(profiles or {}).get(pid.removeprefix('KBO-'),{})
    if str(profile.get('playerId'))==pid.removeprefix('KBO-'):
        match=re.match(r'^(\d{2})',profile.get('debut',''))
        if match:
            value=int(match[1]);debuts.append((1900 if value>=82 else 2000)+value)
    if debuts:start=min([start]+debuts)
    return start,end


def classify_positions(repo,records,complete_years,profiles=None):
    by_player=defaultdict(dict);invalid=set();years=set(map(int,complete_years))
    for row in records:
        pid=row.get('player_id')
        if pid not in repo.players:continue
        year=str(row.get('season',''));games=str(row.get('games',''));position=row.get('position')
        if not year.isdigit() or int(year) not in years or not games.isdigit() or position not in POSITION_MAP or not row.get('source_url'):
            invalid.add(pid);continue
        key=(int(year),position);previous=by_player[pid].get(key)
        # 같은 선수/시즌/포지션의 페이지 중복은 더하지 않습니다. 수치가 다르면 판정을 보류합니다.
        if previous and int(previous['games'])!=int(games):invalid.add(pid)
        by_player[pid][key]=row
    positions={};evidence={};excluded={}
    for pid in repo.players:
        rows=list(by_player[pid].values())
        if pid in invalid:excluded[pid]='수비 원자료 충돌 또는 이상값';continue
        if not rows:excluded[pid]='포지션별 수비 출장 수 미확인';continue
        start,end=activity_range(repo,pid,profiles)
        start=min([start]+[int(r['season']) for r in rows])
        if not set(range(start,end+1))<=years:
            excluded[pid]='통산 활동 기간의 수비 수집 범위 부족';continue
        totals=defaultdict(int)
        for row in rows:totals[row['position']]+=int(row['games'])
        maximum=max(totals.values())
        if maximum<=0:excluded[pid]='수비 출장 경기 없음';continue
        leaders=sorted(p for p,g in totals.items() if g==maximum)
        groups={POSITION_MAP[p] for p in leaders}
        if len(groups)!=1:excluded[pid]='최다 출장 포지션 동률로 분류 불가';continue
        group=next(iter(groups));positions[pid]=group
        evidence[pid]={'position':group,'leading_positions':leaders,'leading_games':maximum,
                       'position_games':dict(sorted(totals.items(),key=lambda x:(-x[1],x[0]))),
                       'career_start':start,'career_end':end,'source_url':rows[0]['source_url'],
                       'sources':[dict(row) for row in rows],
                       'scope':'수집 기간에 포함되는 확인된 통산 활동 이력의 포지션별 수비 G 합계. 지명타자·대타·대주자는 수비 포지션 아님.'}
    return positions,evidence,excluded


def load_dominant_positions(repo,data_dir=None):
    folder=Path(data_dir) if data_dir else ROOT/'data';path=folder/'fielding_games.csv';manifest_path=folder/'fielding_manifest.json'
    if not path.exists() or not manifest_path.exists():return {},{}
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'));raw=path.read_bytes()
    # 수집 실패·중간 파일을 프로필이나 마지막 포지션으로 대신 채우지 않습니다.
    if hashlib.sha256(raw).hexdigest()!=manifest.get('csv_sha256'):return {},{}
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    profiles_path=folder/'enrichment_sources/profiles.json'
    profiles=json.loads(profiles_path.read_text(encoding='utf-8-sig')) if profiles_path.exists() else {}
    positions,evidence,_=classify_positions(repo,rows,manifest.get('complete_years',[]),profiles)
    return positions,evidence
