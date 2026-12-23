"""Optional WhatsApp Cloud API sender. No network requests unless explicitly enabled.
Only non-secret shop events are sent; no passwords/reset tokens. API acceptance is not delivery.
"""
import os, re, json, urllib.request, urllib.error

def settings():
    return dict(enabled=os.getenv('KARIGAR_WA_AUTO')=='1',
                version=os.getenv('KARIGAR_WA_GRAPH_VERSION',''),
                phone_id=os.getenv('KARIGAR_WA_PHONE_ID',''),
                token=os.getenv('KARIGAR_WA_ACCESS_TOKEN',''),
                template=os.getenv('KARIGAR_WA_TEMPLATE',''),
                language=os.getenv('KARIGAR_WA_LANGUAGE','en_US'))

def configured(cfg=None):
    c=cfg or settings()
    return bool(c['enabled'] and re.fullmatch(r'v\d+\.\d+',c['version']) and re.fullmatch(r'\d+',c['phone_id']) and c['token'] and re.fullmatch(r'[a-z0-9_]+',c['template']) and re.fullmatch(r'[a-z]{2,3}(?:_[A-Z]{2})?',c['language']))

def send(event, member, mobile, details, destination='917004837998'):
    """Returns accepted / failed / unknown and a short non-sensitive provider status."""
    c=settings()
    if not configured(c): return 'failed','API not configured'
    # Your approved template must contain exactly four sequential body variables:
    # Event, member ID/name, member mobile, details. All variables are bounded, single-line text.
    def clean(value):
        return ' '.join(str(value).split())[:650] or 'Not specified'
    payload={'messaging_product':'whatsapp','recipient_type':'individual','to':destination,'type':'template',
             'template':{'name':c['template'],'language':{'code':c['language']},
                         'components':[{'type':'body','parameters':[{'type':'text','text':clean(v)} for v in (event,member,mobile,details)]}]}}
    url=f"https://graph.facebook.com/{c['version']}/{c['phone_id']}/messages"
    req=urllib.request.Request(url, data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+c['token'],'Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            body=json.loads(res.read(65536))
            msg=body.get('messages',[{}])[0].get('id')
            return ('accepted',str(msg)[:200]) if msg else ('unknown','Provider response did not contain an acceptance ID; verify before retrying.')
    except urllib.error.HTTPError as exc:
        # 4xx is normally a rejection; 5xx may be ambiguous. Never persist the token or request body.
        return ('failed' if 400<=exc.code<500 else 'unknown'),f'Provider HTTP {exc.code}; check Meta dashboard.'
    except Exception:
        return 'unknown','Provider result uncertain; check WhatsApp/Meta before manual retry.'
