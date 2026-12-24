"""고교·투타·지명 데이터의 원문, 고정 ID와 게임 사용 범위를 점검합니다."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from kbo.config import ROOT
from kbo.data import PlayerRepository
from kbo.career import career_data
from kbo.traits import condition_values


def validate():
    repo=PlayerRepository();data=career_data(repo)
    manifest=json.loads((ROOT/'data/player_traits_manifest.json').read_text(encoding='utf-8'))
    with (ROOT/'data/player_traits.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    errors=[];proofs={}
    for row in rows:
        path=ROOT/row['proof_path']
        if row['player_id'] not in repo.players:errors.append('존재하지 않는 선수 ID: '+row['player_id'])
        if not path.exists():errors.append('원문 없음: '+row['proof_path']);continue
        if row['proof_path'] not in proofs:proofs[row['proof_path']]=hashlib.sha256(path.read_bytes()).hexdigest()
        if proofs[row['proof_path']]!=row['source_sha256']:errors.append('원문 해시 불일치: '+row['proof_path'])
        if not row['source_url'] or not row['evidence']:errors.append('출처 또는 근거 누락: '+row['player_id'])
    keys={(r['player_id'],r['attribute'],r['value']) for r in rows}
    if len(keys)!=len(rows):errors.append('중복 속성 행')
    if len(rows)!=manifest['rows']:errors.append('명세의 행 수 불일치')
    for proof in manifest['school_aliases']:
        if proof.get('proof_path'):
            path=ROOT/proof['proof_path']
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=proof['sha256']:errors.append('학교 약칭 원문 해시 불일치')
    for r in manifest.get('ambiguous_draft_claims_held',[]):
        if (r['player_id'],r['attribute'],r['value']) in keys:errors.append('보류한 드래프트 값이 다시 포함됨')
    schools=[r for r in rows if r['attribute']=='high_school']
    ambiguous=[r for r in schools if r['value'] in data.ambiguous_school_names]
    for r in ambiguous:
        if r['value'] in condition_values(repo,data,r['player_id'],'high_school'):errors.append('동명 학교가 게임 판정에 포함됨')
    profiles=json.loads((ROOT/'data/enrichment_sources/profiles.json').read_text(encoding='utf-8-sig'))
    for r in rows:
        if r['proof_path']=='data/enrichment_sources/profiles.json':
            uid=r['player_id'].removeprefix('KBO-')
            if str(profiles.get(uid,{}).get('playerId'))!=uid:errors.append('공식 프로필 고정 ID 불일치')
    resolved={pid for pid in repo.players if condition_values(repo,data,pid,'high_school')}
    # 자료가 확인됐어도 출제 목록에서 제외한 속성은 게임에서 사용 중이라고 보고하지 않습니다.
    from kbo.grid import condition_catalog
    school_conditions={c['value'] for c in condition_catalog(repo)[1] if c.get('attribute')=='high_school'}
    usable={pid for pid in resolved if condition_values(repo,data,pid,'high_school')&school_conditions}
    return {'ok':not errors,'errors':errors,'trait_rows':len(rows),'trait_players':len({r['player_id'] for r in rows}),
            'school_rows':len(schools),'school_players':len({r['player_id'] for r in schools}),
            'canonical_school_names':len({r['value'] for r in schools}),'verified_proof_files':len(proofs),
            'school_players_with_resolved_names':len(resolved),'bingo_usable_school_players':len(usable),'ambiguous_school_rows_excluded_from_bingo':len(ambiguous),
            'ambiguous_school_names':dict(Counter(r['value'] for r in ambiguous)),
            'held_draft_rows':len(manifest.get('ambiguous_draft_claims_held',[])),
            'held_draft_players':len({r['player_id'] for r in manifest.get('ambiguous_draft_claims_held',[])}),
            'scope':'확보한 원문의 SHA256·고정 ID·중복·학교 약칭 근거·동명 학교 제외 검사. 모든 선수의 실제 학력을 새 공식 전수 수집으로 재확인한 것은 아님. 재지명/동명이인 미확인 값은 보류.'}


if __name__=='__main__':
    result=validate();target=ROOT/'docs/high_school_validation.json'
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['ok'] else 1)
