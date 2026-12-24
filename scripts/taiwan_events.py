import json, re, urllib.request, urllib.robotparser, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from html import unescape
import hashlib
CITIES = '臺北市 新北市 基隆市 桃園市 新竹市 新竹縣 苗栗縣 臺中市 彰化縣 南投縣 雲林縣 嘉義市 嘉義縣 臺南市 高雄市 屏東縣 宜蘭縣 花蓮縣 臺東縣 澎湖縣 金門縣 連江縣'.split()
URL = 'https://kktix.com/events.atom'
AGENT = 'LinkverseEvents/1.0'
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT}), timeout=25) as response:
        return response.read(25000000)
def classify(title, description):
    text = title + ' ' + description
    rules = [
        ('social', 'book-club', 'books-authors', ['讀書會','共讀']),
        ('social', 'language-exchange', 'language', ['語言交換','語言交流']),
        ('social', 'games-hobby', 'games', ['桌遊','棋藝']),
        ('social', 'mixer-meetup', 'business', ['創業','財商','商務交流',' networking']),
        ('social', 'mixer-meetup', 'wellness', ['羽球','匹克球','健走','運動','瑜珈']),
        ('social', 'mixer-meetup', 'nature-outdoors', ['登山','露營','健行']),
        ('social', 'food-drink', 'food-drink', ['聚餐','餐敘','美食']),
        ('workshop', None, 'craft', ['手作','工藝']),
        ('talk', None, 'education', ['講座','分享會']),
        ('workshop', None, 'education', ['課程','工作坊']),
        ('exhibition', None, 'visual-art', ['展覽','藝展']),
        ('performance', None, 'music', ['音樂會','演唱會']),
    ]
    for parent, child, topic, words in rules:
        if any(word in text for word in words):
            return [[parent, child] if child else [parent]], [topic]
    return [], []

def merge_events(old, fresh):
    merged = {}
    for event in old + fresh:
        if event.get('region') not in CITIES: continue
        try:
            if datetime.fromisoformat(event['start_time']) <= datetime.now(timezone.utc): continue
        except (ValueError, KeyError, TypeError): continue
        key = (re.sub(r'\s+', '', event.get('title','')).casefold(), datetime.fromisoformat(event['start_time']).astimezone(timezone.utc).isoformat(), event['region'])
        if key in merged:
            event = {**merged[key], **event, 'sources': sorted(set(merged[key].get('sources', []) + event.get('sources', [])))}
        merged[key] = event
    return sorted(merged.values(), key=lambda e: datetime.fromisoformat(e['start_time']))

def collect_kktix():
    robots = urllib.robotparser.RobotFileParser('https://kktix.com/robots.txt')
    robots.parse(get(robots.url).decode().splitlines())
    if not robots.can_fetch(AGENT, URL):
        raise RuntimeError('Feed not permitted by robots.txt')
    root = ET.fromstring(get(URL))
    ns = {'a':'http://www.w3.org/2005/Atom'}
    events = []
    for entry in root.findall('a:entry', ns):
        title = entry.findtext('a:title', '', ns)
        content = entry.findtext('a:content', '', ns) or entry.findtext('a:summary', '', ns)
        plain = unescape(re.sub('<[^>]+>', ' ', content)).replace('台','臺')
        city = next((c for c in CITIES if c in plain), None)
        start = re.search(r'(20\d\d)[/-](\d{1,2})[/-](\d{1,2})\s*(?:\([^)]*\)\s*)?(\d{1,2}):(\d{2})', plain)
        link = next((l.get('href') for l in entry.findall('a:link',ns) if l.get('rel','alternate')=='alternate'), None)
        if not (city and start and title and link and link.startswith('https://')): continue
        try:
            y,m,d,h,minute = map(int,start.groups())
            dt = datetime.fromisoformat(f'{y:04}-{m:02}-{d:02}T{h:02}:{minute:02}:00+08:00')
        except ValueError: continue
        if dt <= datetime.now(timezone.utc): continue
        types, topics = classify(title, plain)
        events.append({'id':hashlib.sha256(link.encode()).hexdigest()[:24],'title':title,'start_time':dt.isoformat(),'location':city,'region':city,'url':link,'sources':['KKTIX'],'types':types,'topics':topics,'summary':'','more':False})
    return events

