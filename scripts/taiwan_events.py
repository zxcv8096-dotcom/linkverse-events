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
        return response.read(5000000)
def main():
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
        events.append({'id':hashlib.sha256(link.encode()).hexdigest()[:24],'title':title,'start_time':dt.isoformat(),'location':city,'region':city,'url':link,'sources':['KKTIX'],'types':[],'topics':[],'summary':'','more':False})
    if not events: raise RuntimeError('No verified Taiwan events parsed; retaining existing manifest')
    path=Path('frontend/events.json')
    old=json.loads(path.read_text())
    old.update(generated_at=datetime.now(timezone.utc).isoformat(),regions=[{'id':c,'label':c} for c in CITIES],neighborhoods=[],venues={},events=list({e['id']:e for e in events}.values()))
    path.write_text(json.dumps(old,ensure_ascii=False,separators=(',',':')))
    print(f'Collected {len(events)} events')
if __name__=='__main__': main()
