"""출처의 선수 ID가 일치하는 생일만 보완합니다. 이름만 같은 사람은 연결하지 않습니다."""
import argparse,csv,json,re,hashlib
from datetime import date
from pathlib import Path
from bs4 import BeautifulSoup
from kbo.config import ROOT
from sync_kbo_history import write_csv


def collect(cache=None):
    path=ROOT/'data/players.csv'
    with path.open(encoding='utf-8-sig',newline='') as file:rows=list(csv.DictReader(file))
    ids={r['player_id'] for r in rows};metadata={};rejected=[]
    profiles_path=ROOT/'data/enrichment_sources/profiles.json'
    profiles=json.loads(profiles_path.read_text(encoding='utf-8-sig'))
    snapshot='https://raw.githubusercontent.com/PsyproLEE/KBO_statics/6e3c2ac50ea8cc3f6d206f736aaa6704e05ff1fa/web/public/data/players.json'
    def accept(pid,birth,source,proof):
        try:date.fromisoformat(birth)
        except ValueError:return
        if pid not in ids:return
        if pid in metadata and metadata[pid]['birth_date']!=birth:
            rejected.append({'player_id':pid,'reason':'생년월일 출처 불일치','source_url':source});return
        metadata[pid]={'player_id':pid,'birth_date':birth,'source_url':source,
                       'proof_path':str(proof.relative_to(ROOT)),'source_sha256':hashlib.sha256(proof.read_bytes()).hexdigest()}
    for uid,profile in profiles.items():
        match=re.fullmatch(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일',profile.get('birth',''))
        if match:accept('KBO-'+uid,'-'.join(f'{int(n):0{4 if i==0 else 2}d}' for i,n in enumerate(match.groups())),snapshot,profiles_path)
    paths=list((ROOT/'data/enrichment_sources').glob('*.json'))
    if cache:paths+=list(Path(cache).glob('*.json'))
    seen=set();new_proofs=ROOT/'data/metadata_sources'
    for proof in paths:
        raw=proof.read_bytes();digest=hashlib.sha256(raw).hexdigest()
        if digest in seen:continue
        seen.add(digest);payload=json.loads(raw)
        if not isinstance(payload,dict):continue
        data=payload.get('parse',{})
        if not data.get('text') or not data.get('revid'):continue
        soup=BeautifulSoup(data['text'],'html.parser');birth=soup.select_one('.bday')
        official=set()
        for a in soup.select('a[href]'):
            link=a['href']
            if re.match(r'https?://(?:www\.)?koreabaseball\.com/',link,re.I):
                match=re.search(r'[?&]playerId=(\d+)',link,re.I)
                if match:official.add('KBO-'+match[1])
        # 기사 본문의 다른 선수 생일이나 동명이인 문서를 섞지 않습니다.
        if len(official)!=1 or not birth:continue
        pid=next(iter(official))
        if pid not in ids:continue
        if not proof.is_relative_to(ROOT):
            new_proofs.mkdir(parents=True,exist_ok=True);proof=new_proofs/(digest+'.json');proof.write_bytes(raw)
        accept(pid,birth.get_text(strip=True),'https://ko.wikipedia.org/w/index.php?oldid='+str(data['revid']),proof)
    for row in rows:
        meta=metadata.get(row['player_id'])
        if not meta:continue
        if row.get('birth_date') and row['birth_date']!=meta['birth_date']:
            rejected.append({'player_id':row['player_id'],'reason':'기존 CSV와 불일치'});continue
        row['birth_date']=meta['birth_date'];row['birth_source_url']=meta['source_url']
    fields=list(dict.fromkeys(k for row in rows for k in row))
    write_csv(path,rows,fields)
    write_csv(ROOT/'data/player_metadata.csv',sorted(metadata.values(),key=lambda r:r['player_id']),['player_id','birth_date','source_url','proof_path','source_sha256'])
    report={'known_birth_dates':len(metadata),'players':len(ids),'unavailable':len(ids)-len(metadata),'rejected':rejected,
            'policy':'공개 보관본의 선수 ID 또는 위키백과 공식 KBO 선수 ID 링크와 .bday를 대조. 미확인 생일 추정 금지'}
    (ROOT/'data/player_metadata_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--cache',type=Path);args=parser.parse_args();collect(args.cache)