def collect_culture():
    url = 'https://cloud.culture.tw/frontsite/trans/SearchShowAction.do?method=doFindTypeJ&category=all'
    rows = []
    for category in (7, 19, 200, 13, 11, 4, 1, 2, 3, 5, 6, 8, 14, 15, 17):
        try:
            batch = json.loads(get(url.replace('category=all', 'category=' + str(category))))
            if not isinstance(batch, list):
                raise ValueError('Unexpected feed format')
            rows.extend(batch)
            print('Culture category', category, len(batch))
        except Exception as exc:
            print('Culture category failed', category, str(exc))
    events = []
    fallback = {'1':('performance','music'),'2':('performance','theater'),'3':('performance','dance'),'4':('social','family-kids'),'5':('performance','music'),'6':('exhibition','visual-art'),'7':('talk','education'),'8':('screening','film'),'17':('performance','music'),'19':('workshop','education'),'200':('social','books-authors')}
    for row in rows:
        title = row.get('title') or row.get('titile')
        if not title: continue
        for show in row.get('showInfo') or row.get('showinfo') or []:
            address = str(show.get('location') or '').replace('台','臺')
            city = next((c for c in CITIES if c in address), None)
            if not city: continue
            try:
                dt = datetime.fromisoformat(str(show.get('time','')).replace('/','-'))
                if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc) - __import__('datetime').timedelta(hours=8)
                if dt <= datetime.now(timezone.utc): continue
            except ValueError: continue
            link = next((u for u in [row.get('sourceWebPromote'),row.get('webSales')] if isinstance(u,str) and u.startswith(('https://','http://'))), 'https://data.gov.tw/dataset/6478')
            types, topics = classify(title, str(row.get('descriptionFilterHtml') or ''))
            if not types and str(row.get('category')) in fallback:
                t, topic = fallback[str(row['category'])]
                types, topics = [[t]], [topic]
            event_id = hashlib.sha256((str(row.get('UID') or title)+dt.isoformat()+address).encode()).hexdigest()[:24]
            events.append({'id':event_id,'title':title,'start_time':dt.isoformat(),'location':address,'region':city,'url':link,'sources':['文化部開放資料'],'types':types,'topics':topics,'summary':'','more':False})
    return events

def collect_city_api(base, city, source):
    events = []
    for page in range(1, 11):
        req = urllib.request.Request(base + '?page=' + str(page), headers={'User-Agent':AGENT,'Accept':'application/json'})
        with urllib.request.urlopen(req, timeout=20) as response:
            payload = json.load(response)
        rows = payload.get('data', [])
        if not isinstance(rows, list): raise ValueError('Unexpected city API response')
        if not rows: break
        for row in rows:
            title = row.get('title') or row.get('name')
            start = row.get('begin') or row.get('start') or row.get('start_time')
            if not title or not start: continue
            try:
                dt = datetime.fromisoformat(str(start).replace('/','-'))
                if dt.tzinfo is None: dt = dt.replace(tzinfo=__import__('datetime').timezone(__import__('datetime').timedelta(hours=8)))
                if dt <= datetime.now(timezone.utc): continue
            except (ValueError, TypeError): continue
            link = row.get('url') or row.get('official_site')
            if not isinstance(link,str) or not link.startswith(('https://','http://')): continue
            address = row.get('address') or row.get('location') or city
            types, topics = classify(title, str(row.get('description') or ''))
            events.append({'id':hashlib.sha256((source+str(row.get('id') or link)+dt.isoformat()).encode()).hexdigest()[:24],'title':title,'start_time':dt.isoformat(),'location':str(address),'region':city,'url':link,'sources':[source],'types':types,'topics':topics,'summary':'','more':False})
        if len(rows) >= payload.get('total', 0) or page * len(rows) >= payload.get('total', 0): break
    return events

