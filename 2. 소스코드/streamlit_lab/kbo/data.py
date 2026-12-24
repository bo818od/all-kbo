"""CSV를 사실의 원본으로 사용합니다. 비어 있는 기록은 0으로 바꾸지 않습니다."""
import csv
import hashlib
import math
from collections import defaultdict
from pathlib import Path
from .config import Settings

META = ('player_id', 'name', 'season', 'team', 'position_group', 'bats_throws',
        'birth_date', 'birth_source_url', 'debut_year', 'profile_url', 'source_url', 'source_site', 'collected_at', 'snapshot_url', 'official_player_id', 'primary_group', 'original_name', 'quality_notes', 'current_team','supplement_source_url')
HITTER_STATS = ('G','PA','AB','R','H','2B','3B','HR','RBI','SB','BB','SO','AVG','OBP','SLG','OPS','WAR','HBP','SF','IBB')
PITCHER_STATS = ('G','GS','W','L','WPCT','SV','HLD','IP','ERA','WHIP','SO','BB','H','HR','WAR','ER')
LABELS = {'홈런':'HR','타율':'AVG','타점':'RBI','안타':'H','도루':'SB','출루율':'OBP',
          '장타율':'SLG','평균자책점':'ERA','방어율':'ERA','이닝':'IP','세이브':'SV',
          '홀드':'HLD','승률':'WPCT','승리':'W','승수':'W','승':'W','패배':'L','패수':'L','패':'L','투구이닝':'IP','탈삼진':'SO','경기':'G','삼진':'SO','볼넷':'BB',
          '득점':'R','타석':'PA','타수':'AB','선발':'GS','사구':'HBP','몸에맞는공':'HBP','희생플라이':'SF','자책점':'ER'}

class DataError(ValueError):
    pass

def load_rows(path=None):
    path = Path(path or Settings().csv_path)
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'player_id','name','season','team','position_group','HR','AVG','W','ERA'}
        if not required.issubset(reader.fieldnames or []):
            raise DataError('CSV 필수 열이 없습니다.')
        rows = []
        for line, row in enumerate(reader, 2):
            if None in row or any(v is None for v in row.values()):
                raise DataError(f'{line}행의 열 개수가 올바르지 않습니다.')
            rows.append({k:v.strip() for k,v in row.items()})
    return rows

def number(value):
    if value in ('', None):
        return None
    value = float(value)
    if not math.isfinite(value):
        raise ValueError('유한한 숫자가 아닙니다.')
    return value

def innings_outs(value):
    """야구의 40.1이닝은 40과 1/3이닝입니다. 소수 산술을 쓰지 않습니다."""
    if not value:
        return None
    whole, _, fraction = str(value).partition('.')
    if not whole.isdigit() or fraction not in ('','0','1','2'):
        raise ValueError('이닝 끝자리는 0, 1, 2만 가능합니다.')
    return int(whole)*3 + int(fraction or 0)

def pitching_win_percentage(wins,losses):
    """무승부·승패 없는 등판은 분모에 넣지 않습니다. 무결정은 승률 미확인입니다."""
    wins=number(wins);losses=number(losses)
    if wins is None or losses is None or wins<0 or losses<0 or wins+losses==0:return None
    return wins/(wins+losses)


def fingerprint(path=None):
    return hashlib.sha256(Path(path or Settings().csv_path).read_bytes()).hexdigest()

def repository_fingerprint(path=None):
    """목록 캐시는 시즌 보완 자료를 추가했을 때도 새 저장소를 읽어야 합니다."""
    from .config import ROOT
    h=hashlib.sha256(Path(path or Settings().csv_path).read_bytes())
    p=ROOT/'data/season_supplements.csv'
    if p.exists():h.update(p.read_bytes())
    return h.hexdigest()

