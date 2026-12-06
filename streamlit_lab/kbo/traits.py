"""선수 속성 이름과 출처를 화면에서 같은 형식으로 표시합니다."""
TRAIT_LABELS={'throws':'투구 손','bats':'타석','bats_throws':'투타 조합','high_school':'출신 고등학교','draft_round':'드래프트 라운드'}


def condition_values(repo,data,pid,attribute):
    """단일 투구 손은 투수, 단일 타석은 타자만 판정합니다. 조합은 두 값 모두 확인해야 합니다."""
    if attribute=='throws' and repo.primary_group(pid)!='Pitcher':return set()
    if attribute=='bats' and repo.primary_group(pid)!='Hitter':return set()
    if attribute=='high_school':
        # 지역이 확인되지 않은 동명 학교는 원자료에 보존하되 게임 정답으로 추정하지 않습니다.
        return data.traits[pid][attribute]-getattr(data,'ambiguous_school_names',set())
    if attribute=='bats_throws':
        throws=data.traits[pid]['throws'];bats=data.traits[pid]['bats']
        return {next(iter(throws))+next(iter(bats))} if len(throws)==len(bats)==1 else set()
    return data.traits[pid][attribute]


def evidence_rows(data,pid):
    return [{'항목':TRAIT_LABELS.get(row['attribute'],row['attribute']),
             '확인 값':'1라운드' if row['attribute']=='draft_round' else row['value'],
             '출처':row['source_url']} for row in data.trait_sources[pid]]