def collect_taipei():
    return collect_city_api('https://travel.taipei/open-api/zh-tw/Events/Activity','臺北市','臺北旅遊網')

def collect_taoyuan():
    return collect_city_api('https://travel.tycg.gov.tw/open-api/zh-tw/Event/Calendar','桃園市','桃園觀光旅遊網')

# Search request and response mapping adapted from OnStage TW contributors (MIT).
# See LICENSE-OnStage.txt. https://github.com/takalawang/onstage
def collect_accupass():
    import time
    url = 'https://api.accupass.com/v3/search/SearchEvents'
    robots = urllib.robotparser.RobotFileParser('https://api.accupass.com/robots.txt')
    robots.parse(get(robots.url).decode().splitlines())
    if not robots.can_fetch(AGENT, url):
        raise RuntimeError('ACCUPASS search disallowed by robots.txt')
    names = 'Taipei City|New Taipei City|Keelung City|Taoyuan City|Hsinchu City|Hsinchu County|Miaoli County|Taichung City|Changhua County|Nantou County|Yunlin County|Chiayi City|Chiayi County|Tainan City|Kaohsiung City|Pingtung County|Yilan County|Hualien County|Taitung County|Penghu County|Kinmen County|Lienchiang County'.split('|')
    cities = dict(zip(names, CITIES))
    events = {}
    for keyword in ('桌遊','讀書會','語言交換','交流','創業','財商','羽球','匹克球','登山','露營','聚餐','手作','健康','運動'):
        for page in range(2):
            body = {'categoryTypeList':[], 'simpleEventPlaceTypeList':[], 'cityLocationList':[], 'sortBy':'4','timeType':'0','keyword':keyword,'currentIndex':page}
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={'User-Agent':AGENT,'Content-Type':'application/json','Referer':'https://www.accupass.com/'})
            with urllib.request.urlopen(req, timeout=15) as response:
                payload = json.load(response)
            items = payload.get('items')
            if not isinstance(items,list): raise ValueError('Unexpected ACCUPASS response')
            for item in items:
                city = cities.get(item.get('location'))
                title = item.get('name')
                ident = item.get('eventIdNumber')
                if not city or not title or not ident or not str(ident).isdigit(): continue
                try:
                    dt = datetime.fromisoformat(item.get('startDateTime','').replace('Z','+00:00'))
                    if dt.tzinfo is None or dt <= datetime.now(timezone.utc): continue
                except (ValueError, TypeError): continue
                types, topics = classify(title, keyword)
                event = {'id':'accupass:'+str(ident),'title':title,'start_time':dt.isoformat(),'location':city,'region':city,'url':'https://www.accupass.com/event/'+str(ident),'sources':['ACCUPASS'],'types':types,'topics':topics,'summary':'','more':False}
                if str(item.get('photoUrl','')).startswith('https://'): event['image_url'] = item['photoUrl']
                events[str(ident)] = event
            time.sleep(1)
            if len(items)<25: break
    return list(events.values())

def main():
    events = []
    for collector in (collect_culture, collect_kktix, collect_taipei, collect_taoyuan, collect_accupass):
        try:
            result = collector()
            print(collector.__name__, len(result))
            events.extend(result)
        except Exception as exc:
            print(collector.__name__, type(exc).__name__, str(exc))
    if not events: raise RuntimeError('No verified Taiwan events parsed; retaining existing manifest')
    path=Path('frontend/events.json')
    old=json.loads(path.read_text())
    old.update(generated_at=datetime.now(timezone.utc).isoformat(),regions=[{'id':c,'label':c} for c in CITIES],neighborhoods=[],venues={},events=merge_events(old.get('events', []), events))
    path.write_text(json.dumps(old,ensure_ascii=False,separators=(',',':')))
    print(f'Collected {len(events)} events')
if __name__=='__main__': main()
