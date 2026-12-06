# -*- coding: utf-8 -*-
"""STATIZ에서 내보낸 CSV를 검증하여 병합합니다. 미확인 API를 호출하지 않습니다.

예: python import_statiz.py seasons export.csv --source-url 'https://statiz.co.kr/...'
실제 선수 ID가 필요하며, 이름만 같다고 서로 다른 시즌의 선수를 합치지 않습니다.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import urlsplit
from kbo.config import ROOT
from kbo.data import PlayerRepository
from validate_data import validate

ALIASES={'선수ID':'player_id','선수 ID':'player_id','pcode':'player_id','선수명':'name','이름':'name',
         '연도':'season','년도':'season','시즌':'season','팀':'team','구단':'team','유형':'position_group',
         '경기':'G','타석':'PA','타수':'AB','득점':'R','안타':'H','2루타':'2B','3루타':'3B','홈런':'HR',
         '타점':'RBI','도루':'SB','볼넷':'BB','삼진':'SO','타율':'AVG','출루율':'OBP','장타율':'SLG',
         '승':'W','패':'L','세이브':'SV','홀드':'HLD','이닝':'IP','평균자책점':'ERA',
         '타자ID':'batter_id','투수ID':'pitcher_id'}


def read_export(path):
    raw=Path(path).read_bytes()
    try:
        content=raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        content=raw.decode('cp949')
    rows=[]
    for row in csv.DictReader(io.StringIO(content)):
        if None in row or any(v is None for v in row.values()):
            raise ValueError('CSV 열 수가 맞지 않습니다.')
        rows.append({ALIASES.get(k.strip(),k.strip()):v.strip() for k,v in row.items()})
    if not rows:
        raise ValueError('입력 CSV에 데이터가 없습니다.')
    return rows


def statiz_url(url):
    parts=urlsplit(url)
    if parts.scheme!='https' or parts.hostname not in ('statiz.co.kr','www.statiz.co.kr'):
        raise ValueError('출처는 https://statiz.co.kr 또는 www.statiz.co.kr 원문 URL이어야 합니다.')
    return url


def canonical_id(value,known_ids=()):
    # 같은 선수의 ID는 시즌이 바뀌어도 유지합니다. 명시적 기존 ID 매핑도 허용합니다.
    if value in known_ids:
        return value
    if value.isdigit():
        return 'STATIZ-'+value
    if value.startswith('STATIZ-') and value[7:].isdigit():
        return value
    raise ValueError('실제 STATIZ 선수 ID 또는 검증된 기존 player_id가 필요합니다. 이름으로 ID를 만들지 않습니다.')


def atomic_csv(path,rows,fields):
    temporary=path.with_suffix('.tmp')
    with temporary.open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=fields,lineterminator='\n');writer.writeheader();writer.writerows(rows)
    return temporary


def import_export(kind,input_path,source_url,data_dir=None,dry_run=False,replace=False):
    data_dir=Path(data_dir or ROOT/'data')
    if data_dir.resolve()==(ROOT/'data').resolve():
        raise ValueError('운영 화면은 KBO 공식 기록만 허용합니다. STATIZ 자료는 별도 테스트/보관 폴더에만 가져오세요.')
    source_url=statiz_url(source_url)
    incoming=read_export(input_path)
    repo=PlayerRepository(data_dir/'players.csv')
    target=data_dir/('players.csv' if kind=='seasons' else 'matchups.csv')
    from kbo.catalog import read_optional_csv
    previous=read_optional_csv(target)
    if kind=='seasons':
        fields=list(repo.rows[0])+[k for k in ('source_site','source_url') if k not in repo.rows[0]]
        required={'player_id','name','season','team','position_group'}
        keys=('player_id','season','team')
    elif kind=='matchups':
        fields=['batter_id','pitcher_id','season','PA','AB','H','HR','BB','SO','source_url','source_site']
        required={'batter_id','pitcher_id','season','PA','AB','H'}
        keys=('batter_id','pitcher_id','season')
    else:
        raise ValueError('kind는 seasons 또는 matchups입니다.')
    seen=set();cleaned=[]
    for original in incoming:
        if not required.issubset(original):
            raise ValueError('필수 열 누락: '+', '.join(sorted(required-set(original))))
        row={field:original.get(field,'') for field in fields}
        row['source_site']='STATIZ';row['source_url']=statiz_url(original.get('source_url') or source_url)
        if not row['season'].isdigit():
            raise ValueError('시즌은 연도 숫자여야 합니다. 통산·합계 행은 시즌별 자료와 분리하세요.')
        if kind=='seasons':
            row['player_id']=canonical_id(row['player_id'],repo.players)
            row['position_group']={'타자':'Hitter','투수':'Pitcher'}.get(row['position_group'],row['position_group'])
            if row['position_group'] not in ('Hitter','Pitcher'):
                raise ValueError('position_group은 타자/Hitter 또는 투수/Pitcher입니다.')
        else:
            for key in ('batter_id','pitcher_id'):
                row[key]=canonical_id(row[key],repo.players)
                if row[key] not in repo.players:
                    raise ValueError('상대전적보다 먼저 두 선수의 시즌 기록을 가져오세요.')
            if repo.players[row['batter_id']][0]['position_group']!='Hitter' or repo.players[row['pitcher_id']][0]['position_group']!='Pitcher':
                raise ValueError('상대전적의 타자/투수 ID가 뒤바뀌었습니다.')
            try:
                pa,ab,h=(int(row[k]) for k in ('PA','AB','H'))
                if not 0<=h<=ab<=pa:
                    raise ValueError()
                for key in ('HR','BB','SO'):
                    if row[key] and (not row[key].isdigit() or (key=='HR' and int(row[key])>h)):
                        raise ValueError()
            except ValueError:
                raise ValueError('상대전적의 PA/AB/H/HR 등 개수를 확인하세요.') from None
        identity=tuple(row[k] for k in keys)
        if identity in seen:
            raise ValueError('입력 안에 중복 선수·시즌 기록이 있습니다: '+str(identity))
        seen.add(identity);cleaned.append(row)
    merged={} if replace else {tuple(row[k] for k in keys):{field:row.get(field,'') for field in fields} for row in previous}
    merged.update({tuple(row[k] for k in keys):row for row in cleaned})
    rows=list(merged.values())
    temp=atomic_csv(target,rows,fields)
    try:
        if kind=='seasons':
            result=validate(temp)
            if not result['ok']:
                raise ValueError('; '.join(result['errors'][:5]))
        report={'kind':kind,'incoming_rows':len(cleaned),'total_rows':len(rows),
                'unique_players':len({r['player_id'] for r in rows}) if kind=='seasons' else len(repo.players),
                'input_sha256':hashlib.sha256(Path(input_path).read_bytes()).hexdigest(),
                'source_url':source_url,'replace':replace,'mode':'검증된 사용자 CSV 가져오기','dry_run':dry_run}
        if not dry_run:
            backups=data_dir/'backups';backups.mkdir(exist_ok=True)
            if target.exists():
                digest=hashlib.sha256(target.read_bytes()).hexdigest()[:16]
                backup=backups/(target.stem+'-'+digest+'.csv')
                if not backup.exists():
                    backup.write_bytes(target.read_bytes())
            temp.replace(target)
            (data_dir/('statiz_'+kind+'_import.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        return report
    finally:
        if temp.exists():
            temp.unlink()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind',choices=['seasons','matchups']);parser.add_argument('input')
    parser.add_argument('--replace',action='store_true',help='기존 자료를 백업하고 교체 (seasons는 100명 이상 필수)')
    parser.add_argument('--source-url',required=True);parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    try:
        result=import_export(args.kind,args.input,args.source_url,dry_run=args.dry_run,replace=args.replace)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError) as exc:
        parser.exit(1,'가져오기 실패: '+str(exc)+'\n')
