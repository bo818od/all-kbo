# -*- coding: utf-8 -*-
"""동명이인을 확인한 위키 제목에서 사진 URL·저작자·이용허락을 수집합니다.

사진을 임의로 다른 선수에 연결하지 않습니다. 이미지가 없는 선수는 건너뜁니다.
실행: python collect_photos.py --mapping data/wiki_photo_mapping.csv
"""
import argparse
import csv
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from kbo.config import ROOT
from kbo.collector import WikiClient
from kbo.catalog import read_optional_csv
from kbo.data import PlayerRepository


def plain(text):
    return html.unescape(re.sub('<[^>]+>','',text or ''))


def discover_mapping(output):
    """야구 선수 소개·유형이 확인된 문서만 사진 후보로 연결합니다. 동명이인 문서는 제외합니다."""
    repo=PlayerRepository();client=WikiClient();requested=[]
    for pid,rows in repo.players.items():
        name=rows[0]['name']
        requested.extend([(pid,name+' (야구 선수)'),(pid,name)])
    candidates={}
    for start in range(0,len(requested),40):
        batch=requested[start:start+40]
        data=client.request({'action':'query','prop':'extracts|pageprops','titles':'|'.join(title for _,title in batch),
                             'explaintext':1,'exintro':1,'redirects':1})
        query=data.get('query',{})
        aliases={r['from']:r['to'] for r in query.get('normalized',[])+query.get('redirects',[])}
        pages={page['title']:page for page in query.get('pages',[])}
        for pid,title in batch:
            resolved=title
            for _ in range(5):
                if resolved not in aliases:break
                resolved=aliases[resolved]
            page=pages.get(resolved,{})
            intro=page.get('extract','')
            if page.get('missing') or 'disambiguation' in page.get('pageprops',{}):continue
            if '야구' not in intro:continue
            group=repo.primary_group(pid)
            if group=='Pitcher' and '투수' not in intro:continue
            if group=='Hitter' and '투수' in intro:continue
            if group=='Hitter' and not any(word in intro for word in ('타자','내야수','외야수','포수','유격수','루수')):continue
            candidates.setdefault(pid,{'player_id':pid,'wiki_title':resolved})
    with Path(output).open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=['player_id','wiki_title'],lineterminator='\n');writer.writeheader();writer.writerows(candidates.values())
    return len(candidates)


def collect(mapping_path,output=None):
    mapping=read_optional_csv(mapping_path);repo=PlayerRepository();client=WikiClient()
    output=output or ROOT/'data/player_profiles.csv'
    fields=['player_id','photo_url','photo_source_url','photo_license','photo_credit','statiz_url','birth_date','position','official_player_id']
    profiles={r['player_id']:r for r in read_optional_csv(output)}
    fields=list(dict.fromkeys(fields+[key for profile in profiles.values() for key in profile]))
    collected=0
    for start in range(0,len(mapping),30):
        batch=mapping[start:start+30]
        for row in batch:
            if row['player_id'] not in repo.players:
                raise ValueError('수집 전 선수 ID를 확인하세요.')
        data=client.request({'action':'query','prop':'pageimages','titles':'|'.join(r['wiki_title'] for r in batch),
                             'piprop':'name|original','pilicense':'any'})
        pages=data.get('query',{}).get('pages',[])
        images={p['title']:p['pageimage'] for p in pages if p.get('pageimage')}
        if not images:
            continue
        info=client.request({'action':'query','prop':'imageinfo','titles':'|'.join('파일:'+f for f in images.values()),
                             'iiprop':'url|extmetadata','iiurlwidth':300})
        metadata={p['title'].split(':',1)[-1].replace(' ','_'):p for p in info.get('query',{}).get('pages',[])}
        for row in batch:
            filename=images.get(row['wiki_title'])
            if not filename:
                continue
            image=metadata.get(filename.replace(' ','_'),{}).get('imageinfo',[{}])[0]
            ext=image.get('extmetadata',{})
            license=plain(ext.get('LicenseShortName',{}).get('value'))
            if not (license.startswith('CC BY') or license in ('CC0','Public domain')):
                continue
            url=image.get('thumburl') or image.get('url','')
            source=image.get('descriptionurl','')
            if urlsplit(url).scheme!='https' or not source:
                continue
            profile={field:profiles.get(row['player_id'],{}).get(field,'') for field in fields}
            profile.update(player_id=row['player_id'],photo_url=url,photo_source_url=source,
                           photo_license=license,photo_credit=plain(ext.get('Artist',{}).get('value')))
            profiles[row['player_id']]=profile;collected+=1
    temporary=output.with_suffix('.tmp')
    with temporary.open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=fields,lineterminator='\n');writer.writeheader();writer.writerows(profiles.values())
    temporary.replace(output)
    result={'source':'한국어 위키백과 imageinfo / Wikimedia Commons','photo_references_collected':collected,
            'total_profiles':len(profiles),'binary_photos_downloaded':False,
            'note':'사진은 출처·저작자·라이선스가 확인된 원격 썸네일입니다. 인터넷 연결이 필요합니다.'}
    (ROOT/'data/photo_manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--mapping',default=str(ROOT/'data/wiki_photo_mapping.csv'))
    parser.add_argument('--discover',action='store_true',help='야구 선수 소개와 유형이 일치하는 위키 문서 후보 탐색')
    args=parser.parse_args()
    if args.discover:
        print('사진 후보 선수 문서:',discover_mapping(args.mapping))
    print(json.dumps(collect(args.mapping),ensure_ascii=False,indent=2))