class PlayerRepository:
    def __init__(self, path=None):
        self.path = Path(path or Settings().csv_path)
        self.rows = load_rows(self.path)
        # 보완 수치는 원본의 빈칸에만 적용합니다. 원문 값과 수집 출처를 덮어쓰지 않습니다.
        from .config import ROOT
        supplements=ROOT/'data/season_supplements.csv'
        if supplements.exists():
            with supplements.open(encoding='utf-8-sig',newline='') as file:
                index={(r['player_id'],r['season'],r['position_group']):[] for r in self.rows}
                for item in csv.DictReader(file):
                    key=(item['player_id'],item['season'],item['position_group'])
                    if key in index:index[key].append(item)
            for row in self.rows:
                for item in index.get((row['player_id'],row['season'],row['position_group']),[]):
                    metric=item['metric']
                    if metric in HITTER_STATS+PITCHER_STATS and not row.get(metric) and item['value'].isdigit():
                        row[metric]=item['value'];row['supplement_source_url']=item['source_url']
        # 예전 CSV에도 승·패가 있으면 승률을 표시할 수 있습니다. 원래 승·패는 유지합니다.
        for row in self.rows:
            if row['position_group']=='Pitcher' and not row.get('WPCT'):
                value=pitching_win_percentage(row.get('W'),row.get('L'))
                row['WPCT']=f'{value:.3f}' if value is not None else ''
        # 보완 열이 일부 선수에게만 생겨도 모든 행의 스키마는 같게 유지합니다.
        fields=list(dict.fromkeys(key for row in self.rows for key in row))
        self.rows=[{key:row.get(key,'') for key in fields} for row in self.rows]
        self.players = defaultdict(list)
        seen = set()
        identities = {}
        for row in self.rows:
            pid = row['player_id']
            if not pid or not row['name'] or row['position_group'] not in ('Hitter','Pitcher'):
                raise DataError('선수 ID/이름/포지션을 확인하세요.')
            if not row['season'].isdigit() or not row['team']:
                raise DataError('시즌과 팀을 확인하세요.')
            # 같은 ID의 여러 시즌은 허용하지만, 같은 시즌 행의 중복은 허용하지 않습니다.
            record_key = (pid,row['season'],row['team'],row['position_group'])
            if record_key in seen:
                raise DataError(f'중복 선수·시즌·팀: {record_key}')
            seen.add(record_key)
            identity = (row['name'],)
            if pid in identities and identities[pid] != identity:
                raise DataError(f'동일 ID에 다른 선수가 연결되었습니다: {pid}')
            identities[pid] = identity
            self.players[pid].append(row)
        for rows in self.players.values():
            rows.sort(key=lambda r:(int(r['season']),r['team']))

    def text(self, pid):
        rows = self.players[pid]
        first = rows[0]
        lines = [f"선수 ID: {pid} / 이름: {first['name']} / 포지션: {self.primary_group(pid)} "
                 f"({'타자' if self.primary_group(pid)=='Hitter' else '투수'})"]
        # 생일도 CSV에서 확인된 값과 출처만 검색 문서에 넣습니다.
        births={r.get('birth_date') for r in rows if r.get('birth_date')}
        if len(births)==1:
            birth=next(iter(births))
            source=next((r.get('birth_source_url') for r in rows if r.get('birth_source_url')),'data/players.csv')
            lines.append(f'생년월일: {birth} / 생일 출처: {source}')
        for row in rows:
            stats = HITTER_STATS if row['position_group']=='Hitter' else PITCHER_STATS
            fields = ' / '.join(f'{key}={row[key]}' for key in stats if row.get(key))
            lines.append(f"{row['season']}시즌 / {'타격' if row['position_group']=='Hitter' else '투구'} 기록 / 팀: {row['team']} / {fields}")
        return '\n'.join(lines)

    def primary_group(self,pid):
        rows=self.players[pid]
        return rows[0].get('primary_group') or rows[-1]['position_group']

    def source(self, pid):
        return {'id':pid,'player_id':pid,'title':f"{self.players[pid][0]['name']} 선수 CSV 기록",
                'url':'data/players.csv','source_type':'선수 메타데이터','text':self.text(pid)}

    def ids_by_name(self, name):
        return [pid for pid,rows in self.players.items() if rows[0]['name']==name]
