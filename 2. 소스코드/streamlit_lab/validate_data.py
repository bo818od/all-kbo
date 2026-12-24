"""데이터 건수·ID·도메인 이상값을 검사합니다. 원본을 임의로 고치지 않습니다."""
import argparse
import json
from kbo.data import load_rows, PlayerRepository, META, number, innings_outs
from kbo.config import Settings

def validate(path=None,min_players=100):
    errors=[]; warnings=[]
    try:
        rows=load_rows(path); repo=PlayerRepository(path)
    except (ValueError,OSError) as exc:
        return {'ok':False,'errors':[str(exc)],'warnings':[]}
    if len(repo.players)<min_players:
        errors.append(f'고유 선수 {len(repo.players)}명: {min_players}명 미만')
    def safe_number(raw):
        try:
            return number(raw)
        except ValueError:
            return None
    for index,row in enumerate(rows,2):
        for key,raw in row.items():
            if key in META or not raw:
                continue
            try:
                val=number(raw)
                if val<0 and key!='WAR':
                    errors.append(f'{index}행 {key}: 음수 기록')
                if key=='IP':
                    innings_outs(raw)
                elif key not in ('AVG','OBP','SLG','OPS','ERA','WHIP','WAR','WPCT') and val!=int(val):
                    errors.append(f'{index}행 {key}: 정수가 아닌 개수')
                if key in ('AVG','OBP','WPCT') and not 0<=val<=1:
                    errors.append(f'{index}행 {key}: 0~1 범위 밖')
                if key in ('SLG','OPS') and val>5:
                    errors.append(f'{index}행 {key}: 비현실적 비율')
            except ValueError:
                errors.append(f'{index}행 {key}: 숫자 또는 이닝 표기 오류')
        if row.get('WPCT') and all(safe_number(row.get(k)) is not None for k in ('W','L','WPCT')):
            wins=number(row['W']);losses=number(row['L'])
            if wins+losses==0 or abs(wins/(wins+losses)-number(row['WPCT']))>.00051:
                errors.append(f'{index}행 WPCT: 승/(승+패)와 불일치')
        for lower,upper in [('H','AB'),('HR','H'),('AB','PA'),('W','G'),('SV','G'),('HLD','G')]:
            if safe_number(row.get(lower)) is not None and safe_number(row.get(upper)) is not None and safe_number(row[lower])>safe_number(row[upper]):
                errors.append(f'{index}행 {lower}가 {upper}보다 큼')
        if all(safe_number(row.get(k)) is not None for k in ('H','AB','AVG')) and number(row['AB'])>0:
            if abs(number(row['H'])/number(row['AB'])-number(row['AVG']))>.0011:
                warnings.append(f"{index}행 {row['name']}: AVG와 H/AB 차이 확인 필요")
        if all(safe_number(row.get(k)) is not None for k in ('OPS','OBP','SLG')):
            if abs(number(row['OPS'])-number(row['OBP'])-number(row['SLG']))>.0021:
                warnings.append(f"{index}행 {row['name']}: OPS와 OBP+SLG 차이 확인 필요")
    if len({r['season'] for r in rows})==1:
        warnings.append('확보한 공식 기록은 단일 시즌입니다. 다른 시즌을 임의로 채우지 않습니다.')
    if not any(r['profile_url'] for r in rows):
        warnings.append('원본에 출처 URL이 없습니다. 사용자 제공 데이터이며 실제 공식 기록 여부·이용권한을 확인해야 합니다.')
    return {'ok':not errors,'rows':len(rows),'unique_players':len(repo.players),
            'unique_player_season_team':len({(r['player_id'],r['season'],r['team']) for r in rows}),
            'unique_player_season_team_role':len({(r['player_id'],r['season'],r['team'],r['position_group']) for r in rows}),
            'errors':errors,'warnings':warnings}

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--csv'); parser.add_argument('--output')
    args=parser.parse_args(); result=validate(args.csv)
    content=json.dumps(result,ensure_ascii=False,indent=2)
    print(content)
    if args.output:
        from pathlib import Path
        Path(args.output).write_text(content,encoding='utf-8')
    raise SystemExit(0 if result['ok'] else 1)
